'use client'

import { useCallback, useEffect, useState } from 'react'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { AccessGate, AppShell } from '@/components/AppShell'
import {
  Button,
  Card,
  CardHeader,
  EmptyState,
  Field,
  GradePill,
  Input,
  Modal,
  SeverityBadge,
  Skeleton,
  Spinner,
  Stat,
  StatusBadge,
  useToast,
} from '@/components/ui'

type Profile = {
  email: string
  role: 'user' | 'admin'
  status: 'pending' | 'approved' | 'suspended'
  scan_quota_per_day: number
  scans_used_today: number
  github_connected?: boolean
}

/** Admin quota is unmetered, so never show them the exhausted warning. */

type Stats = {
  total_scans: number
  total_findings: number
  critical_findings: number
  high_findings: number
  repos_scanned: number
  avg_duration_ms: number
  /** null for admins, who are unmetered. */
  quota_remaining: number | null
  quota_total: number | null
  unlimited?: boolean
}

type Scan = {
  id: string
  repository_url: string
  pr_number: number | null
  status: string
  findings_count: number
  critical_count: number
  high_count: number
  medium_count: number
  low_count: number
  grade: string | null
  risk_score: number | null
  duration_ms: number | null
  error: string | null
  created_at: string
}

function repoName(url: string) {
  if (!url) return '(unnamed)'
  // If it looks like a GitHub URL, strip the prefix
  if (url.startsWith('http://') || url.startsWith('https://')) {
    return url.replace(/^https?:\/\/(www\.)?github\.com\//, '').replace(/\.git$/, '')
  }
  // Local path like '.' or '/Users/...' → show as-is (it's a user-supplied name)
  return url
}

function timeAgo(iso: string) {
  const secs = Math.floor((Date.now() - new Date(iso).getTime()) / 1000)
  if (secs < 60) return 'just now'
  const mins = Math.floor(secs / 60)
  if (mins < 60) return `${mins}m ago`
  const hrs = Math.floor(mins / 60)
  if (hrs < 24) return `${hrs}h ago`
  return `${Math.floor(hrs / 24)}d ago`
}

export default function DashboardPage() {
  const router = useRouter()
  const toast = useToast()

  const [profile, setProfile] = useState<Profile | null>(null)
  const [stats, setStats] = useState<Stats | null>(null)
  const [scans, setScans] = useState<Scan[]>([])
  const [loading, setLoading] = useState(true)

  const [modalOpen, setModalOpen] = useState(false)
  const [repo, setRepo] = useState('')
  const [pr, setPr] = useState('')
  const [scanning, setScanning] = useState(false)
  const [scanError, setScanError] = useState<{ title: string; detail?: string } | null>(null)
  const [phase, setPhase] = useState('')

  const load = useCallback(async () => {
    try {
      const [pRes, sRes] = await Promise.all([fetch('/api/profile'), fetch('/api/scans?limit=12')])

      if (pRes.status === 401) {
        router.push('/login')
        return
      }
      if (pRes.ok) {
        const data = await pRes.json()
        setProfile(data.profile)
        setStats(data.stats)
      }
      if (sRes.ok) {
        const data = await sRes.json()
        setScans(data.scans ?? [])
      }
    } finally {
      setLoading(false)
    }
  }, [router])

  useEffect(() => {
    load()
  }, [load])

  /* A scan is synchronous but slow. Narrate the phases so the wait is legible. */
  useEffect(() => {
    if (!scanning) return
    const phases: string[] = [
      'Resolving repository…',
      'Fetching source files…',
      'Running secret and pattern analysers…',
      'Asking the model to review the highest-risk files…',
      'Scoring and saving findings…',
    ]
    let i = 0
    setPhase(phases[0] ?? '')
    const timer = setInterval(() => {
      i = Math.min(i + 1, phases.length - 1)
      setPhase(phases[i] ?? '')
    }, 3500)
    return () => clearInterval(timer)
  }, [scanning])

  const submitScan = async (e: React.FormEvent) => {
    e.preventDefault()
    setScanning(true)
    setScanError(null)

    try {
      const res = await fetch('/api/scan', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ repository_url: repo.trim(), pr_number: pr.trim() || null }),
      })
      const data = await res.json()

      if (!res.ok) {
        setScanError({ title: data.error ?? 'Scan failed', detail: data.message })
        return
      }

      const s = data.summary

      /*
       * "0 findings" is ambiguous: it can mean a clean repository or that
       * nothing was actually inspected. Say which, so a silent failure is not
       * mistaken for a pass.
       */
      if (s.findings_count === 0 && s.files_analysed === 0) {
        toast.push({
          tone: 'error',
          title: 'Nothing was analysed',
          message:
            'No reviewable source files were found, so this is not a clean result. Check the branch or pull request has source files, and see the scan page for details.',
        })
      } else if (s.findings_count === 0) {
        toast.push({
          tone: 'ok',
          title: `Clean · grade ${s.grade}`,
          message: `No issues found across ${s.files_analysed} file${s.files_analysed === 1 ? '' : 's'} in ${(s.duration_ms / 1000).toFixed(1)}s.`,
        })
      } else {
        toast.push({
          tone: s.counts.critical > 0 || s.counts.high > 0 ? 'error' : 'info',
          title: `Grade ${s.grade} · ${s.findings_count} finding${s.findings_count === 1 ? '' : 's'}`,
          message: `${repoName(repo)} — ${s.files_analysed} files in ${(s.duration_ms / 1000).toFixed(1)}s`,
        })
      }

      // Surface non-fatal degradations (AI unavailable, repo truncated).
      for (const note of s.notes ?? []) {
        toast.push({ tone: 'info', title: 'Note', message: note })
      }

      setModalOpen(false)
      setRepo('')
      setPr('')
      router.push(`/scans/${data.scan_id}`)
    } catch (err) {
      setScanError({
        title: 'Could not reach the server',
        detail: (err as Error).message,
      })
    } finally {
      setScanning(false)
    }
  }

  const newScanButton = (
    <Button
      onClick={() => {
        setScanError(null)
        setModalOpen(true)
      }}
      icon={
        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5">
          <path d="M12 5v14M5 12h14" strokeLinecap="round" />
        </svg>
      }
    >
      New scan
    </Button>
  )

  // Admins are unmetered, so the quota warnings must not apply to them.
  const unlimited = stats?.unlimited === true || profile?.role === 'admin'
  const quotaExhausted = !unlimited && stats != null && (stats.quota_remaining ?? 0) <= 0

  return (
    <AppShell
      title="Dashboard"
      subtitle={profile ? profile.email : undefined}
      actions={profile?.status === 'approved' ? newScanButton : undefined}
    >
      {loading ? (
        <div className="space-y-6">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {[0, 1, 2, 3].map((i) => (
              <Skeleton key={i} className="h-32" />
            ))}
          </div>
          <Skeleton className="h-72" />
        </div>
      ) : (
        <AccessGate status={profile?.status}>
          {/* ---- metrics ---- */}
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Stat
              label="Scans run"
              value={stats?.total_scans ?? 0}
              hint={`${stats?.repos_scanned ?? 0} repositories`}
            />
            <Stat
              label="Open findings"
              value={stats?.total_findings ?? 0}
              hint="across all scans"
            />
            <Stat
              label="Critical"
              value={stats?.critical_findings ?? 0}
              tone={stats?.critical_findings ? 'critical' : 'default'}
              hint={stats?.high_findings ? `${stats.high_findings} high severity` : 'none outstanding'}
            />
            <Stat
              label="Quota left today"
              value={unlimited ? '∞' : (stats?.quota_remaining ?? 0)}
              tone={unlimited ? 'brand' : quotaExhausted ? 'critical' : 'brand'}
              hint={unlimited ? 'unlimited (administrator)' : `of ${stats?.quota_total ?? 0} per day`}
            />
          </div>

          {/* ---- GitHub token nudge: the main cause of scan failures ---- */}
          {profile && !profile.github_connected && (
            <Card className="mt-6 p-5">
              <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
                <div className="min-w-0">
                  <p className="text-sm font-medium">Connect GitHub for higher limits</p>
                  <p className="mt-1 text-sm text-ink-dim text-pretty">
                    Without a token, GitHub allows 60 requests per hour and only public repositories.
                    Adding a read-only token raises that to 5,000 and unlocks private repos.
                  </p>
                </div>
                <Link href="/settings" className="shrink-0">
                  <Button variant="secondary" size="sm">
                    Connect
                  </Button>
                </Link>
              </div>
            </Card>
          )}

          {/* ---- recent scans ---- */}
          <Card className="mt-6 overflow-hidden">
            <CardHeader
              title="Recent scans"
              subtitle={scans.length ? `${scans.length} most recent` : undefined}
            />

            {scans.length === 0 ? (
              <EmptyState
                icon={
                  <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75">
                    <circle cx="11" cy="11" r="7" />
                    <path d="m20 20-3.5-3.5" strokeLinecap="round" />
                  </svg>
                }
                title="No scans yet"
                description="Point CodeSentinel at a GitHub repository, or add a pull request number to review just that change."
                action={newScanButton}
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b border-line text-left text-2xs uppercase tracking-wide text-ink-faint">
                      <th className="px-5 py-3 font-medium">Target</th>
                      <th className="px-5 py-3 font-medium">Status</th>
                      <th className="px-5 py-3 font-medium">Grade</th>
                      <th className="px-5 py-3 font-medium">Findings</th>
                      <th className="px-5 py-3 font-medium">When</th>
                      <th className="px-5 py-3" />
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {scans.map((scan) => (
                      <tr key={scan.id} className="transition-colors hover:bg-elevated/60">
                        <td className="px-5 py-3.5">
                          <div className="flex items-center gap-2">
                            <span className="truncate font-mono text-xs text-ink">
                              {repoName(scan.repository_url)}
                            </span>
                            {scan.pr_number && (
                              <span className="shrink-0 rounded border border-line bg-elevated px-1.5 py-0.5 font-mono text-2xs text-ink-dim">
                                #{scan.pr_number}
                              </span>
                            )}
                          </div>
                        </td>
                        <td className="px-5 py-3.5">
                          <StatusBadge status={scan.status} />
                          {scan.status === 'failed' && scan.error && (
                            <p className="mt-1 max-w-xs truncate text-2xs text-ink-faint" title={scan.error}>
                              {scan.error}
                            </p>
                          )}
                        </td>
                        <td className="px-5 py-3.5">
                          {scan.grade ? <GradePill grade={scan.grade} size="sm" /> : <span className="text-ink-faint">—</span>}
                        </td>
                        <td className="px-5 py-3.5">
                          {scan.status !== 'completed' ? (
                            <span className="text-ink-faint">—</span>
                          ) : scan.findings_count === 0 ? (
                            <span className="text-xs text-ok">Clean</span>
                          ) : (
                            <div className="flex flex-wrap gap-1">
                              {scan.critical_count > 0 && (
                                <SeverityBadge severity="critical" count={scan.critical_count} />
                              )}
                              {scan.high_count > 0 && (
                                <SeverityBadge severity="high" count={scan.high_count} />
                              )}
                              {scan.critical_count === 0 && scan.high_count === 0 && (
                                <span className="nums text-xs text-ink-dim">
                                  {scan.findings_count} low risk
                                </span>
                              )}
                            </div>
                          )}
                        </td>
                        <td className="whitespace-nowrap px-5 py-3.5 text-xs text-ink-faint">
                          {timeAgo(scan.created_at)}
                        </td>
                        <td className="px-5 py-3.5 text-right">
                          <div className="flex items-center justify-end gap-2">
                            <Link
                              href={`/scans/${scan.id}`}
                              className="text-xs font-medium text-brand transition-opacity hover:opacity-80"
                            >
                              View
                            </Link>
                            <button
                              onClick={async () => {
                                if (!confirm('Delete this scan? This cannot be undone.')) return
                                try {
                                  const res = await fetch(`/api/scans/${scan.id}`, { method: 'DELETE' })
                                  if (res.ok) {
                                    toast.push({ tone: 'ok', title: 'Scan deleted' })
                                    load()
                                  } else {
                                    const body = await res.json()
                                    toast.push({ tone: 'error', title: body.error || 'Could not delete' })
                                  }
                                } catch (err) {
                                  toast.push({ tone: 'error', title: 'Delete failed', message: (err as Error).message })
                                }
                              }}
                              className="text-xs font-medium text-medium transition-opacity hover:opacity-80"
                              title="Delete scan"
                            >
                              ✕
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </AccessGate>
      )}

      {/* ---------------- new scan modal ---------------- */}
      <Modal
        open={modalOpen}
        onClose={() => !scanning && setModalOpen(false)}
        title="New scan"
        description="Reviews run on the server and take roughly 5-30 seconds."
      >
        {scanning ? (
          <div className="py-6 text-center">
            <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full border border-brand/30 bg-brand/10 text-brand animate-pulse-ring">
              <Spinner size={20} />
            </div>
            <p className="mt-4 text-sm font-medium">{phase}</p>
            <p className="mt-1 text-xs text-ink-faint">
              Reviewing {repoName(repo)}
              {pr ? ` · pull request #${pr}` : ''}
            </p>
          </div>
        ) : (
          <form onSubmit={submitScan} className="space-y-4">
            {scanError && (
              <div
                role="alert"
                className="animate-rise rounded-lg border border-critical/30 bg-critical/10 p-3.5"
              >
                <p className="text-sm font-medium text-critical">{scanError.title}</p>
                {scanError.detail && (
                  <p className="mt-1 text-xs text-ink-dim text-pretty">{scanError.detail}</p>
                )}
              </div>
            )}

            <Field
              label="Repository"
              hint="A GitHub URL, or the short form owner/repo."
            >
              <Input
                value={repo}
                onChange={(e) => setRepo(e.target.value)}
                placeholder="https://github.com/vercel/next.js"
                required
                autoFocus
                spellCheck={false}
              />
            </Field>

            <Field
              label="Pull request number"
              hint="Optional. Leave blank to review the default branch instead of a single change."
            >
              <Input
                value={pr}
                onChange={(e) => setPr(e.target.value)}
                placeholder="482"
                inputMode="numeric"
              />
            </Field>

            {quotaExhausted && (
              <p className="rounded-lg border border-medium/30 bg-medium/10 p-3 text-xs text-medium">
                You have used every scan in today&apos;s quota. This request will be rejected until
                the quota resets at midnight UTC.
              </p>
            )}

            <div className="flex gap-3 pt-2">
              <Button
                type="button"
                variant="secondary"
                className="flex-1"
                onClick={() => setModalOpen(false)}
              >
                Cancel
              </Button>
              <Button type="submit" className="flex-1" disabled={!repo.trim()}>
                Run review
              </Button>
            </div>
          </form>
        )}
      </Modal>
    </AppShell>
  )
}
