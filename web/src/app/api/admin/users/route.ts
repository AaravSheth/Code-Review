/**
 * GET /api/admin/users — every account, pending signups first.
 *
 * Uses the admin_list_users SECURITY DEFINER function so the admin screen can
 * see rows that per-user RLS would otherwise hide, while the function itself
 * re-checks that the caller really is an admin.
 */

import { NextResponse } from 'next/server'
import { requireUser } from '@/lib/auth'

export const dynamic = 'force-dynamic'

export async function GET() {
  const auth = await requireUser({ requireAdmin: true, requireApproved: false })
  if (!auth.ok) return auth.response
  const { supabase } = auth

  const { data, error } = await supabase.rpc('admin_list_users')

  if (error) {
    return NextResponse.json(
      {
        error: 'Could not load users',
        message: `${error.message} — if this mentions admin_list_users, run supabase/migration-v2.sql.`,
      },
      { status: 500 }
    )
  }

  return NextResponse.json({ users: data ?? [] })
}
