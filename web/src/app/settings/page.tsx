'use client'

import { useCallback, useEffect, useState } from 'react'
import { AppShell } from '@/components/AppShell'
import {
  Button,
  Card,
  CardHeader,
  Field,
  Input,
  Skeleton,
  cx,
  useToast,
} from '@/components/ui'

type Settings = {
  profile: {
    email: string
    full_name: string | null
    role: string
    status: string
    scan_quota_per_day: number
    scans_used_today: number
    ai_provider: string
  }
  github: { connected: boolean; hint: string | null }
  server: { ai_configured: boolean; providers: string[] }
}

export default function SettingsPage() {
  const toast = useToast()
  const [data, setData] = useState<Settings | null>(null)
  const [loading, setLoading] = useState(true)
  const [token, setToken] = useState('')
  const [saving, setSaving] = useState(false)

  const load = useCallback(async () => {
    const res = await fetch('/api/settings')
    if (res.ok) setData(await res.json())
    setLoading(false)
  }, [])

  useEffect(() => {
    load()
  }, [load])

  const saveToken = async (e: React.FormEvent) => {
    e.preventDefault()
    setSaving(true)
    try {
      const res = await fetch('/api/settings', {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ github_token: token.trim() }),
      })
      const body = await res.json()

      if (!res.ok) {
        toast.push({ tone: 'error', title: body.error ?? 'Could not save', message: body.message })
        return
      }

      toast.push({
        tone: 'ok',
        title: 'GitHub connected',
        message: body.github_username ? `Authenticated as ${body.github_username}.` : undefined,
      })
      setToken('')
      await load()
    } finally {
      setSaving(false)
    }
  }

  const disconnect = async () => {
    setSaving(true)
    try {
      const res = await fetch('/api/settings', {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ github_token: null }),
      })
      if (res.ok) {
        toast.push({ tone: 'info', title: 'GitHub disconnected' })
        await load()
      }
    } finally {
      setSaving(false)
    }
  }

  return (
    <AppShell title="Settings" subtitle={data?.profile.email}>
      {loading ? (
        <div className="space-y-6">
          <Skeleton className="h-56" />
          <Skeleton className="h-44" />
        </div>
      ) : (
        <div className="space-y-6">
          {/* ---- account ---- */}
          <Card>
            <CardHeader title="Account" />
            <dl className="grid gap-4 p-5 sm:grid-cols-2">
              {(
                [
                  { label: 'Email', value: data?.profile.email ?? '—' },
                  { label: 'Role', value: data?.profile.role ?? '—' },
                  { label: 'Status', value: data?.profile.status ?? '—' },
                  {
                    label: 'Daily quota',
                    value: `${data?.profile.scans_used_today ?? 0} of ${
                      data?.profile.scan_quota_per_day ?? 0
                    } used`,
                  },
                ] as const
              ).map((row) => (
                <div key={row.label}>
                  <dt className="text-2xs font-semibold uppercase tracking-wide text-ink-faint">
                    {row.label}
                  </dt>
                  <dd className="mt-1 text-sm text-ink">{row.value}</dd>
                </div>
              ))}
            </dl>
            <p className="border-t border-line px-5 py-3 text-xs text-ink-faint">
              Quotas and roles are managed by an administrator.
            </p>
          </Card>

          {/* ---- GitHub ---- */}
          <Card>
            <CardHeader
              title="GitHub access"
              subtitle="Required for private repositories and for realistic rate limits."
              action={
                <span
                  className={cx(
                    'rounded-md border px-2 py-0.5 text-2xs font-semibold uppercase tracking-wide',
                    data?.github.connected
                      ? 'border-ok/25 bg-ok/10 text-ok'
                      : 'border-medium/25 bg-medium/10 text-medium'
                  )}
                >
                  {data?.github.connected ? 'connected' : 'not connected'}
                </span>
              }
            />

            <div className="p-5">
              {data?.github.connected ? (
                <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
                  <div>
                    <p className="text-sm text-ink">
                      Token stored{' '}
                      <span className="font-mono text-ink-faint">{data.github.hint}</span>
                    </p>
                    <p className="mt-1 text-xs text-ink-faint">
                      Private repositories are available and the rate limit is 5,000 requests/hour.
                    </p>
                  </div>
                  <Button variant="danger" size="sm" onClick={disconnect} loading={saving}>
                    Disconnect
                  </Button>
                </div>
              ) : (
                <form onSubmit={saveToken} className="space-y-4">
                  <Field
                    label="Personal access token"
                    hint="Verified against GitHub before it is saved. Stored on your profile row and never returned to the browser."
                  >
                    <Input
                      value={token}
                      onChange={(e) => setToken(e.target.value)}
                      placeholder="ghp_… or github_pat_…"
                      type="password"
                      spellCheck={false}
                      autoComplete="off"
                    />
                  </Field>

                  <div className="rounded-lg border border-line bg-canvas p-4">
                    <p className="text-xs font-semibold text-ink">How to create one</p>
                    <ol className="mt-2 space-y-1.5 text-xs text-ink-dim">
                      <li>
                        1. Open{' '}
                        <a
                          href="https://github.com/settings/tokens?type=beta"
                          target="_blank"
                          rel="noopener noreferrer"
                          className="text-brand hover:underline"
                        >
                          github.com/settings/tokens
                        </a>{' '}
                        and choose a fine-grained token.
                      </li>
                      <li>2. Select only the repositories you want reviewed.</li>
                      <li>
                        3. Grant <span className="font-mono">Contents: Read-only</span> and{' '}
                        <span className="font-mono">Pull requests: Read-only</span>. Nothing else is
                        needed.
                      </li>
                      <li>4. Set a short expiry and paste the token above.</li>
                    </ol>
                    <p className="mt-3 text-xs text-medium text-pretty">
                      Grant read-only scopes only. A token with write access would let this app modify
                      your repositories, which it never needs to do.
                    </p>
                  </div>

                  <Button type="submit" loading={saving} disabled={!token.trim()}>
                    Verify and save
                  </Button>
                </form>
              )}
            </div>
          </Card>

          {/* ---- AI provider ---- */}
          <Card>
            <CardHeader
              title="AI provider"
              subtitle="Configured server-side through environment variables."
            />
            <div className="p-5">
              {data?.server.ai_configured ? (
                <div className="flex flex-wrap items-center gap-2">
                  {data.server.providers.map((p) => (
                    <span
                      key={p}
                      className="rounded-md border border-brand/25 bg-brand/10 px-2.5 py-1 font-mono text-xs text-brand"
                    >
                      {p}
                    </span>
                  ))}
                  <p className="ml-1 text-xs text-ink-faint">
                    Tried in order; if the first is rate-limited the next takes over.
                  </p>
                </div>
              ) : (
                <div className="rounded-lg border border-medium/30 bg-medium/10 p-4">
                  <p className="text-sm font-medium text-medium">No AI provider configured</p>
                  <p className="mt-1 text-xs text-ink-dim text-pretty">
                    Scans still run and report pattern and secret findings, but there is no model
                    reasoning or summary. Set <span className="font-mono">GEMINI_API_KEY</span> or{' '}
                    <span className="font-mono">GROQ_API_KEY</span> in your deployment environment
                    variables and redeploy.
                  </p>
                </div>
              )}
            </div>
          </Card>

          {/* ---- CLI ---- */}
          <Card>
            <CardHeader
              title="Command line"
              subtitle="Optional. The web app does not require it — reviews run server-side."
            />
            <div className="space-y-3 p-5">
              <p className="text-sm text-ink-dim text-pretty">
                The Python CLI runs the same analysers on your own machine, which is useful for local
                pre-commit checks and for private code you would rather not send to a hosted service.
              </p>
              <pre className="overflow-x-auto rounded-lg border border-line bg-canvas p-4 font-mono text-xs text-ink-dim">
{`git clone https://github.com/Ravi-H-Bhatt/Code-Review.git
cd Code-Review && pip install -e .

export GEMINI_API_KEY=your-key
codesentry scan --url https://github.com/owner/repo`}
              </pre>
              <p className="text-xs text-ink-faint">
                The CLI verifies your account is approved and counts against the same daily quota.
              </p>
            </div>
          </Card>
        </div>
      )}
    </AppShell>
  )
}
