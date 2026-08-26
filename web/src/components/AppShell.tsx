'use client'

/**
 * Application chrome: fixed sidebar on desktop, slide-over on mobile, plus a
 * top bar carrying the page title, remaining quota and the account menu.
 *
 * The shell owns the profile fetch so every page gets role + quota without
 * duplicating the request.
 */

import Link from 'next/link'
import { usePathname, useRouter } from 'next/navigation'
import { useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { createClientComponentClient } from '@supabase/auth-helpers-nextjs'
import { Spinner, cx } from './ui'

export type ShellProfile = {
  email: string
  full_name: string | null
  avatar_url: string | null
  role: 'user' | 'admin'
  status: 'pending' | 'approved' | 'suspended'
  scan_quota_per_day: number
  scans_used_today: number
}

/**
 * Profile cache, module-scoped so it survives client-side navigation.
 *
 * Without this every page mount restarted the fetch, so the sidebar rebuilt
 * without the Admin entry until the request resolved — the link visibly
 * vanished and reappeared on each navigation.
 */
let cachedProfile: ShellProfile | null = null
let inFlight: Promise<ShellProfile | null> | null = null

function loadProfile(): Promise<ShellProfile | null> {
  if (cachedProfile) return Promise.resolve(cachedProfile)
  if (inFlight) return inFlight

  inFlight = fetch('/api/profile')
    .then((r) => (r.ok ? r.json() : null))
    .then((d) => {
      cachedProfile = d?.profile ?? null
      return cachedProfile
    })
    .catch(() => null)
    .finally(() => {
      inFlight = null
    })

  return inFlight
}

/** Call after an action that changes the profile, e.g. quota use or approval. */
export function invalidateProfileCache() {
  cachedProfile = null
}

/** Avatar that degrades to initials when the image fails to load. */
function Avatar({ profile, size = 20 }: { profile: ShellProfile | null; size?: number }) {
  const [failed, setFailed] = useState(false)
  const initial = (profile?.full_name || profile?.email || '?').charAt(0).toUpperCase()

  /*
   * Google avatar URLs (lh3.googleusercontent.com) intermittently 403 once the
   * OAuth image token ages out, which rendered a broken-image glyph. Falling
   * back to initials keeps the header intact.
   */
  if (!profile?.avatar_url || failed) {
    return (
      <span
        className="flex shrink-0 items-center justify-center rounded-full bg-brand/20 font-semibold text-brand"
        style={{ width: size, height: size, fontSize: size * 0.5 }}
      >
        {initial}
      </span>
    )
  }

  return (
    // eslint-disable-next-line @next/next/no-img-element
    <img
      src={profile.avatar_url}
      alt=""
      width={size}
      height={size}
      referrerPolicy="no-referrer"
      onError={() => setFailed(true)}
      className="shrink-0 rounded-full"
      style={{ width: size, height: size }}
    />
  )
}

const ICONS: Record<string, ReactNode> = {
  dashboard: (
    <path d="M3 13h8V3H3v10Zm10 8h8V11h-8v10ZM3 21h8v-6H3v6ZM13 9h8V3h-8v6Z" />
  ),
  repos: <path d="M4 4h10l2 2h4v12a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2Z" />,
  prs: (
    <>
      <circle cx="6" cy="6" r="2.5" />
      <circle cx="6" cy="18" r="2.5" />
      <circle cx="18" cy="18" r="2.5" />
      <path d="M6 8.5v7M8.5 6h5a3 3 0 0 1 3 3v6.5" />
    </>
  ),
  findings: <path d="M12 9v4m0 4h.01M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z" />,
  settings: (
    <>
      <circle cx="12" cy="12" r="3" />
      <path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-2.9 1.2 2 2 0 1 1-4 0 1.7 1.7 0 0 0-2.9-1.2l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1A1.7 1.7 0 0 0 2.6 15a2 2 0 1 1 0-4 1.7 1.7 0 0 0 1.2-2.9l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1A1.7 1.7 0 0 0 9 4.6a2 2 0 1 1 4 0 1.7 1.7 0 0 0 2.9 1.2l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1A1.7 1.7 0 0 0 19.4 11a2 2 0 1 1 0 4Z" />
    </>
  ),
  admin: (
    <>
      <path d="M12 3 4 6v6c0 5 3.4 8.5 8 9.5 4.6-1 8-4.5 8-9.5V6l-8-3Z" />
      <path d="m9 12 2 2 4-4" />
    </>
  ),
}

function Icon({ name }: { name: string }) {
  return (
    <svg
      width="18"
      height="18"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {ICONS[name]}
    </svg>
  )
}

export function Logo({ size = 32 }: { size?: number }) {
  return (
    <span
      className="inline-flex items-center justify-center rounded-lg border border-brand/30 bg-brand/10"
      style={{ width: size, height: size }}
    >
      <svg
        width={size * 0.58}
        height={size * 0.58}
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
        className="text-brand"
        aria-hidden="true"
      >
        <path d="M12 2 4 5.5V12c0 5 3.4 8.8 8 10 4.6-1.2 8-5 8-10V5.5L12 2Z" />
        <path d="m9 12 2 2 4-4" />
      </svg>
    </span>
  )
}

const NAV = [
  { name: 'Dashboard', href: '/dashboard', icon: 'dashboard' },
  { name: 'Repositories', href: '/repositories', icon: 'repos' },
  { name: 'Pull Requests', href: '/pull-requests', icon: 'prs' },
  { name: 'Findings', href: '/findings', icon: 'findings' },
  { name: 'Settings', href: '/settings', icon: 'settings' },
]

export function AppShell({
  children,
  title,
  subtitle,
  actions,
}: {
  children: ReactNode
  title: string
  subtitle?: string
  actions?: ReactNode
}) {
  const pathname = usePathname()
  const router = useRouter()
  const supabase = createClientComponentClient()
  // Seed from cache so the Admin link renders on the first paint after nav.
  const [profile, setProfile] = useState<ShellProfile | null>(cachedProfile)
  const [menuOpen, setMenuOpen] = useState(false)
  const [navOpen, setNavOpen] = useState(false)

  useEffect(() => {
    let active = true
    loadProfile().then((p) => {
      if (active && p) setProfile(p)
    })
    return () => {
      active = false
    }
  }, [])

  // Close the mobile drawer whenever the route changes.
  useEffect(() => setNavOpen(false), [pathname])

  const signOut = async () => {
    await supabase.auth.signOut()
    router.push('/login')
  }

  const isAdmin = profile?.role === 'admin'
  const items = isAdmin ? [...NAV, { name: 'Admin', href: '/admin', icon: 'admin' }] : NAV
  const quotaLeft = profile ? Math.max(0, profile.scan_quota_per_day - profile.scans_used_today) : null

  const nav = (
    <nav className="flex flex-col gap-0.5 px-3">
      {items.map((item) => {
        const active = pathname === item.href || pathname.startsWith(item.href + '/')
        return (
          <Link
            key={item.href}
            href={item.href}
            className={cx(
              'flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition-colors',
              active
                ? 'bg-brand/10 font-medium text-brand'
                : 'text-ink-dim hover:bg-elevated hover:text-ink'
            )}
          >
            <Icon name={item.icon} />
            {item.name}
          </Link>
        )
      })}
    </nav>
  )

  return (
    <div className="min-h-screen">
      {/* ---- Sidebar (desktop) ---- */}
      <aside className="fixed inset-y-0 left-0 hidden w-60 flex-col border-r border-line bg-surface/60 backdrop-blur lg:flex">
        <div className="flex h-16 items-center gap-2.5 px-5">
          <Logo />
          <span className="text-sm font-semibold tracking-tight text-ink">CodeSentinel</span>
        </div>
        {nav}
        <div className="mt-auto p-4">
          {profile && isAdmin ? (
            <div className="rounded-xl border border-brand/25 bg-brand/5 p-3">
              <div className="flex items-center justify-between text-2xs font-medium uppercase tracking-wide">
                <span className="text-ink-faint">Daily quota</span>
                <span className="text-brand">Unlimited</span>
              </div>
              <p className="mt-1.5 text-2xs text-ink-faint">
                {profile.scans_used_today} run today
              </p>
            </div>
          ) : (
            quotaLeft !== null &&
            profile && (
              <div className="rounded-xl border border-line bg-canvas p-3">
                <div className="flex items-center justify-between text-2xs font-medium uppercase tracking-wide text-ink-faint">
                  <span>Daily quota</span>
                  <span className="nums text-ink-dim">
                    {quotaLeft}/{profile.scan_quota_per_day}
                  </span>
                </div>
                <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-elevated">
                  <div
                    className={cx(
                      'h-full rounded-full transition-all',
                      quotaLeft === 0 ? 'bg-critical' : 'bg-brand'
                    )}
                    style={{
                      width: `${(quotaLeft / Math.max(1, profile.scan_quota_per_day)) * 100}%`,
                    }}
                  />
                </div>
              </div>
            )
          )}
        </div>
      </aside>

      {/* ---- Sidebar (mobile drawer) ---- */}
      {navOpen && (
        <div className="fixed inset-0 z-50 lg:hidden">
          <div
            className="absolute inset-0 bg-canvas/80 backdrop-blur-sm"
            onClick={() => setNavOpen(false)}
          />
          <aside className="animate-rise absolute inset-y-0 left-0 flex w-64 flex-col border-r border-line bg-surface">
            <div className="flex h-16 items-center gap-2.5 px-5">
              <Logo />
              <span className="text-sm font-semibold text-ink">CodeSentinel</span>
            </div>
            {nav}
          </aside>
        </div>
      )}

      {/* ---- Main column ---- */}
      <div className="lg:pl-60">
        <header className="sticky top-0 z-30 border-b border-line bg-canvas/85 backdrop-blur">
          <div className="flex h-16 items-center gap-3 px-4 sm:px-6">
            <button
              onClick={() => setNavOpen(true)}
              className="rounded-lg p-2 text-ink-dim hover:bg-elevated hover:text-ink lg:hidden"
              aria-label="Open navigation"
            >
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                <path d="M4 6h16M4 12h16M4 18h16" strokeLinecap="round" />
              </svg>
            </button>

            <div className="min-w-0 flex-1">
              <h1 className="truncate text-base font-semibold tracking-tight text-ink">{title}</h1>
              {subtitle && <p className="truncate text-xs text-ink-faint">{subtitle}</p>}
            </div>

            <div className="flex items-center gap-2">
              {actions}
              <div className="relative">
                <button
                  onClick={() => setMenuOpen((v) => !v)}
                  className="flex items-center gap-2 rounded-lg border border-line bg-elevated px-2 py-1.5 text-xs text-ink-dim transition-colors hover:border-line-strong hover:text-ink"
                  aria-haspopup="menu"
                  aria-expanded={menuOpen}
                >
                  <Avatar profile={profile} size={20} />
                  <span className="hidden max-w-[10rem] truncate sm:block">
                    {profile?.email ?? <Spinner size={12} />}
                  </span>
                </button>

                {menuOpen && (
                  <>
                    <div className="fixed inset-0 z-10" onClick={() => setMenuOpen(false)} />
                    <div
                      role="menu"
                      className="animate-rise absolute right-0 z-20 mt-2 w-56 overflow-hidden rounded-xl border border-line bg-surface shadow-lift"
                    >
                      <div className="border-b border-line px-4 py-3">
                        <p className="truncate text-sm font-medium text-ink">
                          {profile?.full_name ?? profile?.email}
                        </p>
                        <p className="mt-0.5 text-2xs uppercase tracking-wide text-ink-faint">
                          {profile?.role} · {profile?.status}
                        </p>
                      </div>
                      <Link
                        href="/settings"
                        className="block px-4 py-2.5 text-sm text-ink-dim hover:bg-elevated hover:text-ink"
                      >
                        Settings
                      </Link>
                      <button
                        onClick={signOut}
                        className="block w-full px-4 py-2.5 text-left text-sm text-critical hover:bg-critical/10"
                      >
                        Sign out
                      </button>
                    </div>
                  </>
                )}
              </div>
            </div>
          </div>
        </header>

        <main className="mx-auto max-w-content px-4 py-6 sm:px-6 lg:py-8">{children}</main>
      </div>
    </div>
  )
}

/** Gate that shows the approval / suspension state instead of an empty page. */
export function AccessGate({
  status,
  children,
}: {
  status: 'pending' | 'approved' | 'suspended' | undefined
  children: ReactNode
}) {
  if (status === 'approved') return <>{children}</>
  if (!status) return null

  const pending = status === 'pending'
  return (
    <div className="mx-auto max-w-lg py-12">
      <div className="panel p-8 text-center">
        <div
          className={cx(
            'mx-auto flex h-12 w-12 items-center justify-center rounded-xl border',
            pending
              ? 'border-medium/30 bg-medium/10 text-medium'
              : 'border-critical/30 bg-critical/10 text-critical'
          )}
        >
          <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75">
            {pending ? (
              <>
                <circle cx="12" cy="12" r="9" />
                <path d="M12 7v5l3 2" strokeLinecap="round" />
              </>
            ) : (
              <>
                <circle cx="12" cy="12" r="9" />
                <path d="m15 9-6 6M9 9l6 6" strokeLinecap="round" />
              </>
            )}
          </svg>
        </div>
        <h2 className="mt-4 text-lg font-semibold text-ink">
          {pending ? 'Waiting for approval' : 'Account suspended'}
        </h2>
        <p className="mt-2 text-sm text-ink-faint text-pretty">
          {pending
            ? 'Your account was created. An administrator needs to approve it before you can run scans. You will see the full dashboard here once that happens.'
            : 'An administrator has suspended this account. Reach out to them if you think this is a mistake.'}
        </p>
      </div>
    </div>
  )
}
