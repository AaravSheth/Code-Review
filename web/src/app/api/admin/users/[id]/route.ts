/**
 * PATCH /api/admin/users/[id] — approve, suspend, change role or set quota.
 *
 * Replaces the old approve-only endpoint. All mutations go through the
 * admin_set_user function, which re-verifies admin rights, blocks an admin from
 * locking themselves out, and writes the audit log in the same transaction.
 */

import { NextResponse } from 'next/server'
import { requireUser } from '@/lib/auth'

export const dynamic = 'force-dynamic'

const STATUSES = new Set(['pending', 'approved', 'suspended'])
const ROLES = new Set(['user', 'admin'])

export async function PATCH(
  request: Request,
  { params }: { params: Promise<{ id: string }> }
) {
  const { id } = await params
  const auth = await requireUser({ requireAdmin: true, requireApproved: false })
  if (!auth.ok) return auth.response
  const { supabase } = auth

  let status: string | null = null
  let role: string | null = null
  let quota: number | null = null

  try {
    const body = await request.json()
    if (body.status != null) status = String(body.status)
    if (body.role != null) role = String(body.role)
    if (body.scan_quota_per_day != null) quota = Number(body.scan_quota_per_day)
  } catch {
    return NextResponse.json({ error: 'Invalid request body' }, { status: 400 })
  }

  if (status && !STATUSES.has(status)) {
    return NextResponse.json({ error: 'Invalid status' }, { status: 400 })
  }
  if (role && !ROLES.has(role)) {
    return NextResponse.json({ error: 'Invalid role' }, { status: 400 })
  }
  if (quota !== null && (!Number.isInteger(quota) || quota < 0 || quota > 1000)) {
    return NextResponse.json(
      { error: 'Invalid quota', message: 'Quota must be a whole number between 0 and 1000.' },
      { status: 400 }
    )
  }
  if (!status && !role && quota === null) {
    return NextResponse.json({ error: 'Nothing to update' }, { status: 400 })
  }

  const { data, error } = await supabase.rpc('admin_set_user', {
    p_target: id,
    p_status: status,
    p_role: role,
    p_quota: quota,
  })

  if (error) {
    // The function raises 'cannot revoke your own access' as a guard rail.
    const selfLock = error.message.includes('cannot revoke')
    return NextResponse.json(
      {
        error: selfLock ? 'Cannot change your own access' : 'Update failed',
        message: selfLock
          ? 'Ask another administrator to change your own account.'
          : `${error.message} — if this mentions admin_set_user, run supabase/migration-v2.sql.`,
      },
      { status: selfLock ? 400 : 500 }
    )
  }

  return NextResponse.json({ user: data })
}
