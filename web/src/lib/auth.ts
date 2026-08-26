/**
 * Route-handler auth guard.
 *
 * Every protected API route funnels through here so the "signed in → approved →
 * within quota" checks cannot drift apart between endpoints.
 */

import { createRouteHandlerClient } from '@supabase/auth-helpers-nextjs'
import { cookies } from 'next/headers'
import { NextResponse } from 'next/server'
import type { SupabaseClient } from '@supabase/supabase-js'

export type Profile = {
  user_id: string
  email: string
  full_name: string | null
  avatar_url: string | null
  role: 'user' | 'admin'
  status: 'pending' | 'approved' | 'suspended'
  scan_quota_per_day: number
  scans_used_today: number
  github_token: string | null
  ai_provider: string | null
}

export type AuthOk = {
  ok: true
  supabase: SupabaseClient
  userId: string
  profile: Profile
}
export type AuthFail = { ok: false; response: NextResponse }

function fail(status: number, error: string, message?: string): AuthFail {
  return { ok: false, response: NextResponse.json({ error, message }, { status }) }
}

/**
 * @param opts.requireApproved reject pending/suspended accounts (default true)
 * @param opts.requireAdmin    reject non-admins
 */
export async function requireUser(
  opts: { requireApproved?: boolean; requireAdmin?: boolean } = {}
): Promise<AuthOk | AuthFail> {
  const { requireApproved = true, requireAdmin = false } = opts

  /*
   * `cookies` is passed unresolved on purpose: on Next 15 it returns a promise
   * and auth-helpers awaits it itself. Awaiting here is a type error.
   */
  const supabase = createRouteHandlerClient({ cookies })

  const {
    data: { user },
  } = await supabase.auth.getUser()

  if (!user) return fail(401, 'Unauthorized', 'Sign in to continue.')

  const { data: profile, error } = await supabase
    .from('profiles')
    .select('*')
    .eq('user_id', user.id)
    .single()

  if (error || !profile) {
    return fail(
      404,
      'Profile not found',
      'Your profile row is missing. Sign out and sign in again to recreate it.'
    )
  }

  if (requireAdmin && profile.role !== 'admin') {
    return fail(403, 'Forbidden', 'This action requires an administrator account.')
  }

  if (requireApproved && profile.status !== 'approved') {
    return fail(
      403,
      'Account not approved',
      profile.status === 'pending'
        ? 'Your account is waiting for administrator approval.'
        : 'This account has been suspended.'
    )
  }

  return { ok: true, supabase, userId: user.id, profile: profile as Profile }
}

/** Best-effort audit trail: never let logging failures break the request. */
export async function audit(
  supabase: SupabaseClient,
  userId: string,
  action: string,
  resourceType: string,
  resourceId: string | null,
  details: Record<string, unknown> = {}
) {
  try {
    await supabase.from('audit_logs').insert({
      user_id: userId,
      action,
      resource_type: resourceType,
      resource_id: resourceId,
      details,
    })
  } catch {
    /* non-fatal */
  }
}
