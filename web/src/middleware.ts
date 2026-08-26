import { createMiddlewareClient } from '@supabase/auth-helpers-nextjs'
import { NextResponse } from 'next/server'
import type { NextRequest } from 'next/server'

/**
 * Session refresh plus route gating.
 *
 * Three rules:
 *   1. No session on an app route → /login.
 *   2. Session but not approved → /pending. Unapproved accounts never reach the
 *      dashboard, so the approval gate is unambiguous rather than an empty shell.
 *   3. Approved user on /login or /pending → /dashboard.
 *
 * This is navigation-level enforcement. It is deliberately not the only check:
 * every API route independently re-verifies approval through requireUser, and
 * the database enforces row ownership through RLS. Middleware alone must never
 * be the sole authorisation boundary.
 */

const PROTECTED = [
  '/dashboard',
  '/repositories',
  '/pull-requests',
  '/findings',
  '/settings',
  '/scans',
  '/admin',
]

export async function middleware(req: NextRequest) {
  const res = NextResponse.next()
  const { pathname } = req.nextUrl

  const supabase = createMiddlewareClient({ req, res })
  const {
    data: { session },
  } = await supabase.auth.getSession()

  const isProtected = PROTECTED.some((p) => pathname === p || pathname.startsWith(p + '/'))

  /* ---- 1. unauthenticated ---- */
  if (!session) {
    if (isProtected || pathname === '/pending') {
      const url = new URL('/login', req.url)
      if (isProtected) url.searchParams.set('next', pathname)
      return NextResponse.redirect(url)
    }
    return res
  }

  /* ---- 2/3. authenticated: consult approval status ---- */
  if (isProtected || pathname === '/login' || pathname === '/pending') {
    const { data: profile } = await supabase
      .from('profiles')
      .select('status')
      .eq('user_id', session.user.id)
      .maybeSingle()

    const approved = profile?.status === 'approved'

    if (!approved && isProtected) {
      return NextResponse.redirect(new URL('/pending', req.url))
    }
    if (approved && (pathname === '/login' || pathname === '/pending')) {
      return NextResponse.redirect(new URL('/dashboard', req.url))
    }
    if (!approved && pathname === '/login') {
      return NextResponse.redirect(new URL('/pending', req.url))
    }
  }

  return res
}

export const config = {
  matcher: [
    /*
     * Skip static assets, API routes and the auth callback.
     *
     * API routes are excluded because they enforce approval themselves and must
     * return JSON 401/403 rather than an HTML redirect. The callback is excluded
     * because running the Supabase client here would consume the OAuth code
     * before the route handler could exchange it.
     */
    '/((?!_next/static|_next/image|favicon\\.ico|api/|auth/callback|.*\\.(?:svg|png|jpg|jpeg|gif|webp|ico)$).*)',
  ],
}
