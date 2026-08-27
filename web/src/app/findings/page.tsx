'use client'

import { useCallback, useEffect, useMemo, useState } from 'react'
import Link from 'next/link'
import { AppShell } from '@/components/AppShell'
import {
  Button,
  Card,
  CardHeader,
  EmptyState,
  Input,
  SeverityBadge,
  Select,
  Skeleton,
  StatusBadge,
  cx,
  useToast,
  type Severity,
} from '@/components/ui'

type Row = {
  id: string
  scan_id: string
  severity: Severity
  category: string
  rule_id: string
  file_path: string
  line_start: number | null
  title: string
  recommendation: string | null
  description: string | null
  status: string
  repository_url: string | null
  pr_number: number | null
  created_at: string
}

const ORDER: Severity[] = ['critical', 'high', 'medium', 'low', 'info']

function repoName(url: string | null) {
  if (!url) return 'unknown'
  if (url.startsWith('http://') || url.startsWith('https://')) {
    return url.replace(/^https?:\/\/(www\.)?github\.com\//, '').replace(/\.git$/, '')
  }
  return url
}

/** Cross-scan triage queue: everything still open, worst first. */
export default function FindingsPage() {
  const toast = useToast()
  const [rows, setRows] = useState<Row[]>([])
  const [loading, setLoading] = useState(true)
  const [severity, setSeverity] = useState<'all' | Severity>('all')
  const [status, setStatus] = useState('open')
  const [search, setSearch] = useState('')

  const load = useCallback(async () => {
    setLoading(true)
    const res = await fetch('/api/findings?limit=300')
    if (res.ok) {
      const data = await res.json()
      setRows(data.findings ?? [])
    }
    setLoading(false)
  }, [])

  useEffect(() => {
    load()
  }, [load])

  const visible = useMemo(() => {
    const q = search.trim().toLowerCase()
    return rows.filter((r) => {
      if (severity !== 'all' && r.severity !== severity) return false
      if (status !== 'all' && r.status !== status) return false
      if (q) {
        const haystack = `${r.title} ${r.file_path} ${r.rule_id} ${repoName(r.repository_url)}`.toLowerCase()
        if (!haystack.includes(q)) return false
      }
      return true
    })
  }, [rows, severity, status, search])

  const openCounts = useMemo(() => {
    const c: Record<Severity, number> = { critical: 0, high: 0, medium: 0, low: 0, info: 0 }
    for (const r of rows) if (r.status === 'open') c[r.severity]++
    return c
  }, [rows])

  const triage = async (row: Row, next: string) => {
    const prev = row.status
    setRows((all) => all.map((r) => (r.id === row.id ? { ...r, status: next } : r)))

    const res = await fetch(`/api/findings/${row.id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ status: next }),
    })

    if (!res.ok) {
      const data = await res.json().catch(() => ({}))
      setRows((all) => all.map((r) => (r.id === row.id ? { ...r, status: prev } : r)))
      toast.push({ tone: 'error', title: data.error ?? 'Update failed', message: data.message })
    }
  }

  return (
    <AppShell
      title="Findings"
      subtitle="Every issue across all of your scans"
      actions={
        <Button variant="secondary" size="sm" onClick={load}>
          Refresh
        </Button>
      }
    >
      {/* severity summary */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
        {ORDER.map((s) => (
          <button
            key={s}
            onClick={() => setSeverity(severity === s ? 'all' : s)}
            className={cx(
              'panel panel-hover p-4 text-left',
              severity === s && 'ring-1 ring-brand/40'
            )}
          >
            <p className="text-2xs font-semibold uppercase tracking-wide text-ink-faint">{s}</p>
            <p
              className={cx(
                'nums mt-1.5 text-2xl font-semibold',
                openCounts[s] > 0
                  ? {
                      critical: 'text-critical',
                      high: 'text-high',
                      medium: 'text-medium',
                      low: 'text-low',
                      info: 'text-info',
                    }[s]
                  : 'text-ink-faint'
              )}
            >
              {openCounts[s]}
            </p>
          </button>
        ))}
      </div>

      <Card className="mt-6 overflow-hidden">
        <CardHeader title="Triage queue" subtitle={`${visible.length} shown`} />

        <div className="flex flex-col gap-3 border-b border-line px-5 py-3 sm:flex-row">
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter by title, file, rule or repository"
            className="sm:flex-1"
          />
          <Select value={status} onChange={(e) => setStatus(e.target.value)} className="sm:w-44">
            <option value="open">Open</option>
            <option value="resolved">Resolved</option>
            <option value="false_positive">False positive</option>
            <option value="ignored">Ignored</option>
            <option value="all">Any status</option>
          </Select>
        </div>

        {loading ? (
          <div className="space-y-2 p-5">
            {[0, 1, 2, 3, 4].map((i) => (
              <Skeleton key={i} className="h-16" />
            ))}
          </div>
        ) : visible.length === 0 ? (
          <EmptyState
            icon={
              <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75">
                <path d="M20 6 9 17l-5-5" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
            }
            title={rows.length === 0 ? 'Nothing to triage' : 'No matches'}
            description={
              rows.length === 0
                ? 'Findings appear here once you have run a scan.'
                : 'Adjust the filters above.'
            }
            action={
              rows.length === 0 ? (
                <Link href="/dashboard">
                  <Button>Run a scan</Button>
                </Link>
              ) : undefined
            }
          />
        ) : (
          <ul className="divide-y divide-line">
            {visible.map((r) => (
              <li
                key={r.id}
                className={cx(
                  'stripe px-5 py-4 pl-6 transition-colors hover:bg-elevated/50',
                  {
                    critical: 'text-critical',
                    high: 'text-high',
                    medium: 'text-medium',
                    low: 'text-low',
                    info: 'text-info',
                  }[r.severity]
                )}
              >
                <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <SeverityBadge severity={r.severity} />
                      {r.status !== 'open' && <StatusBadge status={r.status} />}
                    </div>
                    <p className="mt-1.5 text-sm font-medium text-ink">{r.title}</p>
                    <p className="mt-1 truncate font-mono text-xs text-ink-faint">
                      {repoName(r.repository_url)}
                      {r.pr_number ? `#${r.pr_number}` : ''} · {r.file_path}
                      {r.line_start ? `:${r.line_start}` : ''}
                    </p>
                    {r.recommendation && (
                      <p className="mt-2 text-xs text-ink-dim text-pretty">{r.recommendation}</p>
                    )}
                  </div>

                  <div className="flex shrink-0 flex-wrap gap-2">
                    <Link href={`/scans/${r.scan_id}`}>
                      <Button size="sm" variant="ghost">
                        Open scan
                      </Button>
                    </Link>
                    {r.status === 'open' ? (
                      <>
                        <Button size="sm" variant="secondary" onClick={() => triage(r, 'resolved')}>
                          Resolve
                        </Button>
                        <Button size="sm" variant="ghost" onClick={() => triage(r, 'false_positive')}>
                          Dismiss
                        </Button>
                      </>
                    ) : (
                      <Button size="sm" variant="ghost" onClick={() => triage(r, 'open')}>
                        Reopen
                      </Button>
                    )}
                  </div>
                </div>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </AppShell>
  )
}
