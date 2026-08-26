'use client'

import { useCallback, useEffect, useState } from 'react'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { createClientComponentClient } from '@supabase/auth-helpers-nextjs'
import { Logo } from '@/components/AppShell'
import { Button, Spinner, cx } from '@/components/ui'

/**
 * Holding page for accounts that exist but are not approved.
 *
 * Unapproved users are kept out of the app shell entirely rather than being
 * shown an empty dashboard, so the gate is unambiguous. Polls so that an
 * approval takes effect without the user having to know to sign out.
 */
export default function PendingPage() {
  const router = useRouter()
  const supabase = createClientComponentClient()
  const [status, setStatus] = useState<'pending' | 'suspended' | 'approved' | null>(null)
  const [email, setEmail] = useState<string | null>(null)
  const [checking, setChecking] = useState(false)

  const check = useCallback(
    async (manual = false) => {
      if (manual) setChecking(true)
      try {
        const res = await fetch('/api/profile')
        if (res.status === 401) {
          router.replace('/login')
          return
        }
        if (res.ok) {
          const data = await res.json()
          setStatus(data.profile.status)
          setEmail(data.profile.email)
          if (data.profile.status === 'approved') router.replace('/dashboard')
        }
      } finally {
        if (manual) setChecking(false)
      }
    },
    [router]
  )

  useEffect(() => {
    check()
    // Poll so approval lands without a manual sign-out/sign-in cycle.
    const timer = setInterval(() => check(), 15000)
    return () => clearInterval(timer)
  }, [check])

  const signOut = async () => {
    await supabase.auth.signOut()
    router.replace('/login')
  }

  const suspended = status === 'suspended'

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
        <div className="w-full max-w-md">
          <div className="panel p-8 text-center shadow-lift">
            <div
              className={cx(
                'mx-auto flex h-12 w-12 items-center justify-center rounded-xl border',
                suspended
                  ? 'border-critical/30 bg-critical/10 text-critical'
                  : 'border-medium/30 bg-medium/10 text-medium'
              )}
            >
              <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75">
                {suspended ? (
                  <>
                    <circle cx="12" cy="12" r="9" />
                    <path d="m15 9-6 6M9 9l6 6" strokeLinecap="round" />
                  </>
                ) : (
                  <>
                    <circle cx="12" cy="12" r="9" />
                    <path d="M12 7v5l3 2" strokeLinecap="round" />
                  </>
                )}
              </svg>
            </div>

            <h1 className="mt-4 text-lg font-semibold">
              {suspended ? 'Account suspended' : 'Waiting for approval'}
            </h1>

            <p className="mt-2 text-sm text-ink-dim text-pretty">
              {suspended
                ? 'An administrator has suspended this account. Contact them if you believe this is a mistake.'
                : 'Your account was created successfully. An administrator has to approve it before you can scan repositories.'}
            </p>

            {email && (
              <p className="mt-4 rounded-lg border border-line bg-canvas px-3 py-2 font-mono text-xs text-ink-dim">
                {email}
              </p>
            )}

            {!suspended && (
              <p className="mt-4 text-xs text-ink-faint">
                This page checks automatically every 15 seconds. You do not need to reload.
              </p>
            )}

            <div className="mt-6 flex gap-3">
              <Button
                variant="secondary"
                className="flex-1"
                onClick={() => check(true)}
                loading={checking}
              >
                Check now
              </Button>
              <Button variant="ghost" className="flex-1" onClick={signOut}>
                Sign out
              </Button>
            </div>
          </div>

          {status === null && (
            <p className="mt-4 flex items-center justify-center gap-2 text-xs text-ink-faint">
              <Spinner size={12} /> Loading your account…
            </p>
          )}
        </div>
      </main>
    </div>
  )
}
