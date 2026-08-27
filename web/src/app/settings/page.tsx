'use client'

import { useCallback, useEffect, useState } from 'react'
import { createClientComponentClient } from '@supabase/auth-helpers-nextjs'
import { AppShell } from '@/components/AppShell'
import {
  Button,
  Card,
  CardHeader,
  CodeBlock,
  Field,
  Input,
  Skeleton,
  cx,
  useToast,
} from '@/components/ui'
import { Download, Shield } from 'lucide-react'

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
  const [copying, setCopying] = useState(false)
  const [copied, setCopied] = useState(false)
  const [tokenExpiry, setTokenExpiry] = useState<number | null>(null)
  const [copiedCommand, setCopiedCommand] = useState<string | null>(null)
  const supabase = createClientComponentClient()

  /**
   * Copy a *freshly minted* access token for the CLI.
   *
   * getSession() returns the session cached in localStorage, so reloading the
   * page and copying again handed out the same already-expired token — the CLI
   * then rejected it as expired with no obvious way to get a new one.
   * refreshSession() forces the refresh-token exchange, guaranteeing a token
   * that is valid for a full hour from now.
   */
  const copyCliToken = async () => {
    setCopying(true)
    try {
      let session = (await supabase.auth.refreshSession()).data.session

      // If the refresh token itself is spent, fall back to whatever is cached
      // so a still-valid session is not discarded.
      if (!session?.access_token) {
        session = (await supabase.auth.getSession()).data.session
      }

      if (!session?.access_token) {
        toast.push({
          tone: 'error',
          title: 'Session expired',
          message: 'Sign out and sign in again, then copy the token.',
        })
        return
      }

      const expiresAt = session.expires_at ? session.expires_at * 1000 : null
      if (expiresAt && expiresAt <= Date.now()) {
        toast.push({
          tone: 'error',
          title: 'Could not mint a fresh token',
          message: 'Sign out and sign in again.',
        })
        return
      }

      await navigator.clipboard.writeText(session.access_token)
      setTokenExpiry(expiresAt)
      setCopied(true)
      setTimeout(() => setCopied(false), 4000)

      const minutes = expiresAt ? Math.round((expiresAt - Date.now()) / 60000) : null
      toast.push({
        tone: 'ok',
        title: 'Fresh CLI token copied',
        message: minutes
          ? `Valid for about ${minutes} minutes. Run \`codesentry login\` and paste it now.`
          : 'Run `codesentry login` and paste it when prompted.',
      })
    } catch (err) {
      toast.push({ tone: 'error', title: 'Could not copy', message: (err as Error).message })
    } finally {
      setCopying(false)
    }
  }

  const copyToClipboard = (text: string, label: string) => {
    navigator.clipboard.writeText(text)
    setCopiedCommand(label)
    setTimeout(() => setCopiedCommand(null), 2000)
  }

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

  const installCommands = {
    macLinux: `./install-hooks.sh`,
    windowsPowerShell: `.\\install-hooks.ps1`,
  }

  return (
    <AppShell title="Settings" subtitle={data?.profile.email}>
      {loading ? (
        <div className="space-y-6">
          <Skeleton className="h-56" />
          <Skeleton className="h-44" />
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          {/* Main content - Left side */}
          <div className="lg:col-span-2 space-y-6">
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
                subtitle="Runs reviews through this server, so you need no AI key of your own."
              />
              <div className="space-y-5 p-5">
                <CodeBlock
                  label="1. Install"
                  code={`python3 -m pip install --user "git+https://github.com/Ravi-H-Bhatt/Code-Review.git"`}
                />
                <p className="-mt-3 text-2xs text-ink-faint text-pretty">
                  No clone needed. Use <span className="font-mono">python3 -m pip</span>, not a bare{' '}
                  <span className="font-mono">pip</span> — on macOS that is usually not on PATH.
                </p>

                <div>
                  <CodeBlock
                    label="2. Put codesentry on your PATH (one time)"
                    code={`echo 'export PATH="$(python3 -m site --user-base)/bin:$PATH"' >> ~/.zshrc
source ~/.zshrc
codesentry --version`}
                  />
                  <p className="mt-1.5 text-2xs text-ink-faint text-pretty">
                    <span className="font-mono">pip install --user</span> puts the executable in your
                    Python user bin directory, which macOS does not search by default — that is the
                    cause of <span className="font-mono">zsh: command not found: codesentry</span>.
                    Using bash? Replace <span className="font-mono">~/.zshrc</span> with{' '}
                    <span className="font-mono">~/.bash_profile</span>. If you would rather not edit
                    your shell profile, this always works instead:
                  </p>
                  <CodeBlock
                    code={`python3 -m codesentry.cli --version
python3 -m codesentry.cli login
python3 -m codesentry.cli remote owner/repo`}
                    className="mt-2"
                  />
                </div>

                <div>
                  <CodeBlock label="3. Connect this account" code={`codesentry login`} />
                  <div className="mt-2 flex flex-wrap items-center gap-2">
                    <Button size="sm" variant="secondary" onClick={copyCliToken} loading={copying}>
                      {copied ? 'Copied' : 'Copy CLI token'}
                    </Button>
                    <span className="text-2xs text-ink-faint">
                      Paste at the prompt. Nothing appears while pasting — that is intentional; a
                      character count confirms it registered.
                    </span>
                  </div>
                  {tokenExpiry && (
                    <p className="mt-1.5 text-2xs text-ok">
                      Fresh token copied — valid until{' '}
                      {new Date(tokenExpiry).toLocaleTimeString()}. Each click mints a new one.
                    </p>
                  )}
                  <p className="mt-2 text-2xs text-ink-faint text-pretty">
                    Scripting it instead? Both of these avoid the prompt:
                  </p>
                  <CodeBlock
                    className="mt-1.5"
                    code={`codesentry login --token "PASTE_TOKEN_HERE"
echo "$CODESENTRY_TOKEN" | codesentry login`}
                  />
                  <p className="mt-2 text-2xs text-medium text-pretty">
                    This token grants access to your account — treat it like a password. Prefer the
                    piped form in CI so it does not land in shell history, and run{' '}
                    <span className="font-mono">codesentry logout</span> on machines you no longer use.
                    Tokens expire with your browser session; copy a fresh one if login reports it as
                    expired.
                  </p>
                </div>

                <CodeBlock
                  label="4. Review"
                  code={`codesentry remote owner/repo
codesentry remote owner/repo --pr 42
codesentry remote owner/repo -f markdown -o report.md`}
                />

                <div>
                  <CodeBlock
                    label="5. Block risky pushes (optional)"
                    code={`cd /path/to/your/repo
codesentry install-hooks --fail-on high`}
                  />
                  <p className="mt-1.5 text-2xs text-ink-faint text-pretty">
                    Installs pre-commit and pre-push hooks so a commit or push carrying a
                    high-severity finding is refused before it leaves your machine.
                  </p>
                </div>

                <p className="text-xs text-ink-faint text-pretty">
                  Results appear in this dashboard and count against the same daily quota. Your GitHub
                  token is used server-side, so private repositories work from the CLI too.
                </p>
              </div>
            </Card>
          </div>

          {/* Sidebar - Right side */}
          <div className="space-y-6">
            {/* Git Hooks Installation */}
            <Card>
              <CardHeader 
                title="Git Hooks" 
                subtitle="Prevent pushes with security issues"
              />
              <div className="p-5 space-y-4">
                <div>
                  <div className="flex items-center gap-2 mb-2">
                    <Shield className="w-4 h-4 text-brand" />
                    <h3 className="text-sm font-semibold text-ink">macOS / Linux</h3>
                  </div>
                  <div className="flex items-center gap-2">
                    <code className="flex-1 bg-canvas border border-line text-ink text-xs px-3 py-2 rounded-lg font-mono">
                      {installCommands.macLinux}
                    </code>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => copyToClipboard(installCommands.macLinux, 'macLinux')}
                    >
                      {copiedCommand === 'macLinux' ? '✓' : 'Copy'}
                    </Button>
                  </div>
                </div>

                <div>
                  <div className="flex items-center gap-2 mb-2">
                    <Shield className="w-4 h-4 text-brand" />
                    <h3 className="text-sm font-semibold text-ink">Windows</h3>
                  </div>
                  <div className="flex items-center gap-2">
                    <code className="flex-1 bg-canvas border border-line text-ink text-xs px-3 py-2 rounded-lg font-mono">
                      {installCommands.windowsPowerShell}
                    </code>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => copyToClipboard(installCommands.windowsPowerShell, 'windows')}
                    >
                      {copiedCommand === 'windows' ? '✓' : 'Copy'}
                    </Button>
                  </div>
                </div>

                <div className="pt-4 border-t border-line">
                  <h3 className="text-sm font-semibold text-ink mb-3">Download Scripts</h3>
                  <div className="flex flex-col gap-2">
                    <a
                      href="/install-hooks.sh"
                      download
                      className="inline-flex items-center justify-center gap-2 px-4 py-2 bg-brand text-canvas rounded-lg hover:bg-brand-dark transition-colors text-sm font-medium"
                    >
                      <Download className="w-4 h-4" />
                      install-hooks.sh
                    </a>
                    <a
                      href="/install-hooks.ps1"
                      download
                      className="inline-flex items-center justify-center gap-2 px-4 py-2 bg-brand text-canvas rounded-lg hover:bg-brand-dark transition-colors text-sm font-medium"
                    >
                      <Download className="w-4 h-4" />
                      install-hooks.ps1
                    </a>
                  </div>
                </div>

                <div className="pt-4 border-t border-line">
                  <h3 className="text-sm font-semibold text-ink mb-2">Troubleshooting</h3>
                  <div className="space-y-2 text-xs text-ink-faint">
                    <p>
                      Not executing? Run:{' '}
                      <code className="bg-canvas px-1 rounded">chmod +x .git/hooks/*</code>
                    </p>
                    <p>
                      Test manually:{' '}
                      <code className="bg-canvas px-1 rounded">.git/hooks/pre-push</code>
                    </p>
                  </div>
                </div>
              </div>
            </Card>

            {/* Quick Links */}
            <Card>
              <CardHeader title="Documentation" />
              <div className="p-5 space-y-2">
                <a
                  href="/help"
                  className="block px-3 py-2 text-sm text-brand hover:bg-elevated rounded-lg transition-colors"
                >
                  → AI Help Assistant
                </a>
                <a
                  href="https://github.com/Ravi-H-Bhatt/Code-Review/blob/main/CLI_GUIDE.md"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="block px-3 py-2 text-sm text-brand hover:bg-elevated rounded-lg transition-colors"
                >
                  → CLI Command Reference
                </a>
                <a
                  href="https://github.com/Ravi-H-Bhatt/Code-Review/blob/main/PRE_PUSH_SECURITY.md"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="block px-3 py-2 text-sm text-brand hover:bg-elevated rounded-lg transition-colors"
                >
                  → Pre-push Security Guide
                </a>
              </div>
            </Card>
          </div>
        </div>
      )}
    </AppShell>
  )
}
