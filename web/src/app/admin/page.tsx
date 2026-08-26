'use client'

import { useCallback, useEffect, useMemo, useState } from 'react'
import { AppShell } from '@/components/AppShell'
import {
  Button,
  Card,
  CardHeader,
  EmptyState,
  Input,
  Skeleton,
  StatusBadge,
  cx,
  useToast,
} from '@/components/ui'

type AdminUser = {
  user_id: string
  email: string
  full_name: string | null
  avatar_url: string | null
  role: 'user' | 'admin'
  status: 'pending' | 'approved' | 'suspended'
  scan_quota_per_day: number
  scans_used_today: number
  created_at: string
  approved_at: string | null
  total_scans: number
}

/** Approve, suspend, promote and set quotas — no SQL editor required. */
export default function AdminPage() {
  const toast = useToast()
  const [users, setUsers] = useState<AdminUser[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<{ title: string; detail?: string } | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [search, setSearch] = useState('')
  const [quotaDraft, setQuotaDraft] = useState<Record<string, string>>({})

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)

    const res = await fetch('/api/admin/users')
    const data = await res.json().catch(() => ({}))

    if (!res.ok) {
      setError({ title: data.error ?? 'Could not load users', detail: data.message })
    } else {
      setUsers(data.users ?? [])
    }
    setLoading(false)
  }, [])

  useEffect(() => {
    load()
  }, [load])

  const update = async (
    user: AdminUser,
    patch: { status?: string; role?: string; scan_quota_per_day?: number },
    successMessage: string
  ) => {
    setBusy(user.user_id)
    try {
      const res = await fetch(`/api/admin/users/${user.user_id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(patch),
      })
      const data = await res.json().catch(() => ({}))

      if (!res.ok) {
        toast.push({ tone: 'error', title: data.error ?? 'Update failed', message: data.message })
        return
      }

      toast.push({ tone: 'ok', title: successMessage, message: user.email })
      await load()
    } finally {
      setBusy(null)
    }
  }

  const pending = users.filter((u) => u.status === 'pending')

  const visible = useMemo(() => {
    const q = search.trim().toLowerCase()
    if (!q) return users
    return users.filter((u) =>
      `${u.email} ${u.full_name ?? ''} ${u.role} ${u.status}`.toLowerCase().includes(q)
    )
  }, [users, search])

  return (
    <AppShell
      title="Administration"
      subtitle="Approve accounts and manage access"
      actions={
        <Button variant="secondary" size="sm" onClick={load}>
          Refresh
        </Button>
      }
    >
      {error && (
        <div
          role="alert"
          className="mb-6 rounded-xl border border-critical/30 bg-critical/10 p-4"
        >
          <p className="text-sm font-medium text-critical">{error.title}</p>
          {error.detail && <p className="mt-1 text-xs text-ink-dim text-pretty">{error.detail}</p>}
        </div>
      )}

      {/* ---- pending queue, surfaced first ---- */}
      {pending.length > 0 && (
        <Card className="mb-6 border-medium/30">
          <CardHeader
            title={`${pending.length} account${pending.length === 1 ? '' : 's'} awaiting approval`}
            subtitle="These users can sign in but cannot run any scans yet."
          />
          <ul className="divide-y divide-line">
            {pending.map((u) => (
              <li key={u.user_id} className="flex flex-wrap items-center gap-3 px-5 py-4">
                <Avatar user={u} />
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium text-ink">{u.full_name ?? u.email}</p>
                  <p className="truncate text-xs text-ink-faint">{u.email}</p>
                </div>
                <div className="flex gap-2">
                  <Button
                    size="sm"
                    loading={busy === u.user_id}
                    disabled={busy !== null}
                    onClick={() => update(u, { status: 'approved' }, 'Account approved')}
                  >
                    Approve
                  </Button>
                  <Button
                    size="sm"
                    variant="danger"
                    disabled={busy !== null}
                    onClick={() => update(u, { status: 'suspended' }, 'Account rejected')}
                  >
                    Reject
                  </Button>
                </div>
              </li>
            ))}
          </ul>
        </Card>
      )}

      {/* ---- all users ---- */}
      <Card className="overflow-hidden">
        <CardHeader title="All accounts" subtitle={`${users.length} total`} />

        <div className="border-b border-line px-5 py-3">
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter by email, name, role or status"
          />
        </div>

        {loading ? (
          <div className="space-y-2 p-5">
            {[0, 1, 2].map((i) => (
              <Skeleton key={i} className="h-16" />
            ))}
          </div>
        ) : visible.length === 0 ? (
          <EmptyState
            title={users.length === 0 ? 'No accounts yet' : 'No matches'}
            description={
              users.length === 0
                ? 'Accounts appear here as soon as someone signs in with Google.'
                : 'Try a different search term.'
            }
          />
        ) : (
          <ul className="divide-y divide-line">
            {visible.map((u) => (
              <li key={u.user_id} className="px-5 py-4">
                <div className="flex flex-wrap items-start gap-3">
                  <Avatar user={u} />

                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <p className="truncate text-sm font-medium text-ink">
                        {u.full_name ?? u.email}
                      </p>
                      <StatusBadge status={u.status} />
                      {u.role === 'admin' && (
                        <span className="rounded-md border border-brand/25 bg-brand/10 px-2 py-0.5 text-2xs font-semibold uppercase tracking-wide text-brand">
                          admin
                        </span>
                      )}
                    </div>
                    <p className="truncate text-xs text-ink-faint">{u.email}</p>
                    <p className="nums mt-1 text-2xs text-ink-faint">
                      {u.total_scans} scan{Number(u.total_scans) === 1 ? '' : 's'} ·{' '}
                      {u.scans_used_today}/{u.scan_quota_per_day} today · joined{' '}
                      {new Date(u.created_at).toLocaleDateString()}
                    </p>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    {/* quota editor */}
                    <div className="flex items-center gap-1.5">
                      <input
                        type="number"
                        min={0}
                        max={1000}
                        value={quotaDraft[u.user_id] ?? String(u.scan_quota_per_day)}
                        onChange={(e) =>
                          setQuotaDraft((d) => ({ ...d, [u.user_id]: e.target.value }))
                        }
                        className="w-16 rounded-lg border border-line bg-canvas px-2 py-1.5 text-center text-xs text-ink focus:border-brand focus:outline-none"
                        aria-label={`Daily quota for ${u.email}`}
                      />
                      {(quotaDraft[u.user_id] ?? String(u.scan_quota_per_day)) !==
                        String(u.scan_quota_per_day) && (
                        <Button
                          size="sm"
                          variant="secondary"
                          disabled={busy !== null}
                          onClick={() =>
                            update(
                              u,
                              { scan_quota_per_day: Number(quotaDraft[u.user_id]) },
                              'Quota updated'
                            )
                          }
                        >
                          Save
                        </Button>
                      )}
                    </div>

                    {u.status !== 'approved' && (
                      <Button
                        size="sm"
                        disabled={busy !== null}
                        onClick={() => update(u, { status: 'approved' }, 'Account approved')}
                      >
                        Approve
                      </Button>
                    )}
                    {u.status === 'approved' && (
                      <Button
                        size="sm"
                        variant="danger"
                        disabled={busy !== null}
                        onClick={() => update(u, { status: 'suspended' }, 'Account suspended')}
                      >
                        Suspend
                      </Button>
                    )}
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={busy !== null}
                      onClick={() =>
                        update(
                          u,
                          { role: u.role === 'admin' ? 'user' : 'admin' },
                          u.role === 'admin' ? 'Admin rights removed' : 'Promoted to admin'
                        )
                      }
                    >
                      {u.role === 'admin' ? 'Demote' : 'Make admin'}
                    </Button>
                  </div>
                </div>
              </li>
            ))}
          </ul>
        )}
      </Card>

      <p className="mt-4 text-xs text-ink-faint text-pretty">
        You cannot suspend or demote your own account — ask another administrator. Every change here is
        written to the audit log.
      </p>
    </AppShell>
  )
}

/** Falls back to initials: Google avatar URLs often 403 after the token ages. */
function Avatar({ user }: { user: AdminUser }) {
  const [failed, setFailed] = useState(false)

  if (user.avatar_url && !failed) {
    return (
      // eslint-disable-next-line @next/next/no-img-element
      <img
        src={user.avatar_url}
        alt=""
        width={36}
        height={36}
        referrerPolicy="no-referrer"
        onError={() => setFailed(true)}
        className="h-9 w-9 shrink-0 rounded-full"
      />
    )
  }

  return (
    <span
      className={cx(
        'flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-sm font-semibold',
        user.role === 'admin' ? 'bg-brand/15 text-brand' : 'bg-elevated text-ink-dim'
      )}
    >
      {(user.full_name || user.email || '?').charAt(0).toUpperCase()}
    </span>
  )
}
