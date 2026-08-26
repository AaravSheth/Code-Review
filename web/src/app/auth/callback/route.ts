import { createRouteHandlerClient } from '@supabase/auth-helpers-nextjs'
import { cookies } from 'next/headers'
import { NextResponse } from 'next/server'
import type { NextRequest } from 'next/server'

/**
 * OAuth callback. Exchanges the authorization code for a session cookie.
 *
 * The previous version ignored the exchange result and always redirected to
 * /dashboard, so a failed sign-in looped back to /login with no explanation.
 * Failures now carry a reason in the query string for the login page to show.
 */
export const dynamic = 'force-dynamic'

export async function GET(request: NextRequest) {
  const url = new URL(request.url)
  const code = url.searchParams.get('code')
  const next = url.searchParams.get('next') ?? '/dashboard'

  /*
   * Behind Vercel's proxy request.url carries the internal host, which would
   * produce a redirect to an unreachable origin. Prefer the forwarded host.
   */
  const forwardedHost = request.headers.get('x-forwarded-host')
  const forwardedProto = request.headers.get('x-forwarded-proto') ?? 'https'
  const origin = forwardedHost ? `${forwardedProto}://${forwardedHost}` : url.origin

  // Provider-side failure, e.g. the user cancelled the consent screen.
  const providerError = url.searchParams.get('error_description') ?? url.searchParams.get('error')
  if (providerError) {
    return NextResponse.redirect(
      `${origin}/login?error=${encodeURIComponent(providerError.slice(0, 200))}`
    )
  }

  if (!code) {
    return NextResponse.redirect(`${origin}/login?error=${encodeURIComponent('Missing authorization code.')}`)
  }

  const cookieStore = await cookies()
  const supabase = createRouteHandlerClient({ cookies: () => cookieStore })

  const { error } = await supabase.auth.exchangeCodeForSession(code)

  if (error) {
    return NextResponse.redirect(
      `${origin}/login?error=${encodeURIComponent(error.message.slice(0, 200))}`
    )
  }

  // Only allow same-site relative destinations.
  const safeNext = next.startsWith('/') && !next.startsWith('//') ? next : '/dashboard'
  return NextResponse.redirect(`${origin}${safeNext}`)
}
