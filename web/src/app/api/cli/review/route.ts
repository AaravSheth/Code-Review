/**
 * POST /api/cli/review — review endpoint for the CLI.
 *
 * Exists so CLI users do not need their own Gemini or Groq key: the review runs
 * on the server using CodeSentinel's provider credentials. The caller supplies
 * only a CodeSentinel API token, which is their Supabase access token.
 *
 * Auth here is by bearer token rather than cookie, because a CLI has no cookie
 * jar. Approval and quota are enforced exactly as they are for the web app.
 */

import { NextResponse } from 'next/server'
import { createClient } from '@supabase/supabase-js'
import { runReview } from '@/lib/review'
import { GitHubError, parseRepoUrl } from '@/lib/github'

export const maxDuration = 60
export const dynamic = 'force-dynamic'

export async function POST(request: Request) {
  const supabaseUrl = process.env.NEXT_PUBLIC_SUPABASE_URL
  const anonKey = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY
  if (!supabaseUrl || !anonKey) {
    return NextResponse.json({ error: 'Server is not configured' }, { status: 500 })
  }

  /* ---- bearer auth ---- */
  const authHeader = request.headers.get('authorization') ?? ''
  const token = authHeader.startsWith('Bearer ') ? authHeader.slice(7).trim() : ''

  if (!token) {
    return NextResponse.json(
      {
        error: 'Missing token',
        message: 'Send Authorization: Bearer <token>. Run `codesentry login` to obtain one.',
      },
      { status: 401 }
    )
  }

  // A per-request client bound to the caller's token, so RLS applies to them.
  const supabase = createClient(supabaseUrl, anonKey, {
    global: { headers: { Authorization: `Bearer ${token}` } },
    auth: { persistSession: false, autoRefreshToken: false },
  })

  const {
    data: { user },
    error: userError,
  } = await supabase.auth.getUser(token)

  if (userError || !user) {
    return NextResponse.json(
      { error: 'Invalid or expired token', message: 'Run `codesentry login` again.' },
      { status: 401 }
    )
  }

  const { data: profile } = await supabase
    .from('profiles')
    .select('*')
    .eq('user_id', user.id)
    .maybeSingle()

  if (!profile) {
    return NextResponse.json({ error: 'Profile not found' }, { status: 404 })
  }

  if (profile.status !== 'approved') {
    return NextResponse.json(
      {
        error: 'Account not approved',
        message:
          profile.status === 'suspended'
            ? 'This account has been suspended.'
            : 'An administrator must approve your account before you can scan.',
      },
      { status: 403 }
    )
  }

  /* ---- input ---- */
  let repositoryUrl: string
  let prNumber: number | null = null
  try {
    const body = await request.json()
    repositoryUrl = String(body.repository_url ?? '').trim()
    if (body.pr_number) prNumber = Number(body.pr_number) || null
  } catch {
    return NextResponse.json({ error: 'Invalid request body' }, { status: 400 })
  }

  if (!repositoryUrl) {
    return NextResponse.json({ error: 'repository_url is required' }, { status: 400 })
  }

  try {
    parseRepoUrl(repositoryUrl)
  } catch (err) {
    const e = err as GitHubError
    return NextResponse.json({ error: e.message, message: e.hint }, { status: 400 })
  }

  /* ---- quota ---- */
  const { data: canScan } = await supabase.rpc('can_user_scan', { p_user_id: user.id })
  if (!canScan) {
    return NextResponse.json(
      {
        error: 'Daily quota reached',
        message: `All ${profile.scan_quota_per_day} scans for today have been used.`,
      },
      { status: 429 }
    )
  }

  /* ---- run ---- */
  const { data: scan } = await supabase
    .from('scans')
    .insert({
      user_id: user.id,
      repository_url: repositoryUrl,
      pr_number: prNumber,
      status: 'running',
      started_at: new Date().toISOString(),
      source: 'cli',
    })
    .select()
    .single()

  if (!scan) {
    return NextResponse.json({ error: 'Could not create scan' }, { status: 500 })
  }

  try {
    const result = await runReview({
      repositoryUrl,
      prNumber,
      // The user's own GitHub token, so private repos work from the CLI too.
      githubToken: profile.github_token,
    })

    if (result.findings.length > 0) {
      await supabase.from('findings').insert(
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

    await supabase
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

    await supabase.rpc('increment_scan_count', { p_user_id: user.id })

    return NextResponse.json({
      scan_id: scan.id,
      repo: result.repo_full_name,
      pr_number: prNumber,
      grade: result.grade,
      risk_score: result.risk_score,
      counts: result.counts,
      files_analysed: result.files_analysed,
      ai_provider: result.ai_provider,
      ai_summary: result.ai_summary,
      notes: result.notes,
      duration_ms: result.duration_ms,
      findings: result.findings.map((f) => ({
        severity: f.severity,
        category: f.category,
        rule_id: f.rule_id,
        title: f.title,
        description: f.description,
        recommendation: f.recommendation,
        file_path: f.file_path,
        line_start: f.line_start,
        evidence: f.evidence,
        cwe: f.cwe,
        confidence: f.confidence,
        source: f.source,
      })),
    })
  } catch (err) {
    const message =
      err instanceof GitHubError
        ? [err.message, err.hint].filter(Boolean).join(' ')
        : (err as Error).message

    await supabase
      .from('scans')
      .update({
        status: 'failed',
        error: message.slice(0, 500),
        completed_at: new Date().toISOString(),
      })
      .eq('id', scan.id)

    return NextResponse.json({ error: 'Scan failed', message }, { status: 500 })
  }
}
