'use client'

import { Suspense, useCallback, useEffect, useState } from 'react'
import { useRouter, useSearchParams } from 'next/navigation'
import { AppShell } from '@/components/AppShell'
import {
  Button,
  Card,
  CardHeader,
  EmptyState,
  Field,
  Input,
  Skeleton,
  Spinner,
  useToast,
} from '@/components/ui'

type Pr = {
  number: number
  title: string
  draft: boolean
  author: string
  avatar: string | null
  head: string
  base: string
  updated_at: string
  html_url: string
}

type Repo = {
  full_name: string
  default_branch: string
  private: boolean
  language: string | null
  description: string | null
  stars: number
  html_url: string
}

function timeAgo(iso: string) {
  const mins = Math.floor((Date.now() - new Date(iso).getTime()) / 60000)
  if (mins < 60) return `${Math.max(1, mins)}m ago`
  const hrs = Math.floor(mins / 60)
  if (hrs < 24) return `${hrs}h ago`
  return `${Math.floor(hrs / 24)}d ago`
}

/** Enter a repo → list its open PRs → review one. */
function PullRequestsView() {
  const router = useRouter()
  const params = useSearchParams()
  const toast = useToast()

  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<{ title: string; detail?: string } | null>(null)
  const [repo, setRepo] = useState<Repo | null>(null)
  const [prs, setPrs] = useState<Pr[] | null>(null)
  const [reviewing, setReviewing] = useState<number | null>(null)

  const loadRepo = useCallback(async (slug: string) => {
    setLoading(true)
    setError(null)
    setPrs(null)
    setRepo(null)

    try {
      const res = await fetch(`/api/github/prs?repo=${encodeURIComponent(slug)}`)
      const data = await res.json()

      if (!res.ok) {
        setError({ title: data.error ?? 'Could not load pull requests', detail: data.message })
        return
      }
      setRepo(data.repo)
      setPrs(data.pull_requests)
    } catch (err) {
      setError({ title: 'Could not reach the server', detail: (err as Error).message })
    } finally {
      setLoading(false)
    }
  }, [])

  // Deep link from the Repositories page: ?repo=owner/name loads immediately.
  useEffect(() => {
    const preset = params?.get('repo')
    if (preset) {
      setInput(preset)
      loadRepo(preset)
    }
  }, [params, loadRepo])

  const fetchPrs = (e: React.FormEvent) => {
    e.preventDefault()
    loadRepo(input.trim())
  }

  /** `prNumber === null` reviews the default branch instead of a pull request. */
  const review = async (prNumber: number | null) => {
    if (!repo) return
    setReviewing(prNumber ?? -1)

    try {
      const res = await fetch('/api/scan', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ repository_url: repo.full_name, pr_number: prNumber }),
      })
      const data = await res.json()

      if (!res.ok) {
        toast.push({ tone: 'error', title: data.error ?? 'Review failed', message: data.message })
        return
      }

      toast.push({
        tone: data.summary.counts.critical > 0 ? 'error' : 'ok',
        title: `Grade ${data.summary.grade} · ${data.summary.findings_count} findings`,
        message: prNumber ? `${repo.full_name} #${prNumber}` : repo.full_name,
      })
      router.push(`/scans/${data.scan_id}`)
    } finally {
      setReviewing(null)
    }
  }

  return (
    <AppShell
      title="Pull Requests"
      subtitle="Review a single change instead of the whole repository"
    >
      <Card>
        <CardHeader
          title="Choose a repository"
          subtitle="Open pull requests are listed straight from the GitHub API."
        />
        <div className="p-5">
          <form onSubmit={fetchPrs} className="flex flex-col gap-3 sm:flex-row sm:items-end">
            <div className="flex-1">
              <Field label="Repository" hint="A GitHub URL, or the short form owner/repo.">
                <Input
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  placeholder="vercel/next.js"
                  spellCheck={false}
                  required
                />
              </Field>
            </div>
            <Button type="submit" loading={loading} disabled={!input.trim()} className="sm:w-36">
              Load
            </Button>
          </form>

          {error && (
            <div
              role="alert"
              className="animate-rise mt-4 rounded-lg border border-critical/30 bg-critical/10 p-3.5"
            >
              <p className="text-sm font-medium text-critical">{error.title}</p>
              {error.detail && (
                <p className="mt-1 text-xs text-ink-dim text-pretty">{error.detail}</p>
              )}
            </div>
          )}
        </div>
      </Card>

      {loading && (
        <div className="mt-6 space-y-2">
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} className="h-20" />
          ))}
        </div>
      )}

      {repo && (
        <Card className="mt-6 overflow-hidden">
          <CardHeader
            title={
              <span className="flex items-center gap-2">
                <span className="font-mono">{repo.full_name}</span>
                {repo.private && (
                  <span className="rounded border border-line bg-elevated px-1.5 py-0.5 text-2xs text-ink-dim">
                    private
                  </span>
                )}
              </span>
            }
            subtitle={
              [
                repo.language,
                `${repo.stars.toLocaleString()} stars`,
                `default: ${repo.default_branch}`,
              ]
                .filter(Boolean)
                .join(' · ')
            }
            action={
              <Button
                variant="secondary"
                size="sm"
                onClick={() => review(null)}
                loading={reviewing === -1}
                disabled={reviewing !== null}
                title="Review the default branch instead of a pull request"
              >
                Scan branch
              </Button>
            }
          />

          {prs && prs.length === 0 ? (
            <EmptyState
              icon={
                <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75">
                  <circle cx="6" cy="6" r="2.5" />
                  <circle cx="6" cy="18" r="2.5" />
                  <path d="M6 8.5v7" strokeLinecap="round" />
                </svg>
              }
              title="No open pull requests"
              description="This repository has nothing open right now. You can still review the default branch."
            />
          ) : (
            <ul className="divide-y divide-line">
              {prs?.map((pr) => (
                <li key={pr.number} className="px-5 py-4 transition-colors hover:bg-elevated/50">
                  <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-xs text-ink-faint">#{pr.number}</span>
                        {pr.draft && (
                          <span className="rounded border border-line bg-elevated px-1.5 py-0.5 text-2xs text-ink-dim">
                            draft
                          </span>
                        )}
                      </div>
                      <p className="mt-1 truncate text-sm font-medium text-ink">{pr.title}</p>
                      <p className="mt-1 truncate text-xs text-ink-faint">
                        {pr.author} · <span className="font-mono">{pr.head}</span> →{' '}
                        <span className="font-mono">{pr.base}</span> · {timeAgo(pr.updated_at)}
                      </p>
                    </div>

                    <div className="flex shrink-0 items-center gap-2">
                      <a
                        href={pr.html_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="rounded-lg px-3 py-2 text-xs text-ink-dim transition-colors hover:text-ink"
                      >
                        GitHub
                      </a>
                      <Button
                        size="sm"
                        onClick={() => review(pr.number)}
                        disabled={reviewing !== null}
                      >
                        {reviewing === pr.number ? (
                          <>
                            <Spinner size={12} />
                            Reviewing
                          </>
                        ) : (
                          'Review'
                        )}
                      </Button>
                    </div>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      )}

      {!repo && !loading && !error && (
        <Card className="mt-6">
          <EmptyState
            icon={
              <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75">
                <circle cx="6" cy="6" r="2.5" />
                <circle cx="6" cy="18" r="2.5" />
                <circle cx="18" cy="18" r="2.5" />
                <path d="M6 8.5v7M8.5 6h5a3 3 0 0 1 3 3v6.5" strokeLinecap="round" />
              </svg>
            }
            title="Load a repository to begin"
            description="Reviewing a pull request analyses only the lines it changes, which is faster and much more precise than scanning the whole tree."
          />
        </Card>
      )}
    </AppShell>
  )
}

/** useSearchParams needs a Suspense boundary for the route to prerender. */
export default function PullRequestsPage() {
  return (
    <Suspense
      fallback={
        <AppShell title="Pull Requests">
          <Skeleton className="h-40" />
        </AppShell>
      }
    >
      <PullRequestsView />
    </Suspense>
  )
}
