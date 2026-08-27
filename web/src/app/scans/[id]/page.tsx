'use client'

import { useCallback, useEffect, useMemo, useState } from 'react'
import Link from 'next/link'
import { useParams } from 'next/navigation'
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
  Spinner,
  StatusBadge,
  cx,
  useToast,
  type Severity,
} from '@/components/ui'

type Scan = {
  id: string
  repository_url: string
  pr_number: number | null
  pr_title: string | null
  status: string
  findings_count: number
  critical_count: number
  high_count: number
  medium_count: number
  low_count: number
  info_count: number
  grade: string | null
  risk_score: number | null
  duration_ms: number | null
  files_analysed: number | null
  ai_summary: string | null
  ai_provider: string | null
  error: string | null
  created_at: string
}

type Finding = {
  id: string
  severity: Severity
  category: string
  rule_id: string
  file_path: string
  line_start: number | null
  title: string
  description: string | null
  recommendation: string | null
  confidence: number | null
  evidence: string | null
  cwe: string | null
  source: string | null
  status: string
}

const ORDER: Severity[] = ['critical', 'high', 'medium', 'low', 'info']

function repoName(url: string) {
  if (!url) return '(unnamed)'
  if (url.startsWith('http://') || url.startsWith('https://')) {
    return url.replace(/^https?:\/\/(www\.)?github\.com\//, '').replace(/\.git$/, '')
  }
  return url
}

export default function ScanDetailPage() {
  const { id } = useParams<{ id: string }>()
  const toast = useToast()

  const [scan, setScan] = useState<Scan | null>(null)
  const [findings, setFindings] = useState<Finding[]>([])
  const [loading, setLoading] = useState(true)
  const [notFound, setNotFound] = useState(false)

  const [filter, setFilter] = useState<Severity | 'all'>('all')
  const [showResolved, setShowResolved] = useState(false)
  const [expanded, setExpanded] = useState<Set<string>>(new Set())

  const [question, setQuestion] = useState('')
  const [asking, setAsking] = useState(false)
  const [answer, setAnswer] = useState<{ text: string; provider: string } | null>(null)

  // Per-finding Q&A threads, keyed by finding id.
  type ChatTurn = { q: string; a: string; ok: boolean }
  const [findingChat, setFindingChat] = useState<
    Record<string, { busy: boolean; turns: ChatTurn[] }>
  >({})
  const [findingInput, setFindingInput] = useState<Record<string, string>>({})

  const load = useCallback(async () => {
    const res = await fetch(`/api/scans/${id}`)
    if (res.status === 404) {
      setNotFound(true)
      setLoading(false)
      return
    }
    if (res.ok) {
      const data = await res.json()
      setScan(data.scan)
      setFindings(data.findings ?? [])
    }
    setLoading(false)
  }, [id])

  useEffect(() => {
    load()
  }, [load])

  const visible = useMemo(() => {
    return findings.filter((f) => {
      if (filter !== 'all' && f.severity !== filter) return false
      if (!showResolved && f.status !== 'open') return false
      return true
    })
  }, [findings, filter, showResolved])

  const counts = useMemo(() => {
    const c: Record<Severity, number> = { critical: 0, high: 0, medium: 0, low: 0, info: 0 }
    for (const f of findings) if (f.status === 'open') c[f.severity]++
    return c
  }, [findings])

  const toggle = (fid: string) =>
    setExpanded((prev) => {
      const next = new Set(prev)
      if (next.has(fid)) next.delete(fid)
      else next.add(fid)
      return next
    })

  const setStatus = async (finding: Finding, status: string) => {
    const previous = finding.status
    // Optimistic: triage should feel instant.
    setFindings((prev) => prev.map((f) => (f.id === finding.id ? { ...f, status } : f)))

    const res = await fetch(`/api/findings/${finding.id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ status }),
    })

    if (!res.ok) {
      const data = await res.json().catch(() => ({}))
      setFindings((prev) => prev.map((f) => (f.id === finding.id ? { ...f, status: previous } : f)))
      toast.push({
        tone: 'error',
        title: data.error ?? 'Could not update finding',
        message: data.message,
      })
    }
  }

  const ask = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!question.trim()) return
    setAsking(true)
    setAnswer(null)

    try {
      const res = await fetch('/api/ask', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question: question.trim(), scan_id: id }),
      })
      const data = await res.json()
      if (res.ok) {
        setAnswer({ text: data.answer, provider: data.provider })
      } else {
        toast.push({ tone: 'error', title: data.error ?? 'Assistant failed', message: data.message })
      }
    } finally {
      setAsking(false)
    }
  }

  /* ---- per-finding Q&A ---- */
  const askAboutFinding = async (finding: Finding, prompt: string) => {
    setFindingChat((prev) => ({
      ...prev,
      [finding.id]: { ...(prev[finding.id] ?? { turns: [] }), busy: true },
    }))

    try {
      const res = await fetch('/api/ask-finding', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ 
          question: prompt,
          scan_id: id, 
          finding_id: finding.id 
        }),
      })
      const data = await res.json()

      setFindingChat((prev) => {
        const existing = prev[finding.id] ?? { turns: [] }
        return {
          ...prev,
          [finding.id]: {
            busy: false,
            turns: [
              ...existing.turns,
              {
                q: prompt,
                a: data.answer || (data.error ? `Error: ${data.error}` : 'No response'),
                ok: data.success,
              },
            ],
          },
        }
      })
    } catch (err) {
      setFindingChat((prev) => {
        const existing = prev[finding.id] ?? { turns: [] }
        return {
          ...prev,
          [finding.id]: {
            busy: false,
            turns: [...existing.turns, { q: prompt, a: `Connection error: ${(err as Error).message}`, ok: false }],
          },
        }
      })
    }
  }

  if (loading) {
    return (
      <AppShell title="Scan">
        <div className="space-y-6">
          <Skeleton className="h-40" />
          <Skeleton className="h-64" />
        </div>
      </AppShell>
    )
  }

  if (notFound || !scan) {
    return (
      <AppShell title="Scan">
        <Card>
          <EmptyState
            title="Scan not found"
            description="This scan does not exist, or it belongs to another account."
            action={
              <Link href="/dashboard">
                <Button variant="secondary">Back to dashboard</Button>
              </Link>
            }
          />
        </Card>
      </AppShell>
    )
  }

  return (
    <AppShell
      title={repoName(scan.repository_url)}
      subtitle={
        scan.pr_number
          ? `Pull request #${scan.pr_number}${scan.pr_title ? ` · ${scan.pr_title}` : ''}`
          : 'Default branch review'
      }
      actions={
        <Button
          size="sm"
          onClick={() => window.open(`/scans/${id}/report?print=1`, '_blank')}
          icon={
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
              <path d="M12 3v12m0 0 4-4m-4 4-4-4" strokeLinecap="round" strokeLinejoin="round" />
              <path d="M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2" strokeLinecap="round" />
            </svg>
          }
        >
          Download report
        </Button>
      }
    >
      {/* ---- verdict ---- */}
      <Card className="p-6">
        <div className="flex flex-wrap items-start gap-6">
          <div className="flex items-center gap-4">
            <GradePill grade={scan.grade ?? '?'} size="lg" />
            <div>
              <p className="nums text-2xl font-semibold tracking-tight">
                {scan.risk_score ?? 0}
                <span className="text-base font-normal text-ink-faint">/100</span>
              </p>
              <p className="text-xs text-ink-faint">risk score</p>
            </div>
          </div>

          <div className="hidden h-14 w-px bg-line sm:block" />

          <div className="grid flex-1 grid-cols-2 gap-x-8 gap-y-3 sm:grid-cols-4">
            <div>
              <p className="text-2xs uppercase tracking-wide text-ink-faint">Status</p>
              <div className="mt-1">
                <StatusBadge status={scan.status} />
              </div>
            </div>
            <div>
              <p className="text-2xs uppercase tracking-wide text-ink-faint">Findings</p>
              <p className="nums mt-1 text-sm">{scan.findings_count}</p>
            </div>
            <div>
              <p className="text-2xs uppercase tracking-wide text-ink-faint">Files</p>
              <p className="nums mt-1 text-sm">{scan.files_analysed ?? 0}</p>
            </div>
            <div>
              <p className="text-2xs uppercase tracking-wide text-ink-faint">Duration</p>
              <p className="nums mt-1 text-sm">
                {scan.duration_ms ? `${(scan.duration_ms / 1000).toFixed(1)}s` : '—'}
              </p>
            </div>
          </div>
        </div>

        {scan.status === 'failed' && scan.error && (
          <div className="mt-5 rounded-lg border border-critical/30 bg-critical/10 p-4">
            <p className="text-sm font-medium text-critical">This scan failed</p>
            <p className="mt-1 text-xs text-ink-dim text-pretty">{scan.error}</p>
          </div>
        )}

        {scan.ai_summary && (
          <div className="mt-5 rounded-lg border border-line bg-canvas p-4">
            <div className="flex items-center gap-2">
              <span className="text-2xs font-semibold uppercase tracking-wide text-brand">
                Model summary
              </span>
              {scan.ai_provider && (
                <span className="font-mono text-2xs text-ink-faint">{scan.ai_provider}</span>
              )}
            </div>
            <p className="mt-2 text-sm text-ink-dim text-pretty">{scan.ai_summary}</p>
          </div>
        )}
      </Card>

      {/* ---- assistant ---- */}
      <Card className="mt-6">
        <CardHeader
          title="Ask about this review"
          subtitle="Questions are answered against the actual changed files, not just the finding list."
        />
        <div className="p-5">
          <form onSubmit={ask} className="flex flex-col gap-2 sm:flex-row">
            <Input
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="What does this pull request change, and is the auth logic safe?"
              maxLength={500}
            />
            <Button type="submit" loading={asking} disabled={!question.trim()} className="sm:w-32">
              {asking ? 'Thinking' : 'Ask'}
            </Button>
          </form>

          {!answer && !asking && (
            <div className="mt-3 flex flex-wrap gap-2">
              {[
                'Summarise what changed and why it matters',
                'Which finding should I fix first?',
                'Are any of these likely false positives?',
              ].map((q) => (
                <button
                  key={q}
                  onClick={() => setQuestion(q)}
                  className="rounded-full border border-line bg-elevated px-3 py-1 text-xs text-ink-dim transition-colors hover:border-line-strong hover:text-ink"
                >
                  {q}
                </button>
              ))}
            </div>
          )}

          {answer && (
            <div className="animate-rise mt-4 rounded-lg border border-line bg-canvas p-4">
              <p className="whitespace-pre-wrap text-sm text-ink-dim text-pretty">{answer.text}</p>
              <p className="mt-3 font-mono text-2xs text-ink-faint">answered by {answer.provider}</p>
            </div>
          )}
        </div>
      </Card>

      {/* ---- findings ---- */}
      <Card className="mt-6 overflow-hidden">
        <CardHeader
          title="Findings"
          subtitle={`${visible.length} shown of ${findings.length}`}
          action={
            <div className="flex items-center gap-3">
              {/* Clear All / Collapse All Button */}
              {expanded.size > 0 && (
                <button
                  onClick={() => setExpanded(new Set())}
                  className="flex items-center gap-1.5 rounded-md border border-line bg-elevated px-3 py-1.5 text-xs font-medium text-ink-dim transition-all hover:border-brand/40 hover:bg-brand/10 hover:text-brand"
                >
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                    <path d="M18 6 6 18M6 6l12 12" strokeLinecap="round" strokeLinejoin="round" />
                  </svg>
                  Collapse All
                </button>
              )}
              
              <label className="flex cursor-pointer items-center gap-2 text-xs text-ink-dim">
                <input
                  type="checkbox"
                  checked={showResolved}
                  onChange={(e) => setShowResolved(e.target.checked)}
                  className="h-3.5 w-3.5 rounded border-line bg-canvas accent-brand"
                />
                Include triaged
              </label>
            </div>
          }
        />

        {/* severity filter */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-3">
          <div className="flex flex-wrap gap-2">
            <button
              onClick={() => setFilter('all')}
              className={cx(
                'rounded-md border px-2.5 py-1 text-2xs font-semibold uppercase tracking-wide transition-colors',
                filter === 'all'
                  ? 'border-brand/40 bg-brand/10 text-brand'
                  : 'border-line bg-elevated text-ink-dim hover:text-ink'
              )}
            >
              All {findings.filter((f) => f.status === 'open').length}
            </button>
            {ORDER.filter((s) => counts[s] > 0).map((s) => (
              <button key={s} onClick={() => setFilter(s)} className={cx(filter === s && 'ring-1 ring-brand/40 rounded-md')}>
                <SeverityBadge severity={s} count={counts[s]} />
              </button>
            ))}
          </div>
          
          {/* Expand All button (when nothing expanded) */}
          {visible.length > 0 && expanded.size === 0 && (
            <button
              onClick={() => setExpanded(new Set(visible.map(f => f.id)))}
              className="flex items-center gap-1.5 rounded-md border border-line bg-elevated px-3 py-1.5 text-xs font-medium text-ink-dim transition-all hover:border-brand/40 hover:bg-brand/10 hover:text-brand"
            >
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                <path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
              Expand All
            </button>
          )}
        </div>

        {visible.length === 0 ? (
          <EmptyState
            icon={
              <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75">
                <path d="M20 6 9 17l-5-5" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
            }
            title={
              findings.length === 0
                ? (scan.files_analysed ?? 0) === 0
                  ? 'Nothing was analysed'
                  : 'No findings'
                : 'Nothing matches this filter'
            }
            description={
              findings.length === 0
                ? (scan.files_analysed ?? 0) === 0
                  ? 'No reviewable source files were found, so this is not a clean result. Lockfiles, binaries and vendored directories are skipped — check the target actually contains source code.'
                  : `The analysers and the model found no issues across ${scan.files_analysed} reviewed file${scan.files_analysed === 1 ? '' : 's'}.`
                : 'Clear the severity filter or include triaged findings.'
            }
          />
        ) : (
          <ul className="divide-y divide-line">
            {visible.map((f) => {
              const open = expanded.has(f.id)
              const tone = {
                critical: 'text-critical',
                high: 'text-high',
                medium: 'text-medium',
                low: 'text-low',
                info: 'text-info',
              }[f.severity]

              return (
                <li key={f.id} className={cx('stripe', tone)}>
                  <button
                    onClick={() => toggle(f.id)}
                    className="flex w-full items-start gap-3 px-5 py-4 pl-6 text-left transition-colors hover:bg-elevated/50"
                    aria-expanded={open}
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <SeverityBadge severity={f.severity} />
                        {f.status !== 'open' && <StatusBadge status={f.status} />}
                        {f.source === 'llm' && (
                          <span className="rounded border border-brand/25 bg-brand/10 px-1.5 py-0.5 text-2xs font-medium text-brand">
                            model
                          </span>
                        )}
                      </div>
                      <p className="mt-1.5 text-sm font-medium text-ink">{f.title}</p>
                      <p className="mt-1 truncate font-mono text-xs text-ink-faint">
                        {f.file_path}
                        {f.line_start ? `:${f.line_start}` : ''}
                        {f.cwe ? ` · ${f.cwe}` : ''}
                      </p>
                    </div>
                    <svg
                      width="16"
                      height="16"
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="2"
                      className={cx(
                        'mt-1 shrink-0 text-ink-faint transition-transform',
                        open && 'rotate-180'
                      )}
                      aria-hidden="true"
                    >
                      <path d="m6 9 6 6 6-6" strokeLinecap="round" />
                    </svg>
                  </button>

                  {open && (
                    <div className="animate-rise space-y-4 px-5 pb-5 pl-6">
                      {f.description && (
                        <div>
                          <p className="text-2xs font-semibold uppercase tracking-wide text-ink-faint">
                            Impact
                          </p>
                          <p className="mt-1 text-sm text-ink-dim text-pretty">{f.description}</p>
                        </div>
                      )}

                      {f.evidence && (
                        <div>
                          <p className="text-2xs font-semibold uppercase tracking-wide text-ink-faint">
                            Evidence
                          </p>
                          <pre className="mt-1 overflow-x-auto rounded-lg border border-line bg-canvas p-3 font-mono text-xs text-ink-dim">
                            {f.evidence}
                          </pre>
                          <p className="mt-1 text-2xs text-ink-faint">
                            Credential values are redacted before storage.
                          </p>
                        </div>
                      )}

                      {f.recommendation && (
                        <div>
                          <p className="text-2xs font-semibold uppercase tracking-wide text-ok">Fix</p>
                          <p className="mt-1 text-sm text-ink-dim text-pretty">{f.recommendation}</p>
                        </div>
                      )}

                      <div className="flex flex-wrap items-center gap-4 text-2xs text-ink-faint">
                        <span className="font-mono">{f.rule_id}</span>
                        <span>{f.category}</span>
                        {f.confidence != null && (
                          <span className="nums">confidence {Math.round(f.confidence * 100)}%</span>
                        )}
                      </div>

                      <div className="flex flex-wrap gap-2">
                        {f.status === 'open' ? (
                          <>
                            <Button size="sm" variant="secondary" onClick={() => setStatus(f, 'resolved')}>
                              Mark resolved
                            </Button>
                            <Button size="sm" variant="ghost" onClick={() => setStatus(f, 'false_positive')}>
                              False positive
                            </Button>
                            <Button size="sm" variant="ghost" onClick={() => setStatus(f, 'ignored')}>
                              Ignore
                            </Button>
                          </>
                        ) : (
                          <Button size="sm" variant="ghost" onClick={() => setStatus(f, 'open')}>
                            Reopen
                          </Button>
                        )}
                      </div>

                      {/* ---- per-finding assistant ---- */}
                      <div className="rounded-lg border border-line bg-canvas p-3">
                        <p className="text-2xs font-semibold uppercase tracking-wide text-brand">
                          Ask about this finding
                        </p>

                        {(findingChat[f.id]?.turns ?? []).map((turn, i) => (
                          <div key={i} className="mt-3 space-y-1.5">
                            <p className="text-xs font-medium text-ink-dim">{turn.q}</p>
                            <p
                              className={cx(
                                'whitespace-pre-wrap rounded-md border p-2.5 text-xs text-pretty',
                                turn.ok
                                  ? 'border-line bg-surface text-ink-dim'
                                  : 'border-critical/30 bg-critical/10 text-critical'
                              )}
                            >
                              {turn.a}
                            </p>
                          </div>
                        ))}

                        {findingChat[f.id]?.busy && (
                          <p className="mt-3 flex items-center gap-2 text-xs text-ink-faint">
                            <Spinner size={12} /> Reading the code…
                          </p>
                        )}

                        <div className="mt-3 flex flex-wrap gap-1.5">
                          {[
                            'Is this a real problem or a false positive?',
                            'Show me exactly how to fix this',
                            'How could an attacker exploit this?',
                          ].map((q) => (
                            <button
                              key={q}
                              disabled={findingChat[f.id]?.busy}
                              onClick={() => askAboutFinding(f, q)}
                              className="rounded-full border border-line bg-elevated px-2.5 py-1 text-2xs text-ink-dim transition-colors hover:border-line-strong hover:text-ink disabled:opacity-50"
                            >
                              {q}
                            </button>
                          ))}
                        </div>

                        <form
                          onSubmit={(e) => {
                            e.preventDefault()
                            const text = (findingInput[f.id] ?? '').trim()
                            if (!text) return
                            askAboutFinding(f, text)
                            setFindingInput((prev) => ({ ...prev, [f.id]: '' }))
                          }}
                          className="mt-2 flex gap-2"
                        >
                          <Input
                            value={findingInput[f.id] ?? ''}
                            onChange={(e) =>
                              setFindingInput((prev) => ({ ...prev, [f.id]: e.target.value }))
                            }
                            placeholder="Ask your own question about this finding"
                            className="text-xs"
                          />
                          <Button
                            type="submit"
                            size="sm"
                            disabled={
                              findingChat[f.id]?.busy || !(findingInput[f.id] ?? '').trim()
                            }
                          >
                            Ask
                          </Button>
                        </form>
                      </div>
                    </div>
                  )}
                </li>
              )
            })}
          </ul>
        )}
      </Card>
    </AppShell>
  )
}
