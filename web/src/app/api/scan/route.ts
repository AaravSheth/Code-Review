/**
 * POST /api/scan — create and execute a review.
 *
 * The previous version inserted a `queued` row and told the user to run the
 * CLI, which is why the dashboard appeared broken: nothing ever advanced the
 * scan. This runs the review inline and returns the finished result.
 */

import { NextResponse } from 'next/server'
import { audit, requireUser } from '@/lib/auth'
import { runReview } from '@/lib/review'
import { GitHubError, parseRepoUrl } from '@/lib/github'

// Reviews involve several GitHub round trips plus a model call.
export const maxDuration = 60
export const dynamic = 'force-dynamic'

export async function POST(request: Request) {
  const auth = await requireUser()
  if (!auth.ok) return auth.response
  const { supabase, userId, profile } = auth

  /* ---- validate input ---------------------------------------------------- */
  let repositoryUrl: string
  let prNumber: number | null = null

  try {
    const body = await request.json()
    repositoryUrl = String(body.repository_url ?? '').trim()
    if (body.pr_number !== undefined && body.pr_number !== null && body.pr_number !== '') {
      const n = Number(body.pr_number)
      if (!Number.isInteger(n) || n <= 0) {
        return NextResponse.json(
          { error: 'Invalid pull request number', message: 'Enter a positive whole number, or leave it blank to scan the whole repository.' },
          { status: 400 }
        )
      }
      prNumber = n
    }
  } catch {
    return NextResponse.json({ error: 'Invalid request body' }, { status: 400 })
  }

  if (!repositoryUrl) {
    return NextResponse.json(
      { error: 'Repository is required', message: 'Provide a GitHub repository URL.' },
      { status: 400 }
    )
  }

  // Fail fast on a malformed URL, before spending quota.
  try {
    parseRepoUrl(repositoryUrl)
  } catch (err) {
    const e = err as GitHubError
    return NextResponse.json({ error: e.message, message: e.hint }, { status: 400 })
  }

  /* ---- quota ------------------------------------------------------------- */
  const { data: canScan, error: quotaError } = await supabase.rpc('can_user_scan', {
    p_user_id: userId,
  })

  if (quotaError) {
    return NextResponse.json(
      {
        error: 'Database not initialised',
        message:
          'The can_user_scan function is missing. Run supabase/schema.sql and supabase/migration-v2.sql in the Supabase SQL editor.',
      },
      { status: 500 }
    )
  }

  if (!canScan) {
    return NextResponse.json(
      {
        error: 'Daily quota reached',
        message: `You have used all ${profile.scan_quota_per_day} scans for today. The quota resets at midnight UTC.`,
      },
      { status: 429 }
    )
  }

  /* ---- create the scan row ---------------------------------------------- */
  const { data: scan, error: insertError } = await supabase
    .from('scans')
    .insert({
      user_id: userId,
      repository_url: repositoryUrl,
      pr_number: prNumber,
      status: 'running',
      started_at: new Date().toISOString(),
      source: 'web',
    })
    .select()
    .single()

  if (insertError || !scan) {
    return NextResponse.json(
      {
        error: 'Could not create scan',
        message:
          insertError?.message ??
          'Check that supabase/migration-v2.sql has been applied so the scans table accepts writes.',
      },
      { status: 500 }
    )
  }

  /* ---- run the review --------------------------------------------------- */
  try {
    const result = await runReview({
      repositoryUrl,
      prNumber,
      githubToken: profile.github_token,
    })

    if (result.findings.length > 0) {
      const rows = result.findings.map((f) => ({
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

      const { error: findingsError } = await supabase.from('findings').insert(rows)
      if (findingsError) {
        // Surface this rather than silently reporting a clean repo.
        await supabase
          .from('scans')
          .update({
            status: 'failed',
            error: `Could not save findings: ${findingsError.message}. Apply supabase/migration-v2.sql to add the findings INSERT policy.`,
            completed_at: new Date().toISOString(),
          })
          .eq('id', scan.id)

        return NextResponse.json(
          {
            error: 'Could not save findings',
            message: `${findingsError.message} — run supabase/migration-v2.sql, which adds the missing INSERT policy on the findings table.`,
            scan_id: scan.id,
          },
          { status: 500 }
        )
      }
    }

    const { data: finished } = await supabase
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
        pr_title: result.pr_title,
        head_sha: result.head_sha,
        completed_at: new Date().toISOString(),
      })
      .eq('id', scan.id)
      .select()
      .single()

    // Quota is only consumed by a scan that actually ran.
    await supabase.rpc('increment_scan_count', { p_user_id: userId })
    await audit(supabase, userId, 'scan.completed', 'scan', scan.id, {
      repository_url: repositoryUrl,
      pr_number: prNumber,
      findings: result.findings.length,
      grade: result.grade,
    })

    return NextResponse.json({
      scan_id: scan.id,
      status: 'completed',
      scan: finished ?? scan,
      summary: {
        repo: result.repo_full_name,
        grade: result.grade,
        risk_score: result.risk_score,
        counts: result.counts,
        files_analysed: result.files_analysed,
        findings_count: result.findings.length,
        ai_provider: result.ai_provider,
        ai_summary: result.ai_summary,
        notes: result.notes,
        duration_ms: result.duration_ms,
      },
    })
  } catch (err) {
    const isGh = err instanceof GitHubError
    const message = isGh
      ? [err.message, err.hint].filter(Boolean).join(' ')
      : (err as Error).message || 'The review failed unexpectedly.'

    await supabase
      .from('scans')
      .update({
        status: 'failed',
        error: message.slice(0, 500),
        completed_at: new Date().toISOString(),
      })
      .eq('id', scan.id)

    return NextResponse.json(
      { error: isGh ? err.message : 'Scan failed', message, scan_id: scan.id },
      { status: isGh ? err.status : 500 }
    )
  }
}
