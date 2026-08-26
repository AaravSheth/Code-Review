/** PATCH /api/findings/[id] — triage a finding (resolve / dismiss / reopen). */

import { NextResponse } from 'next/server'
import { audit, requireUser } from '@/lib/auth'

export const dynamic = 'force-dynamic'

const ALLOWED = new Set(['open', 'resolved', 'false_positive', 'ignored'])

export async function PATCH(
  request: Request,
  { params }: { params: Promise<{ id: string }> }
) {
  const { id } = await params
  const auth = await requireUser()
  if (!auth.ok) return auth.response
  const { supabase, userId } = auth

  let status: string
  let note: string | null = null
  try {
    const body = await request.json()
    status = String(body.status ?? '')
    note = body.resolution_note ? String(body.resolution_note).slice(0, 500) : null
  } catch {
    return NextResponse.json({ error: 'Invalid request body' }, { status: 400 })
  }

  if (!ALLOWED.has(status)) {
    return NextResponse.json(
      { error: 'Invalid status', message: `Expected one of: ${[...ALLOWED].join(', ')}` },
      { status: 400 }
    )
  }

  const resolving = status !== 'open'

  const { data, error } = await supabase
    .from('findings')
    .update({
      status,
      resolved_by: resolving ? userId : null,
      resolved_at: resolving ? new Date().toISOString() : null,
      resolution_note: note,
    })
    .eq('id', id)
    .select()
    .maybeSingle()

  if (error) {
    return NextResponse.json(
      { error: 'Could not update finding', message: error.message },
      { status: 500 }
    )
  }
  if (!data) {
    return NextResponse.json({ error: 'Finding not found' }, { status: 404 })
  }

  await audit(supabase, userId, `finding.${status}`, 'finding', id, { rule_id: data.rule_id })
  return NextResponse.json({ finding: data })
}
