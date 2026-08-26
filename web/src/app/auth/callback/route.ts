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

/** Hosts we will accept a forwarded-host claim for. */
function trustedHosts(): Set<string> {
  const hosts = new Set<string>()
  const add = (value?: string | null) => {
    if (!value) return
    try {
      hosts.add(new URL(value.startsWith('http') ? value : `https://${value}`).host)
    } catch {
      /* ignore malformed config */
    }
  }

  add(process.env.NEXT_PUBLIC_SITE_URL)
  add(process.env.VERCEL_PROJECT_PRODUCTION_URL)
  add(process.env.VERCEL_URL) // current deployment, incl. preview builds
  add(process.env.VERCEL_BRANCH_URL)
  return hosts
}

/**
 * Resolve this app's own origin.
 *
 * Order: explicitly configured site URL → the platform-provided deployment
 * host → a forwarded host that matches one of those → the request URL. The
 * forwarded header is never trusted on its own.
 */
function resolveOrigin(request: NextRequest, url: URL): string {
  const configured = process.env.NEXT_PUBLIC_SITE_URL
  if (configured) return configured.replace(/\/+$/, '')

  const platformHost =
    process.env.VERCEL_PROJECT_PRODUCTION_URL || process.env.VERCEL_URL
  if (platformHost) return `https://${platformHost}`

  const forwardedHost = request.headers.get('x-forwarded-host')
  if (forwardedHost && trustedHosts().has(forwardedHost)) {
    const proto = request.headers.get('x-forwarded-proto') ?? 'https'
    return `${proto}://${forwardedHost}`
  }

  return url.origin
}

export async function GET(request: NextRequest) {
  const url = new URL(request.url)
  const code = url.searchParams.get('code')
  const next = url.searchParams.get('next') ?? '/dashboard'

  /*
   * Determine our own origin without trusting request headers.
   *
   * `x-forwarded-host` is attacker-controlled: spoofing it here would let a
   * third party receive the post-login redirect, so it is only honoured when it
   * matches a host we already know is ours. Configured values win outright.
   */
  const origin = resolveOrigin(request, url)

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

  /*
   * Pass `cookies` itself, not an awaited store. On Next 15 `cookies()` returns
   * a promise and auth-helpers expects the unresolved function so it can await
   * it internally.
   */
  const supabase = createRouteHandlerClient({ cookies })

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
