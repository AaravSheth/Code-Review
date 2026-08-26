import Link from 'next/link'
import { Logo } from '@/components/AppShell'

/**
 * Public landing page. Static (no auth round trip) so the first paint is
 * immediate; signed-in visitors get a Dashboard link rather than a redirect
 * flash.
 */

const CAPABILITIES = [
  {
    title: 'Secret detection',
    body: 'Fifteen credential formats — AWS keys, GitHub and Slack tokens, Stripe keys, private keys, database URIs — with entropy checks so placeholders are not flagged.',
    icon: (
      <>
        <rect x="4" y="10" width="16" height="11" rx="2" />
        <path d="M8 10V7a4 4 0 1 1 8 0v3" />
      </>
    ),
  },
  {
    title: 'Injection and unsafe patterns',
    body: 'SQL and command injection, dynamic eval, unsanitised HTML, unsafe deserialisation, path traversal, disabled TLS verification, weak hashing.',
    icon: (
      <>
        <path d="M12 3 4 6v6c0 5 3.4 8.8 8 10 4.6-1.2 8-5 8-10V6l-8-3Z" />
        <path d="M12 9v4M12 16h.01" />
      </>
    ),
  },
  {
    title: 'Reasoning over the diff',
    body: 'A model reviews the highest-risk changed files and explains impact in prose. Pattern findings still land if the model is unavailable.',
    icon: (
      <>
        <circle cx="12" cy="12" r="3" />
        <path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M18.4 5.6l-2.1 2.1M7.7 16.3l-2.1 2.1" />
      </>
    ),
  },
  {
    title: 'Triage that sticks',
    body: 'Resolve a finding or mark it a false positive. Stable fingerprints mean the same issue keeps its state when you re-scan.',
    icon: (
      <>
        <path d="M9 11l3 3L22 4" />
        <path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11" />
      </>
    ),
  },
]

const GUARANTEES = [
  {
    title: 'Secrets never reach the model',
    body: 'Credential-shaped strings are redacted before any request leaves the server, so a leaked key is reported without being transmitted.',
  },
  {
    title: 'Repository content is untrusted input',
    body: 'Files are fenced and labelled as data. Findings that cite a file we never sent are discarded, which blocks prompt injection from source comments.',
  },
  {
    title: 'Read-only, never executed',
    body: 'CodeSentinel reads files through the GitHub API. It never runs, builds or installs the code it reviews.',
  },
]

const STEPS = [
  { n: '01', title: 'Sign in with Google', body: 'An administrator approves your account before any scan can run.' },
  { n: '02', title: 'Point at a repository', body: 'Paste a GitHub URL. Add a pull request number to review just that change.' },
  { n: '03', title: 'Read the verdict', body: 'A letter grade, a risk score out of 100, and findings ranked by severity with fixes.' },
]

function Icon({ children }: { children: React.ReactNode }) {
  return (
    <svg
      width="20"
      height="20"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {children}
    </svg>
  )
}

export default function LandingPage() {
  return (
    <div className="min-h-screen">
      {/* ---------------- header ---------------- */}
      <header className="sticky top-0 z-40 border-b border-line bg-canvas/80 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-content items-center justify-between px-4 sm:px-6">
          <div className="flex items-center gap-2.5">
            <Logo />
            <span className="text-sm font-semibold tracking-tight">CodeSentinel</span>
          </div>
          <nav className="flex items-center gap-1">
            <a
              href="#capabilities"
              className="hidden rounded-lg px-3 py-2 text-sm text-ink-dim transition-colors hover:text-ink sm:block"
            >
              Capabilities
            </a>
            <a
              href="#security"
              className="hidden rounded-lg px-3 py-2 text-sm text-ink-dim transition-colors hover:text-ink sm:block"
            >
              Security
            </a>
            <Link
              href="/dashboard"
              className="rounded-lg px-3 py-2 text-sm text-ink-dim transition-colors hover:text-ink"
            >
              Dashboard
            </Link>
            <Link
              href="/login"
              className="ml-1 inline-flex h-9 items-center rounded-lg bg-brand px-4 text-sm font-semibold text-canvas transition-colors hover:bg-brand/90"
            >
              Sign in
            </Link>
          </nav>
        </div>
      </header>

      {/* ---------------- hero ---------------- */}
      <section className="relative overflow-hidden">
        <div className="grid-lines absolute inset-0 -z-10" aria-hidden="true" />
        <div className="mx-auto max-w-content px-4 py-20 sm:px-6 lg:py-28">
          <div className="mx-auto max-w-3xl text-center">
            <span className="inline-flex items-center gap-2 rounded-full border border-line bg-surface/60 px-3 py-1 text-xs text-ink-dim">
              <span className="h-1.5 w-1.5 rounded-full bg-ok" />
              Reviews run server-side — no CLI required
            </span>

            <h1 className="mt-6 text-4xl font-semibold tracking-tight text-balance sm:text-6xl">
              Catch the security bug{' '}
              <span className="text-brand">before it ships</span>
            </h1>

            <p className="mx-auto mt-5 max-w-2xl text-lg text-ink-dim text-pretty">
              CodeSentinel reviews GitHub repositories and pull requests for hardcoded secrets,
              injection flaws and insecure patterns — then explains the impact and the fix in plain
              language.
            </p>

            <div className="mt-8 flex flex-col items-center justify-center gap-3 sm:flex-row">
              <Link
                href="/login"
                className="inline-flex h-11 w-full items-center justify-center gap-2 rounded-lg bg-brand px-6 text-sm font-semibold text-canvas transition-colors hover:bg-brand/90 sm:w-auto"
              >
                Start reviewing
                <Icon>
                  <path d="M5 12h14M13 6l6 6-6 6" />
                </Icon>
              </Link>
              <a
                href="#how"
                className="inline-flex h-11 w-full items-center justify-center rounded-lg border border-line bg-elevated px-6 text-sm font-medium text-ink transition-colors hover:border-line-strong sm:w-auto"
              >
                How it works
              </a>
            </div>
          </div>

          {/* Mock verdict card: shows the actual output shape. */}
          <div className="mx-auto mt-16 max-w-3xl">
            <div className="panel overflow-hidden shadow-lift">
              <div className="flex items-center gap-2 border-b border-line px-4 py-3">
                <span className="h-2.5 w-2.5 rounded-full bg-critical/60" />
                <span className="h-2.5 w-2.5 rounded-full bg-medium/60" />
                <span className="h-2.5 w-2.5 rounded-full bg-ok/60" />
                <span className="ml-2 font-mono text-xs text-ink-faint">
                  acme/payments-api · pull request #482
                </span>
              </div>

              <div className="flex flex-wrap items-center gap-4 border-b border-line px-5 py-4">
                <span className="inline-flex h-12 w-12 items-center justify-center rounded-xl border border-critical/30 bg-critical/10 text-2xl font-bold text-critical">
                  F
                </span>
                <div className="min-w-0">
                  <p className="text-sm font-medium">Risk score 72 / 100</p>
                  <p className="text-xs text-ink-faint">9 findings across 6 files · 4.1s</p>
                </div>
                <div className="ml-auto flex flex-wrap gap-1.5">
                  <span className="rounded-md border border-critical/25 bg-critical/10 px-2 py-0.5 text-2xs font-semibold uppercase text-critical">
                    2 critical
                  </span>
                  <span className="rounded-md border border-high/25 bg-high/10 px-2 py-0.5 text-2xs font-semibold uppercase text-high">
                    3 high
                  </span>
                  <span className="rounded-md border border-medium/25 bg-medium/10 px-2 py-0.5 text-2xs font-semibold uppercase text-medium">
                    4 medium
                  </span>
                </div>
              </div>

              <ul className="divide-y divide-line">
                {[
                  {
                    sev: 'critical',
                    tone: 'text-critical',
                    title: 'AWS access key ID committed to source',
                    loc: 'src/config/aws.ts:14',
                  },
                  {
                    sev: 'critical',
                    tone: 'text-critical',
                    title: 'SQL query built by string concatenation',
                    loc: 'src/db/orders.py:88',
                  },
                  {
                    sev: 'high',
                    tone: 'text-high',
                    title: 'TLS certificate verification disabled',
                    loc: 'src/http/client.ts:31',
                  },
                ].map((f) => (
                  <li key={f.loc} className={`stripe ${f.tone} px-5 py-3.5`}>
                    <div className="flex items-start justify-between gap-4 pl-3">
                      <div className="min-w-0">
                        <p className="truncate text-sm font-medium text-ink">{f.title}</p>
                        <p className="mt-0.5 font-mono text-xs text-ink-faint">{f.loc}</p>
                      </div>
                      <span className="shrink-0 text-2xs font-semibold uppercase tracking-wide">
                        {f.sev}
                      </span>
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </div>
      </section>

      {/* ---------------- capabilities ---------------- */}
      <section id="capabilities" className="border-t border-line py-20">
        <div className="mx-auto max-w-content px-4 sm:px-6">
          <div className="max-w-2xl">
            <h2 className="text-3xl font-semibold tracking-tight">What it looks for</h2>
            <p className="mt-3 text-ink-dim text-pretty">
              Deterministic analysers run first and always return. The model adds reasoning on top —
              so a rate-limited API key degrades the review instead of breaking it.
            </p>
          </div>

          <div className="mt-10 grid gap-4 sm:grid-cols-2">
            {CAPABILITIES.map((c) => (
              <div key={c.title} className="panel panel-hover p-6">
                <span className="inline-flex h-10 w-10 items-center justify-center rounded-lg border border-brand/25 bg-brand/10 text-brand">
                  <Icon>{c.icon}</Icon>
                </span>
                <h3 className="mt-4 text-base font-semibold">{c.title}</h3>
                <p className="mt-2 text-sm text-ink-dim text-pretty">{c.body}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* ---------------- how it works ---------------- */}
      <section id="how" className="border-t border-line py-20">
        <div className="mx-auto max-w-content px-4 sm:px-6">
          <h2 className="text-3xl font-semibold tracking-tight">Three steps</h2>
          <div className="mt-10 grid gap-4 md:grid-cols-3">
            {STEPS.map((s) => (
              <div key={s.n} className="panel p-6">
                <span className="font-mono text-xs text-brand">{s.n}</span>
                <h3 className="mt-3 text-base font-semibold">{s.title}</h3>
                <p className="mt-2 text-sm text-ink-dim text-pretty">{s.body}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* ---------------- security ---------------- */}
      <section id="security" className="border-t border-line py-20">
        <div className="mx-auto max-w-content px-4 sm:px-6">
          <div className="max-w-2xl">
            <h2 className="text-3xl font-semibold tracking-tight">
              A review tool is a supply-chain risk
            </h2>
            <p className="mt-3 text-ink-dim text-pretty">
              It reads your source and talks to a third-party model. Three properties are enforced in
              code, not policy.
            </p>
          </div>

          <div className="mt-10 grid gap-4 md:grid-cols-3">
            {GUARANTEES.map((g) => (
              <div key={g.title} className="panel p-6">
                <span className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-ok/25 bg-ok/10 text-ok">
                  <Icon>
                    <path d="M20 6 9 17l-5-5" />
                  </Icon>
                </span>
                <h3 className="mt-4 text-sm font-semibold">{g.title}</h3>
                <p className="mt-2 text-sm text-ink-dim text-pretty">{g.body}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* ---------------- CTA ---------------- */}
      <section className="border-t border-line py-20">
        <div className="mx-auto max-w-content px-4 sm:px-6">
          <div className="panel flex flex-col items-center gap-6 p-10 text-center">
            <h2 className="text-3xl font-semibold tracking-tight text-balance">
              Review your first repository
            </h2>
            <p className="max-w-xl text-ink-dim text-pretty">
              Sign in with Google. Access is gated on administrator approval, and every account has a
              daily scan quota.
            </p>
            <Link
              href="/login"
              className="inline-flex h-11 items-center gap-2 rounded-lg bg-brand px-6 text-sm font-semibold text-canvas transition-colors hover:bg-brand/90"
            >
              Sign in with Google
              <Icon>
                <path d="M5 12h14M13 6l6 6-6 6" />
              </Icon>
            </Link>
          </div>
        </div>
      </section>

      <footer className="border-t border-line py-8">
        <div className="mx-auto flex max-w-content flex-col items-center justify-between gap-3 px-4 text-xs text-ink-faint sm:flex-row sm:px-6">
          <div className="flex items-center gap-2">
            <Logo size={20} />
            <span>CodeSentinel</span>
          </div>
          <p>Read-only analysis. Your code is never executed.</p>
        </div>
      </footer>
    </div>
  )
}
