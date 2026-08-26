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
  SeverityBadge,
  Skeleton,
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
  risk_score: number | null
  created_at: string
}

type RepoGroup = {
  url: string
  name: string
  scans: number
  latest: Scan
  openCritical: number
  openHigh: number
}

function repoName(url: string) {
  return url.replace(/^https?:\/\/(www\.)?github\.com\//, '').replace(/\.git$/, '')
}

/**
 * Repositories are derived from scan history rather than stored separately —
 * there is no separate "connect a repo" step, so the scan log is the source of
 * truth for what you have looked at.
 */
export default function RepositoriesPage() {
  const router = useRouter()
  const toast = useToast()
  const [scans, setScans] = useState<Scan[]>([])
  const [loading, setLoading] = useState(true)
  const [rescanning, setRescanning] = useState<string | null>(null)

  const load = useCallback(async () => {
    const res = await fetch('/api/scans?limit=100')
    if (res.ok) {
      const data = await res.json()
      setScans(data.scans ?? [])
    }
    setLoading(false)
  }, [])

  useEffect(() => {
    load()
  }, [load])

  const repos = useMemo<RepoGroup[]>(() => {
    const map = new Map<string, Scan[]>()
    for (const s of scans) {
      const list = map.get(s.repository_url) ?? []
      list.push(s)
      map.set(s.repository_url, list)
    }

    return [...map.entries()]
      .flatMap(([url, list]) => {
        const sorted = list.sort(
          (a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime()
        )
        const latest = sorted[0]
        if (!latest) return []

        const completed = sorted.filter((s) => s.status === 'completed')
        return [
          {
            url,
            name: repoName(url),
            scans: list.length,
            latest,
            openCritical: completed[0]?.critical_count ?? 0,
            openHigh: completed[0]?.high_count ?? 0,
          },
        ]
      })
      .sort(
        (a, b) =>
          b.openCritical - a.openCritical ||
          new Date(b.latest.created_at).getTime() - new Date(a.latest.created_at).getTime()
      )
  }, [scans])

  const rescan = async (url: string) => {
    setRescanning(url)
    try {
      const res = await fetch('/api/scan', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ repository_url: url }),
      })
      const data = await res.json()

      if (!res.ok) {
        toast.push({ tone: 'error', title: data.error ?? 'Scan failed', message: data.message })
        return
      }
      router.push(`/scans/${data.scan_id}`)
    } finally {
      setRescanning(null)
    }
  }

  return (
    <AppShell
      title="Repositories"
      subtitle="Everything you have reviewed, worst risk first"
      actions={
        <Link href="/dashboard">
          <Button size="sm">New scan</Button>
        </Link>
      }
    >
      {loading ? (
        <div className="grid gap-4 sm:grid-cols-2">
          {[0, 1, 2, 3].map((i) => (
            <Skeleton key={i} className="h-40" />
          ))}
        </div>
      ) : repos.length === 0 ? (
        <Card>
          <EmptyState
            icon={
              <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75">
                <path d="M4 4h10l2 2h4v12a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2Z" strokeLinejoin="round" />
              </svg>
            }
            title="No repositories yet"
            description="Repositories show up here after their first scan, together with the latest grade and any outstanding critical findings."
            action={
              <Link href="/dashboard">
                <Button>Run your first scan</Button>
              </Link>
            }
          />
        </Card>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2">
          {repos.map((repo) => (
            <Card key={repo.url} interactive className="flex flex-col p-5">
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <p className="truncate font-mono text-sm text-ink">{repo.name}</p>
                  <p className="mt-1 text-xs text-ink-faint">
                    {repo.scans} scan{repo.scans === 1 ? '' : 's'} ·{' '}
                    {new Date(repo.latest.created_at).toLocaleDateString()}
                  </p>
                </div>
                {repo.latest.grade && <GradePill grade={repo.latest.grade} />}
              </div>

              <div className="mt-4 flex flex-wrap gap-1.5">
                {repo.openCritical > 0 && (
                  <SeverityBadge severity="critical" count={repo.openCritical} />
                )}
                {repo.openHigh > 0 && <SeverityBadge severity="high" count={repo.openHigh} />}
                {repo.openCritical === 0 && repo.openHigh === 0 && (
                  <span className="rounded-md border border-ok/25 bg-ok/10 px-2 py-0.5 text-2xs font-semibold uppercase tracking-wide text-ok">
                    no high risk
                  </span>
                )}
              </div>

              <div className="mt-5 flex gap-2 border-t border-line pt-4">
                <Link href={`/scans/${repo.latest.id}`} className="flex-1">
                  <Button variant="secondary" size="sm" className="w-full">
                    Latest report
                  </Button>
                </Link>
                <Button
                  size="sm"
                  className="flex-1"
                  loading={rescanning === repo.url}
                  disabled={rescanning !== null}
                  onClick={() => rescan(repo.url)}
                >
                  Re-scan
                </Button>
              </div>
            </Card>
          ))}
        </div>
      )}

      <Card className="mt-6">
        <CardHeader
          title="Reviewing private repositories"
          subtitle="GitHub only exposes private code to an authenticated caller."
        />
        <div className="space-y-3 p-5 text-sm text-ink-dim">
          <p className="text-pretty">
            Add a read-only personal access token in Settings. Without one, GitHub caps requests at 60
            per hour and refuses private repositories entirely — which surfaces as a
            &ldquo;repository not found&rdquo; error even when the name is correct.
          </p>
          <Link href="/settings">
            <Button variant="secondary" size="sm">
              Open settings
            </Button>
          </Link>
        </div>
      </Card>
    </AppShell>
  )
}
