/**
 * GET /api/cli/whoami — fast token verification for the CLI.
 *
 * `codesentry login` previously verified a token by running a real review, which
 * took 20-60 seconds behind a spinner (looking hung) and consumed a scan from
 * the user's quota. This does a single auth lookup instead: no GitHub calls, no
 * model call, no quota cost.
 *
 * Bearer auth rather than cookies, because a CLI has no cookie jar.
 */

import { NextResponse } from 'next/server'
import { createClient } from '@supabase/supabase-js'

export const dynamic = 'force-dynamic'

export async function GET(request: Request) {
  const supabaseUrl = process.env.NEXT_PUBLIC_SUPABASE_URL
  const anonKey = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY

  if (!supabaseUrl || !anonKey) {
    return NextResponse.json({ error: 'Server is not configured' }, { status: 500 })
  }

  const header = request.headers.get('authorization') ?? ''
  const token = header.startsWith('Bearer ') ? header.slice(7).trim() : ''

  if (!token) {
    return NextResponse.json(
      { error: 'Missing token', message: 'Send Authorization: Bearer <token>.' },
      { status: 401 }
    )
  }

  const supabase = createClient(supabaseUrl, anonKey, {
    global: { headers: { Authorization: `Bearer ${token}` } },
    auth: { persistSession: false, autoRefreshToken: false },
  })

  const {
    data: { user },
    error,
  } = await supabase.auth.getUser(token)

  if (error || !user) {
    return NextResponse.json(
      {
        error: 'Invalid or expired token',
        message:
          'Copy a fresh token from Settings → Command line → Copy CLI token. Tokens expire with the browser session.',
      },
      { status: 401 }
    )
  }

  const { data: profile } = await supabase
    .from('profiles')
    .select('email, full_name, role, status, scan_quota_per_day, scans_used_today, github_username, github_token')
    .eq('user_id', user.id)
    .maybeSingle()

  if (!profile) {
    return NextResponse.json(
      { error: 'Profile not found', message: 'Sign in on the website once, then retry.' },
      { status: 404 }
    )
  }

  const unlimited = profile.role === 'admin'

  return NextResponse.json({
    ok: true,
    email: profile.email,
    full_name: profile.full_name,
    role: profile.role,
    status: profile.status,
    approved: profile.status === 'approved',
    unlimited,
    quota_total: unlimited ? null : profile.scan_quota_per_day,
    quota_remaining: unlimited
      ? null
      : Math.max(0, profile.scan_quota_per_day - profile.scans_used_today),
    scans_used_today: profile.scans_used_today,
    github_connected: !!profile.github_token,
    github_username: profile.github_username ?? null,
  })
}
