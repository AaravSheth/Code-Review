/**
 * GET /api/findings — findings across every scan the user owns.
 *
 * Backs the Findings page, which is a triage queue rather than a per-scan view.
 */

import { NextResponse } from 'next/server'
import { requireUser } from '@/lib/auth'

export const dynamic = 'force-dynamic'

export async function GET(request: Request) {
  const auth = await requireUser({ requireApproved: false })
  if (!auth.ok) return auth.response
  const { supabase, userId } = auth

  const url = new URL(request.url)
  const severity = url.searchParams.get('severity')
  const status = url.searchParams.get('status')
  const limit = Math.min(300, Math.max(1, Number(url.searchParams.get('limit') ?? 200)))

  // Scope to this user's scans first; RLS enforces it too, but doing it
  // explicitly keeps the query cheap and the intent obvious.
  const { data: scans } = await supabase
    .from('scans')
    .select('id, repository_url, pr_number')
    .eq('user_id', userId)
    .order('created_at', { ascending: false })
    .limit(200)

  if (!scans || scans.length === 0) return NextResponse.json({ findings: [] })

  const byId = new Map(scans.map((s) => [s.id, s]))

  let query = supabase
    .from('findings')
    .select('*')
    .in('scan_id', scans.map((s) => s.id))
    .order('created_at', { ascending: false })
    .limit(limit)

  if (severity) query = query.eq('severity', severity)
  if (status) query = query.eq('status', status)

  const { data, error } = await query

  if (error) {
    return NextResponse.json(
      { error: 'Could not load findings', message: error.message },
      { status: 500 }
    )
  }

  const rank: Record<string, number> = { critical: 4, high: 3, medium: 2, low: 1, info: 0 }
  const findings = (data ?? [])
    .map((f) => ({
      ...f,
      repository_url: byId.get(f.scan_id)?.repository_url ?? null,
      pr_number: byId.get(f.scan_id)?.pr_number ?? null,
    }))
    .sort((a, b) => (rank[b.severity] ?? 0) - (rank[a.severity] ?? 0))

  return NextResponse.json({ findings })
}
