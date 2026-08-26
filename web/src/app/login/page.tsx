'use client'

import { Suspense, useEffect, useState } from 'react'
import Link from 'next/link'
import { useSearchParams } from 'next/navigation'
import { createClientComponentClient } from '@supabase/auth-helpers-nextjs'
import { Logo } from '@/components/AppShell'
import { Spinner } from '@/components/ui'

/**
 * Google-only sign-in. Errors are rendered inline rather than thrown into an
 * alert(), because the most common failure here (provider not configured in
 * Supabase) needs an explanation the user can act on.
 */
function LoginCard() {
  const params = useSearchParams()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<{ title: string; detail: string } | null>(null)
  const supabase = createClientComponentClient()

  // The callback route redirects here with ?error=… when the exchange fails.
  useEffect(() => {
    const callbackError = params?.get('error')
    if (callbackError) {
      setError({ title: 'Sign-in did not complete', detail: callbackError })
    }
  }, [params])

  const signIn = async () => {
    setBusy(true)
    setError(null)

    const next = params?.get('next')
    const redirectTo = new URL('/auth/callback', window.location.origin)
    if (next) redirectTo.searchParams.set('next', next)

    const { error: authError } = await supabase.auth.signInWithOAuth({
      provider: 'google',
      options: {
        redirectTo: redirectTo.toString(),
        queryParams: { access_type: 'offline', prompt: 'consent' },
      },
    })

    if (authError) {
      const missingProvider = /provider|not enabled|unsupported/i.test(authError.message)
      setError({
        title: missingProvider ? 'Google sign-in is not configured' : 'Could not start sign-in',
        detail: missingProvider
          ? 'In the Supabase dashboard open Authentication → Providers → Google, enable it, and paste the Client ID and Secret from Google Cloud.'
          : authError.message,
      })
      setBusy(false)
    }
    // On success the browser navigates to Google, so no state reset is needed.
  }

  return (
    <div className="relative flex min-h-screen flex-col">
      <div className="grid-lines absolute inset-0 -z-10" aria-hidden="true" />

      <header className="mx-auto flex h-16 w-full max-w-content items-center px-4 sm:px-6">
        <Link href="/" className="flex items-center gap-2.5">
          <Logo />
          <span className="text-sm font-semibold tracking-tight">CodeSentinel</span>
        </Link>
      </header>

      <main className="flex flex-1 items-center justify-center px-4 py-10">
        <div className="w-full max-w-sm">
          <div className="panel p-8 shadow-lift">
            <div className="text-center">
              <h1 className="text-xl font-semibold tracking-tight">Sign in</h1>
              <p className="mt-2 text-sm text-ink-dim text-pretty">
                Continue with your Google account. New accounts need administrator approval before
                scanning.
              </p>
            </div>

            {error && (
              <div
                role="alert"
                className="animate-rise mt-6 rounded-lg border border-critical/30 bg-critical/10 p-3.5"
              >
                <p className="text-sm font-medium text-critical">{error.title}</p>
                <p className="mt-1 text-xs text-ink-dim text-pretty">{error.detail}</p>
              </div>
            )}

            <button
              onClick={signIn}
              disabled={busy}
              className="mt-6 inline-flex h-11 w-full items-center justify-center gap-3 rounded-lg border border-line bg-elevated text-sm font-medium text-ink transition-colors hover:border-line-strong hover:bg-raised disabled:opacity-60"
            >
              {busy ? (
                <Spinner size={16} />
              ) : (
                <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true">
                  <path
                    fill="#4285F4"
                    d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09Z"
                  />
                  <path
                    fill="#34A853"
                    d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23Z"
                  />
                  <path
                    fill="#FBBC05"
                    d="M5.84 14.09A6.6 6.6 0 0 1 5.49 12c0-.73.13-1.43.35-2.09V7.07H2.18A10.98 10.98 0 0 0 1 12c0 1.78.43 3.45 1.18 4.93l3.66-2.84Z"
                  />
                  <path
                    fill="#EA4335"
                    d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53Z"
                  />
                </svg>
              )}
              {busy ? 'Redirecting…' : 'Continue with Google'}
            </button>

            <div className="hairline my-6" />

            <ul className="space-y-2.5">
              {[
                'Read-only access — your code is never executed',
                'Secrets are redacted before reaching any model',
                'Every scan is recorded in an audit log',
              ].map((line) => (
                <li key={line} className="flex items-start gap-2.5 text-xs text-ink-dim">
                  <svg
                    width="14"
                    height="14"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2.5"
                    className="mt-0.5 shrink-0 text-ok"
                    aria-hidden="true"
                  >
                    <path d="M20 6 9 17l-5-5" strokeLinecap="round" strokeLinejoin="round" />
                  </svg>
                  <span className="text-pretty">{line}</span>
                </li>
              ))}
            </ul>
          </div>

          <p className="mt-5 text-center text-xs text-ink-faint">
            <Link href="/" className="transition-colors hover:text-ink-dim">
              ← Back to overview
            </Link>
          </p>
        </div>
      </main>
    </div>
  )
}

/**
 * useSearchParams opts the subtree into client rendering, so it must sit inside
 * a Suspense boundary for the route to prerender.
 */
export default function LoginPage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-screen items-center justify-center">
          <Spinner size={20} />
        </div>
      }
    >
      <LoginCard />
    </Suspense>
  )
}
