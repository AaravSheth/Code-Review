'use client'

import { useCallback, useEffect, useMemo, useState } from 'react'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { AppShell } from '@/components/AppShell'
import {
  Button,
  Card,
  CardHeader,
  EmptyState,
  GradePill,
  Input,
  SeverityBadge,
  Skeleton,
  cx,
  useToast,
} from '@/components/ui'

type Scan = {
  id: string
  repository_url: string
  pr_number: number | null
  status: string
  findings_count: number
  critical_count: number
  high_count: number
  grade: string | null
  files_analysed: number | null
  created_at: string
}

type GhRepo = {
  full_name: string
  private: boolean
  fork: boolean
  language: string | null
  description: string | null
  default_branch: string
  pushed_at: string
  stars: number
  html_url: string
}

function repoName(url: string) {
  if (!url) return '(unnamed)'
  if (url.startsWith('http://') || url.startsWith('https://')) {
    return url.replace(/^https?:\/\/(www\.)?github\.com\//, '').replace(/\.git$/, '')
  }
  return url
}

function timeAgo(iso: string) {
  const mins = Math.floor((Date.now() - new Date(iso).getTime()) / 60000)
  if (mins < 60) return `${Math.max(1, mins)}m ago`
  const hrs = Math.floor(mins / 60)
  if (hrs < 24) return `${hrs}h ago`
  const days = Math.floor(hrs / 24)
  if (days < 30) return `${days}d ago`
  return `${Math.floor(days / 30)}mo ago`
}

export default function RepositoriesPage() {
  const router = useRouter()
  const toast = useToast()

  const [scans, setScans] = useState<Scan[]>([])
  const [repos, setRepos] = useState<GhRepo[]>([])
  const [ghError, setGhError] = useState<{ title: string; detail?: string } | null>(null)
  const [ghNote, setGhNote] = useState<string | null>(null)
  const [tokenKind, setTokenKind] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState<string | null>(null)
  const [search, setSearch] = useState('')

  // Webhook state per repo: undefined = not yet known.
  const [autoState, setAutoState] = useState<Record<string, boolean>>({})
  const [hookBusy, setHookBusy] = useState<string | null>(null)

  const toggleAuto = async (fullName: string) => {
    setHookBusy(fullName)
    const currentlyOn = autoState[fullName] === true
    try {
      const res = await fetch('/api/github/webhook', {
        method: currentlyOn ? 'DELETE' : 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ repo: fullName }),
      })
      const data = await res.json().catch(() => ({}))

      if (!res.ok) {
        toast.push({
          tone: 'error',
          title: data.error ?? 'Could not change automatic review',
          message: data.message,
        })
        return
      }

      setAutoState((prev) => ({ ...prev, [fullName]: data.enabled === true }))
      toast.push({
        tone: 'ok',
        title: data.enabled ? 'Automatic review enabled' : 'Automatic review disabled',
        message: data.enabled
          ? 'Every push and pull request will now be reviewed, and a GitHub check is posted.'
          : undefined,
      })
    } finally {
      setHookBusy(null)
    }
  }

  const load = useCallback(async () => {
    const [sRes, rRes] = await Promise.all([
      fetch('/api/scans?limit=100'),
      fetch('/api/github/repos'),
    ])

    if (sRes.ok) setScans((await sRes.json()).scans ?? [])

    const rData = await rRes.json().catch(() => ({}))
    if (rRes.ok) {
      const list: GhRepo[] = rData.repos ?? []
      setRepos(list)
      setGhNote(rData.note ?? null)
      setTokenKind(rData.token_kind ?? null)
      setGhError(null)

      /*
       * Resolve webhook state for the first page of repositories only. Each
       * check is a GitHub API call, so querying every repo would burn the rate
       * limit on a page load.
       */
      list.slice(0, 12).forEach(async (repo) => {
        try {
          const res = await fetch(
            `/api/github/webhook?repo=${encodeURIComponent(repo.full_name)}`
          )
          if (!res.ok) return
          const d = await res.json()
          setAutoState((prev) => ({ ...prev, [repo.full_name]: d.enabled === true }))
        } catch {
          /* leave unknown */
        }
      })
    } else {
      setRepos([])
      setGhError({ title: rData.error ?? 'Could not load repositories', detail: rData.message })
    }

    setLoading(false)
  }, [])

  useEffect(() => {
    load()
  }, [load])

  /** Latest completed scan per repository, keyed by owner/name. */
  const latestByRepo = useMemo(() => {
    const map = new Map<string, Scan>()
    for (const s of scans) {
      const key = repoName(s.repository_url).toLowerCase()
      const existing = map.get(key)
      if (!existing || new Date(s.created_at) > new Date(existing.created_at)) {
        map.set(key, s)
      }
    }
    return map
  }, [scans])

  const visible = useMemo(() => {
    const q = search.trim().toLowerCase()
    if (!q) return repos
    return repos.filter((r) => `${r.full_name} ${r.language ?? ''}`.toLowerCase().includes(q))
  }, [repos, search])

  const scan = async (fullName: string) => {
    setBusy(fullName)
    try {
      const res = await fetch('/api/scan', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ repository_url: fullName }),
      })
      const data = await res.json()

      if (!res.ok) {
        toast.push({ tone: 'error', title: data.error ?? 'Scan failed', message: data.message })
        return
      }
      router.push(`/scans/${data.scan_id}`)
    } finally {
      setBusy(null)
    }
  }

  /** Repos already scanned but no longer visible to the token. */
  const orphanScans = useMemo(() => {
    const known = new Set(repos.map((r) => r.full_name.toLowerCase()))
    return [...latestByRepo.entries()].filter(([key]) => !known.has(key))
  }, [latestByRepo, repos])

  return (
    <AppShell
      title="Repositories"
      subtitle={repos.length ? `${repos.length} connected` : 'Connect GitHub to list your repositories'}
      actions={
        <Button variant="secondary" size="sm" onClick={load}>
          Refresh
        </Button>
      }
    >
      {ghError && (
        <Card className="mb-6 border-medium/30 p-5">
          <p className="text-sm font-medium text-medium">{ghError.title}</p>
          {ghError.detail && (
            <p className="mt-1 text-sm text-ink-dim text-pretty">{ghError.detail}</p>
          )}
          <Link href="/settings" className="mt-4 inline-block">
            <Button size="sm">Open settings</Button>
          </Link>
        </Card>
      )}

      {ghNote && (
        <Card className="mb-6 p-5">
          <div className="flex items-start gap-3">
            <span className="mt-0.5 shrink-0 text-brand">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75">
                <circle cx="12" cy="12" r="9" />
                <path d="M12 16v-5M12 8h.01" strokeLinecap="round" />
              </svg>
            </span>
            <div>
              <p className="text-sm font-medium">
                Showing {repos.length} repositor{repos.length === 1 ? 'y' : 'ies'}
                {tokenKind ? ` (${tokenKind} token)` : ''}
              </p>
              <p className="mt-1 text-sm text-ink-dim text-pretty">{ghNote}</p>
              <a
                href="https://github.com/settings/tokens?type=beta"
                target="_blank"
                rel="noopener noreferrer"
                className="mt-2 inline-block text-xs text-brand hover:underline"
              >
                Edit token access on GitHub →
              </a>
            </div>
          </div>
        </Card>
      )}

      {loading ? (
        <div className="grid gap-4 sm:grid-cols-2">
          {[0, 1, 2, 3].map((i) => (
            <Skeleton key={i} className="h-44" />
          ))}
        </div>
      ) : repos.length === 0 && !ghError ? (
        <Card>
          <EmptyState
            icon={
              <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75">
                <path d="M4 4h10l2 2h4v12a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2Z" strokeLinejoin="round" />
              </svg>
            }
            title="No repositories visible"
            description="Your token did not return any repositories. If it is fine-grained, edit it on GitHub and grant access to the repositories you want reviewed."
            action={
              <Link href="/settings">
                <Button>Check GitHub connection</Button>
              </Link>
            }
          />
        </Card>
      ) : (
        <>
          <div className="mb-4">
            <Input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Filter repositories"
            />
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            {visible.map((repo) => {
              const last = latestByRepo.get(repo.full_name.toLowerCase())
              const neverScanned = !last
              const stale = last && last.status !== 'completed'

              return (
                <Card key={repo.full_name} interactive className="flex flex-col p-5">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <p className="truncate font-mono text-sm text-ink">{repo.full_name}</p>
                        {repo.private && (
                          <span className="shrink-0 rounded border border-line bg-elevated px-1.5 py-0.5 text-2xs text-ink-dim">
                            private
                          </span>
                        )}
                      </div>
                      <p className="mt-1 truncate text-xs text-ink-faint">
                        {[repo.language, `pushed ${timeAgo(repo.pushed_at)}`]
                          .filter(Boolean)
                          .join(' · ')}
                      </p>
                    </div>
                    {last?.grade && last.status === 'completed' ? (
                      <GradePill grade={last.grade} />
                    ) : null}
                  </div>

                  <div className="mt-4 flex flex-wrap gap-1.5">
                    {neverScanned ? (
                      <span className="rounded-md border border-line bg-elevated px-2 py-0.5 text-2xs font-semibold uppercase tracking-wide text-ink-faint">
                        never scanned
                      </span>
                    ) : stale ? (
                      <span className="rounded-md border border-medium/25 bg-medium/10 px-2 py-0.5 text-2xs font-semibold uppercase tracking-wide text-medium">
                        last scan {last?.status}
                      </span>
                    ) : (
                      <>
                        {(last?.critical_count ?? 0) > 0 && (
                          <SeverityBadge severity="critical" count={last?.critical_count} />
                        )}
                        {(last?.high_count ?? 0) > 0 && (
                          <SeverityBadge severity="high" count={last?.high_count} />
                        )}
                        {(last?.critical_count ?? 0) === 0 && (last?.high_count ?? 0) === 0 && (
                          <span className="rounded-md border border-ok/25 bg-ok/10 px-2 py-0.5 text-2xs font-semibold uppercase tracking-wide text-ok">
                            no high risk
                          </span>
                        )}
                        <span className="rounded-md border border-line bg-elevated px-2 py-0.5 text-2xs text-ink-faint">
                          {last?.files_analysed ?? 0} files
                        </span>
                      </>
                    )}
                  </div>

                  <div className="mt-5 flex gap-2 border-t border-line pt-4">
                    <Button
                      size="sm"
                      className="flex-1"
                      loading={busy === repo.full_name}
                      disabled={busy !== null}
                      onClick={() => scan(repo.full_name)}
                    >
                      {neverScanned ? 'Scan' : 'Re-scan'}
                    </Button>
                    <Link
                      href={`/pull-requests?repo=${encodeURIComponent(repo.full_name)}`}
                      className="flex-1"
                    >
                      <Button variant="secondary" size="sm" className="w-full">
                        Pull requests
                      </Button>
                    </Link>
                    {last?.status === 'completed' && (
                      <Link href={`/scans/${last.id}`}>
                        <Button variant="ghost" size="sm">
                          Report
                        </Button>
                      </Link>
                    )}
                  </div>

                  {/* Automatic review on every push and pull request. */}
                  <div className="mt-3 flex items-center justify-between gap-3 rounded-lg border border-line bg-canvas px-3 py-2">
                    <div className="min-w-0">
                      <p className="text-xs font-medium text-ink">Auto-review on push &amp; PR</p>
                      <p className="text-2xs text-ink-faint">
                        {autoState[repo.full_name] === undefined
                          ? 'Checking…'
                          : autoState[repo.full_name]
                            ? 'Enabled — every push and pull request is reviewed'
                            : 'Off'}
                      </p>
                    </div>
                    <Button
                      size="sm"
                      variant={autoState[repo.full_name] ? 'danger' : 'secondary'}
                      loading={hookBusy === repo.full_name}
                      disabled={hookBusy !== null}
                      onClick={() => toggleAuto(repo.full_name)}
                    >
                      {autoState[repo.full_name] ? 'Disable' : 'Enable'}
                    </Button>
                  </div>
                </Card>
              )
            })}
          </div>
        </>
      )}

      {/* Scans of repositories the token can no longer see. */}
      {orphanScans.length > 0 && (
        <Card className="mt-6 overflow-hidden">
          <CardHeader
            title="Other scanned repositories"
            subtitle="Scanned previously, but not covered by the current token."
          />
          <ul className="divide-y divide-line">
            {orphanScans.map(([key, s]) => (
              <li key={key} className="flex flex-wrap items-center gap-3 px-5 py-3.5">
                <span className="flex-1 truncate font-mono text-xs text-ink">{key}</span>
                <span
                  className={cx(
                    'text-2xs uppercase tracking-wide',
                    s.status === 'completed' ? 'text-ink-faint' : 'text-medium'
                  )}
                >
                  {s.status}
                </span>
                <Link href={`/scans/${s.id}`}>
                  <Button variant="ghost" size="sm">
                    View
                  </Button>
                </Link>
                <Button
                  size="sm"
                  variant="secondary"
                  loading={busy === key}
                  disabled={busy !== null}
                  onClick={() => scan(key)}
                >
                  Re-scan
                </Button>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </AppShell>
  )
}
