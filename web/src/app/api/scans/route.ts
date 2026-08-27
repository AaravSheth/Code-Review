/** GET /api/scans — the signed-in user's scans, newest first.
 *  POST /api/scans — upload a completed CLI scan result.
 */

import { NextResponse } from 'next/server'
import { audit, requireBearer, requireUser } from '@/lib/auth'

export const dynamic = 'force-dynamic'

/**
 * POST /api/scans
 *
 * Accepts a scan result uploaded from the CLI (`codesentry scan --upload`).
 * The body must be JSON with the shape:
 *   { repository_url, ref?, result: { findings[], counts, duration_ms, ... } }
 */
export async function POST(request: Request) {
  // CLI sends Bearer token, not cookies — use Bearer auth for this endpoint.
  const auth = await requireBearer(request)
  if (!auth.ok) return auth.response
  const { supabase, userId } = auth

  let body: {
    repository_url?: string
    scan_name?: string
    ref?: string
    result?: {
      findings?: Array<{
        severity: string
        category: string
        rule_id: string
        file_path: string
        line_start?: number
        line_end?: number
        title: string
        description?: string
        recommendation?: string
        confidence?: number
        fingerprint: string
        evidence?: string
        cwe?: string
        source?: string
      }>
      counts?: {
        critical?: number
        high?: number
        medium?: number
        low?: number
        info?: number
      }
      duration_ms?: number
      files_analysed?: number
      risk_score?: number
      grade?: string
      ai_summary?: string
      ai_provider?: string
    }
  }

  try {
    body = await request.json()
  } catch {
    return NextResponse.json({ error: 'Invalid JSON body' }, { status: 400 })
  }

  const repositoryUrl = String(body.repository_url ?? '').trim()
  if (!repositoryUrl) {
    return NextResponse.json(
      { error: 'repository_url is required' },
      { status: 400 }
    )
  }

  // Use scan_name as the display target when provided (e.g. from CLI --name)
  const displayUrl = body.scan_name?.trim() || repositoryUrl

  if (!body.result || typeof body.result !== 'object') {
    return NextResponse.json(
      { error: 'result object is required' },
      { status: 400 }
    )
  }

  const r = body.result
  const findings = Array.isArray(r.findings) ? r.findings : []
  const counts = r.counts ?? {}

  /* ---- insert scan row -------------------------------------------------- */
  const { data: scan, error: insertError } = await supabase
    .from('scans')
    .insert({
      user_id: userId,
      repository_url: displayUrl,
      ref: body.ref ?? 'HEAD',
      status: 'completed',
      source: 'cli',
      findings_count: findings.length,
      critical_count: counts.critical ?? 0,
      high_count: counts.high ?? 0,
      medium_count: counts.medium ?? 0,
      low_count: counts.low ?? 0,
      info_count: counts.info ?? 0,
      duration_ms: r.duration_ms ?? null,
      files_analysed: r.files_analysed ?? null,
      risk_score: r.risk_score ?? null,
      grade: r.grade ?? null,
      ai_summary: r.ai_summary ?? null,
      ai_provider: r.ai_provider ?? null,
      started_at: new Date().toISOString(),
      completed_at: new Date().toISOString(),
    })
    .select()
    .single()

  if (insertError || !scan) {
    return NextResponse.json(
      { error: 'Could not create scan', message: insertError?.message },
      { status: 500 }
    )
  }

  /* ---- insert findings -------------------------------------------------- */
  if (findings.length > 0) {
    const rows = findings.map((f) => ({
      scan_id: scan.id,
      severity: f.severity,
      category: f.category,
      rule_id: f.rule_id,
      file_path: f.file_path,
      line_start: f.line_start ?? null,
      line_end: f.line_end ?? null,
      title: f.title,
      description: f.description ?? null,
      recommendation: f.recommendation ?? null,
      confidence: f.confidence ?? null,
      fingerprint: f.fingerprint,
      evidence: f.evidence ?? null,
      cwe: f.cwe ?? null,
      source: f.source ?? 'cli',
      status: 'open',
    }))

    const { error: findingsError } = await supabase.from('findings').insert(rows)
    if (findingsError) {
      // Roll back the scan row so the dashboard doesn't show an empty scan
      await supabase.from('scans').delete().eq('id', scan.id)
      return NextResponse.json(
        { error: 'Could not save findings', message: findingsError.message },
        { status: 500 }
      )
    }
  }

  await audit(supabase, userId, 'scan.uploaded', 'scan', scan.id, {
    repository_url: displayUrl,
    findings: findings.length,
    source: 'cli',
  })

  return NextResponse.json({ scan_id: scan.id, findings_saved: findings.length }, { status: 201 })
}

export async function GET(request: Request) {
  const auth = await requireUser({ requireApproved: false })
  if (!auth.ok) return auth.response
  const { supabase, userId } = auth

  const url = new URL(request.url)
  const limit = Math.min(100, Math.max(1, Number(url.searchParams.get('limit') ?? 20)))
  const status = url.searchParams.get('status')
  const repo = url.searchParams.get('repo')

  let query = supabase
    .from('scans')
    .select('*')
    .eq('user_id', userId)
    .order('created_at', { ascending: false })
    .limit(limit)

  if (status) query = query.eq('status', status)
  if (repo) query = query.eq('repository_url', repo)

  const { data, error } = await query

  if (error) {
    return NextResponse.json(
      { error: 'Could not load scans', message: error.message },
      { status: 500 }
    )
  }

  return NextResponse.json({ scans: data ?? [] })
}
