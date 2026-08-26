/** GET / DELETE /api/scans/[id] — one scan plus its findings. */

import { NextResponse } from 'next/server'
import { audit, requireUser } from '@/lib/auth'

export const dynamic = 'force-dynamic'

export async function GET(
  _request: Request,
  { params }: { params: Promise<{ id: string }> }
) {
  const { id } = await params
  const auth = await requireUser({ requireApproved: false })
  if (!auth.ok) return auth.response
  const { supabase, userId } = auth

  const { data: scan, error } = await supabase
    .from('scans')
    .select('*')
    .eq('id', id)
    .eq('user_id', userId)
    .maybeSingle()

  if (error) {
    return NextResponse.json(
      { error: 'Could not load scan', message: error.message },
      { status: 500 }
    )
  }
  if (!scan) {
    return NextResponse.json({ error: 'Scan not found' }, { status: 404 })
  }

  // Severity is text in Postgres, so order deterministically in JS instead of
  // relying on alphabetical ordering (which would put "critical" after "high").
  const { data: findings } = await supabase.from('findings').select('*').eq('scan_id', id)

  const rank: Record<string, number> = { critical: 4, high: 3, medium: 2, low: 1, info: 0 }
  const sorted = (findings ?? []).sort(
    (a, b) =>
      (rank[b.severity] ?? 0) - (rank[a.severity] ?? 0) ||
      (b.confidence ?? 0) - (a.confidence ?? 0) ||
      String(a.file_path).localeCompare(String(b.file_path)) ||
      (a.line_start ?? 0) - (b.line_start ?? 0)
  )

  return NextResponse.json({ scan, findings: sorted })
}

export async function DELETE(
  _request: Request,
  { params }: { params: Promise<{ id: string }> }
) {
  const { id } = await params
  const auth = await requireUser({ requireApproved: false })
  if (!auth.ok) return auth.response
  const { supabase, userId } = auth

  const { error } = await supabase.from('scans').delete().eq('id', id).eq('user_id', userId)

  if (error) {
    return NextResponse.json(
      { error: 'Could not delete scan', message: error.message },
      { status: 500 }
    )
  }

  await audit(supabase, userId, 'scan.deleted', 'scan', id)
  return NextResponse.json({ ok: true })
}
