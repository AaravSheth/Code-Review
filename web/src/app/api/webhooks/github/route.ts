/**
 * POST /api/webhooks/github — automatic review on push and pull request.
 *
 * Flow: GitHub delivers an event → we verify the HMAC signature → find the
 * CodeSentinel account that owns the repository → run the review → write a scan
 * row → post a GitHub Check Run with the verdict.
 *
 * The Check Run is the part that lets you *enforce* a gate: mark
 * "CodeSentinel security review" as a required status check in branch
 * protection and GitHub will refuse to merge a pull request while it is failing.
 *
 * Security notes:
 *   - The signature is verified with a timing-safe comparison before the body is
 *     parsed as anything meaningful. An unsigned request is rejected outright,
 *     because this endpoint triggers outbound work and database writes.
 *   - The repository owner is resolved from our own database, never from the
 *     payload's claims about who should be billed for the scan.
 *   - Quota is checked, so a push loop cannot be used to exhaust AI credits.
 */

import { NextResponse } from 'next/server'
import { createClient } from '@supabase/supabase-js'
import { runReview } from '@/lib/review'

export const maxDuration = 60
export const dynamic = 'force-dynamic'

import { deriveWebhookSecret, resolveSiteUrl, verifySignature } from '@/lib/webhook'
import { evaluateGate, type CheckConclusion } from '@/lib/gate'


/** Post a Check Run so branch protection can gate on the result. */
async function postCheck(
  token: string,
  repo: string,
  sha: string,
  conclusion: CheckConclusion,
  title: string,
  summary: string,
  detailsUrl: string | null
) {
  try {
    await fetch(`https://api.github.com/repos/${repo}/check-runs`, {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${token}`,
        Accept: 'application/vnd.github+json',
        'X-GitHub-Api-Version': '2022-11-28',
        'Content-Type': 'application/json',
        'User-Agent': 'CodeSentinel-AI',
      },
      body: JSON.stringify({
        name: 'CodeSentinel security review',
        head_sha: sha,
        status: 'completed',
        conclusion,
        ...(detailsUrl ? { details_url: detailsUrl } : {}),
        output: { title, summary: summary.slice(0, 65000) },
      }),
    })
  } catch {
    // A missing check must not fail the whole delivery; the scan is still saved.
  }
}

export async function POST(request: Request) {
  const raw = await request.text()
  const signature = request.headers.get('x-hub-signature-256')

  /*
   * The hook URL carries ?u=<user_id> so the per-user secret can be recomputed.
   * That id is untrusted at this point — it only selects which secret to check
   * against. Authenticity comes entirely from the signature verifying below, so
   * a forged id simply fails to verify.
   */
  const claimedUser = new URL(request.url).searchParams.get('u')

  const secret = claimedUser
    ? await deriveWebhookSecret(claimedUser)
    : process.env.GITHUB_WEBHOOK_SECRET || null

  if (!secret) {
    return NextResponse.json(
      {
        error: 'Webhook signing is unavailable',
        message: 'The server cannot derive a signing secret.',
      },
      { status: 503 }
    )
  }

  if (!(await verifySignature(secret, raw, signature))) {
    return NextResponse.json({ error: 'Invalid signature' }, { status: 401 })
  }

  const event = request.headers.get('x-github-event') ?? ''

  let payload: Record<string, unknown>
  try {
    payload = JSON.parse(raw)
  } catch {
    return NextResponse.json({ error: 'Malformed payload' }, { status: 400 })
  }

  if (event === 'ping') return NextResponse.json({ ok: true, pong: true })

  const repository = payload.repository as { full_name?: string; owner?: { login?: string } } | undefined
  const repoFullName = repository?.full_name
  if (!repoFullName) return NextResponse.json({ ok: true, skipped: 'no repository' })

  /* ---- work out what to review ---- */
  let prNumber: number | null = null
  let headSha: string | null = null
  /** Branch or sha to review, for push events. */
  let reviewRef: string | null = null
  let branchName: string | null = null

  if (event === 'pull_request') {
    const action = String(payload.action ?? '')
    // Only the actions that change code. Ignore label/assignee churn.
    if (!['opened', 'synchronize', 'reopened', 'ready_for_review'].includes(action)) {
      return NextResponse.json({ ok: true, skipped: `pull_request.${action}` })
    }
    const pr = payload.pull_request as { number?: number; head?: { sha?: string } } | undefined
    prNumber = pr?.number ?? null
    headSha = pr?.head?.sha ?? null
  } else if (event === 'push') {
    // Skip branch/tag deletions and pushes with no commits.
    if (payload.deleted === true) return NextResponse.json({ ok: true, skipped: 'deleted ref' })
    headSha = typeof payload.after === 'string' ? payload.after : null
    if (!headSha || /^0+$/.test(headSha)) {
      return NextResponse.json({ ok: true, skipped: 'no head sha' })
    }

    // Review the commit that was actually pushed. Scanning the default branch
    // instead would report on code the push did not contain.
    reviewRef = headSha

    const gitRef = typeof payload.ref === 'string' ? payload.ref : ''
    if (gitRef.startsWith('refs/tags/')) {
      return NextResponse.json({ ok: true, skipped: 'tag push' })
    }
    branchName = gitRef.replace(/^refs\/heads\//, '') || null
  } else {
    return NextResponse.json({ ok: true, skipped: `unhandled event ${event}` })
  }

  /* ---- resolve the owning account ---- */
  const supabaseUrl = process.env.NEXT_PUBLIC_SUPABASE_URL
  const serviceKey = process.env.SUPABASE_SERVICE_ROLE_KEY
  if (!supabaseUrl || !serviceKey) {
    return NextResponse.json({ error: 'Server not configured' }, { status: 500 })
  }

  /*
   * Service role is required: a webhook has no user session, so RLS cannot
   * identify the caller. Every query below is therefore filtered by an
   * explicit user_id that we derived ourselves.
   */
  const admin = createClient(supabaseUrl, serviceKey, {
    auth: { persistSession: false, autoRefreshToken: false },
  })

  const ownerLogin = repository?.owner?.login ?? repoFullName.split('/')[0] ?? ''

  let profile: { user_id: string; github_token: string | null; status: string } | null = null

  /*
   * The signature already verified against this user's derived secret, so the
   * id is now proven, not merely claimed. That makes it the most reliable owner
   * signal available — better than matching a GitHub login, which can change.
   */
  if (claimedUser) {
    const { data: byId } = await admin
      .from('profiles')
      .select('user_id, github_token, status')
      .eq('user_id', claimedUser)
      .eq('status', 'approved')
      .maybeSingle()
    profile = byId ?? null
  }

  // Legacy hooks without ?u= fall back to matching the repository owner's login.
  if (!profile) {
    const { data: byLogin } = await admin
      .from('profiles')
      .select('user_id, github_token, status')
      .eq('github_username', ownerLogin)
      .eq('status', 'approved')
      .limit(1)
      .maybeSingle()
    profile = byLogin ?? null
  }

  if (!profile) {
    /*
     * Exact match, not a LIKE pattern. A wildcard such as %owner/repo% would
     * also match `other/owner/repo-fork`, which could attribute a scan — and
     * its quota cost — to an unrelated account.
     */
    const { data: priorScan } = await admin
      .from('scans')
      .select('user_id')
      .in('repository_url', [
        `https://github.com/${repoFullName}`,
        `https://github.com/${repoFullName}.git`,
        repoFullName,
      ])
      .order('created_at', { ascending: false })
      .limit(1)
      .maybeSingle()

    if (priorScan?.user_id) {
      const { data: byScan } = await admin
        .from('profiles')
        .select('user_id, github_token, status')
        .eq('user_id', priorScan.user_id)
        .eq('status', 'approved')
        .maybeSingle()
      profile = byScan ?? null
    }
  }

  if (!profile) {
    return NextResponse.json({
      ok: true,
      skipped: 'no approved CodeSentinel account is linked to this repository',
    })
  }

  /* ---- quota ---- */
  const { data: canScan } = await admin.rpc('can_user_scan', { p_user_id: profile.user_id })
  if (!canScan) {
    if (profile.github_token && headSha) {
      await postCheck(
        profile.github_token,
        repoFullName,
        headSha,
        'neutral',
        'Review skipped — daily quota reached',
        'The linked CodeSentinel account has used its daily scan quota. The next scan is available after the quota resets.',
        null
      )
    }
    return NextResponse.json({ ok: true, skipped: 'quota exhausted' })
  }

  /* ---- run ---- */
  const { data: scan } = await admin
    .from('scans')
    .insert({
      user_id: profile.user_id,
      repository_url: `https://github.com/${repoFullName}`,
      pr_number: prNumber,
      status: 'running',
      started_at: new Date().toISOString(),
      source: event === 'push' ? 'webhook-push' : 'webhook-pr',
    })
    .select()
    .single()

  const siteUrl = resolveSiteUrl(request)
  const detailsUrl = siteUrl && scan ? `${siteUrl}/scans/${scan.id}` : null

  try {
    const result = await runReview({
      repositoryUrl: repoFullName,
      prNumber,
      githubToken: profile.github_token,
      ref: reviewRef,
    })

    if (scan && result.findings.length > 0) {
      await admin.from('findings').insert(
        result.findings.map((f) => ({
          scan_id: scan.id,
          severity: f.severity,
          category: f.category,
          rule_id: f.rule_id,
          file_path: f.file_path,
          line_start: f.line_start,
          line_end: f.line_end,
          title: f.title,
          description: f.description,
          recommendation: f.recommendation,
          confidence: f.confidence,
          fingerprint: f.fingerprint,
          evidence: f.evidence,
          cwe: f.cwe,
          source: f.source,
          status: 'open',
        }))
      )
    }

    if (scan) {
      await admin
        .from('scans')
        .update({
          status: 'completed',
          findings_count: result.findings.length,
          critical_count: result.counts.critical,
          high_count: result.counts.high,
          medium_count: result.counts.medium,
          low_count: result.counts.low,
          info_count: result.counts.info,
          duration_ms: result.duration_ms,
          files_analysed: result.files_analysed,
          risk_score: result.risk_score,
          grade: result.grade,
          ai_summary: result.ai_summary,
          ai_provider: result.ai_provider,
          // For a push there is no PR title, so record the branch instead —
          // otherwise the dashboard cannot tell which push a scan came from.
          pr_title: result.pr_title ?? (branchName ? `push to ${branchName}` : null),
          head_sha: headSha ?? result.head_sha,
          completed_at: new Date().toISOString(),
        })
        .eq('id', scan.id)
    }

    await admin.rpc('increment_scan_count', { p_user_id: profile.user_id })

    /* ---- report back to GitHub ---- */
    const gate = evaluateGate({
      counts: result.counts,
      grade: result.grade,
      filesAnalysed: result.files_analysed,
    })

    const lines = [
      `**Grade ${result.grade}** · risk ${result.risk_score}/100 · ${result.files_analysed} files analysed`,
      '',
      `| Severity | Count |`,
      `| --- | --- |`,
      `| Critical | ${result.counts.critical} |`,
      `| High | ${result.counts.high} |`,
      `| Medium | ${result.counts.medium} |`,
      `| Low | ${result.counts.low} |`,
      '',
    ]

    if (result.ai_summary) lines.push(result.ai_summary, '')

    if (result.findings.length > 0) {
      lines.push('### Top findings', '')
      for (const f of result.findings.slice(0, 15)) {
        lines.push(
          `- **[${f.severity.toUpperCase()}]** ${f.title} — \`${f.file_path}${
            f.line_start ? `:${f.line_start}` : ''
          }\``
        )
      }
      lines.push('')
    }

    for (const note of result.notes) lines.push(`_${note}_`)
    if (detailsUrl) lines.push('', `[Open the full report](${detailsUrl})`)

    if (profile.github_token && headSha) {
      await postCheck(
        profile.github_token,
        repoFullName,
        headSha,
        gate.conclusion,
        gate.title,
        lines.join('\n'),
        detailsUrl
      )
    }

    return NextResponse.json({
      ok: true,
      scan_id: scan?.id ?? null,
      grade: result.grade,
      counts: result.counts,
      files_analysed: result.files_analysed,
      blocking: gate.blocking,
      conclusion: gate.conclusion,
    })
  } catch (err) {
    const message = (err as Error).message

    if (scan) {
      await admin
        .from('scans')
        .update({
          status: 'failed',
          error: message.slice(0, 500),
          completed_at: new Date().toISOString(),
        })
        .eq('id', scan.id)
    }

    if (profile.github_token && headSha) {
      await postCheck(
        profile.github_token,
        repoFullName,
        headSha,
        'neutral',
        'Review could not complete',
        `CodeSentinel could not finish this review: ${message}`,
        detailsUrl
      )
    }

    return NextResponse.json({ ok: false, error: message }, { status: 500 })
  }
}
