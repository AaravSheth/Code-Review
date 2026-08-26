/**
 * GET /api/profile — profile plus dashboard aggregates.
 *
 * Never returns github_token. Falls back to computing stats in-process if the
 * get_dashboard_stats function has not been installed yet, so a partially
 * migrated database still renders a working dashboard.
 */

import { NextResponse } from 'next/server'
import { requireUser } from '@/lib/auth'

export const dynamic = 'force-dynamic'

export async function GET() {
  const auth = await requireUser({ requireApproved: false })
  if (!auth.ok) return auth.response
  const { supabase, userId, profile } = auth

  const { github_token: _token, ...safeProfile } = profile as typeof profile & {
    github_token?: string | null
  }

  let stats = null
  const { data, error } = await supabase.rpc('get_dashboard_stats', { p_user_id: userId })

  if (!error && data) {
    stats = data
  } else {
    const { data: scans } = await supabase
      .from('scans')
      .select('findings_count, critical_count, high_count, medium_count, low_count, duration_ms, status, created_at, repository_url')
      .eq('user_id', userId)

    const rows = scans ?? []
    const done = rows.filter((s) => s.status === 'completed')
    const today = new Date().toISOString().slice(0, 10)
    const sum = (key: keyof (typeof rows)[number]) =>
      rows.reduce((n, s) => n + (Number(s[key]) || 0), 0)

    stats = {
      total_scans: rows.length,
      total_findings: sum('findings_count'),
      critical_findings: sum('critical_count'),
      high_findings: sum('high_count'),
      medium_findings: sum('medium_count'),
      low_findings: sum('low_count'),
      avg_duration_ms: done.length
        ? done.reduce((n, s) => n + (Number(s.duration_ms) || 0), 0) / done.length
        : 0,
      scans_today: rows.filter((s) => String(s.created_at).slice(0, 10) === today).length,
      repos_scanned: new Set(rows.map((s) => s.repository_url)).size,
      quota_remaining: Math.max(0, profile.scan_quota_per_day - profile.scans_used_today),
      quota_total: profile.scan_quota_per_day,
    }
  }

  return NextResponse.json({
    profile: { ...safeProfile, github_connected: !!profile.github_token },
    stats,
  })
}
