import { createMiddlewareClient } from '@supabase/auth-helpers-nextjs'
import { NextResponse } from 'next/server'
import type { NextRequest } from 'next/server'

/**
 * Session refresh plus route gating.
 *
 * The landing page is deliberately public; only app routes require a session.
 * Role checks are NOT done here — middleware runs on the edge without a
 * trustworthy profile lookup, so /admin authorisation is enforced in the API
 * route and the database function instead.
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
  const supabase = createMiddlewareClient({ req, res })

  const {
    data: { session },
  } = await supabase.auth.getSession()

  const { pathname } = req.nextUrl

  if (!session && PROTECTED.some((p) => pathname === p || pathname.startsWith(p + '/'))) {
    const url = new URL('/login', req.url)
    // Preserve intent so the user lands where they were headed.
    url.searchParams.set('next', pathname)
    return NextResponse.redirect(url)
  }

  if (session && pathname === '/login') {
    return NextResponse.redirect(new URL('/dashboard', req.url))
  }

  return res
}

export const config = {
  matcher: [
    /*
     * Skip static assets and the auth callback. Running the client on
     * /auth/callback would consume the OAuth code before the route handler
     * could exchange it for a session.
     */
    '/((?!_next/static|_next/image|favicon.ico|auth/callback|.*\\.(?:svg|png|jpg|jpeg|gif|webp|ico)$).*)',
  ],
}
