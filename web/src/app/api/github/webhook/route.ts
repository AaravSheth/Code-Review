/**
 * POST / DELETE / GET /api/github/webhook — manage the per-repository hook.
 *
 * Lets a user enable automatic review on a repository from the dashboard
 * instead of configuring GitHub by hand. Requires admin permission on the
 * repository, which GitHub enforces on the hooks API.
 */

import { NextResponse } from 'next/server'
import { audit, requireUser } from '@/lib/auth'
import { GitHubError, parseRepoUrl } from '@/lib/github'
import {
  deriveWebhookSecret,
  resolveSiteUrl,
  webhookEndpoint,
  webhooksAvailable,
} from '@/lib/webhook'

export const dynamic = 'force-dynamic'

type Hook = { id: number; config?: { url?: string }; active?: boolean; events?: string[] }

function ghHeaders(token: string) {
  return {
    Authorization: `Bearer ${token}`,
    Accept: 'application/vnd.github+json',
    'X-GitHub-Api-Version': '2022-11-28',
    'Content-Type': 'application/json',
    'User-Agent': 'CodeSentinel-AI',
  }
}

async function resolve(request: Request) {
  const auth = await requireUser()
  if (!auth.ok) return { error: auth.response as NextResponse }

  const token = auth.profile.github_token
  if (!token) {
    return {
      error: NextResponse.json(
        {
          error: 'GitHub not connected',
          message: 'Add a personal access token in Settings first.',
        },
        { status: 400 }
      ),
    }
  }

  const url = new URL(request.url)
  let repoParam = url.searchParams.get('repo')

  if (!repoParam && request.method !== 'GET') {
    const body = await request.clone().json().catch(() => ({}))
    repoParam = (body as { repo?: string }).repo ?? null
  }

  if (!repoParam) {
    return { error: NextResponse.json({ error: 'repo is required' }, { status: 400 }) }
  }

  try {
    const ref = parseRepoUrl(repoParam)
    return { auth, token, slug: `${ref.owner}/${ref.repo}` }
  } catch (err) {
    const e = err as GitHubError
    return { error: NextResponse.json({ error: e.message, message: e.hint }, { status: 400 }) }
  }
}

/** GET — is automatic review enabled for this repository? */
export async function GET(request: Request) {
  const r = await resolve(request)
  if ('error' in r) return r.error
  const { auth, token, slug } = r

  const site = resolveSiteUrl(request)
  if (!site) {
    return NextResponse.json({
      enabled: false,
      configurable: false,
      message: 'Could not determine this deployment’s public URL.',
    })
  }

  const target = webhookEndpoint(site, auth.userId)

  const res = await fetch(`https://api.github.com/repos/${slug}/hooks`, {
    headers: ghHeaders(token),
    cache: 'no-store',
  })

  if (res.status === 404 || res.status === 403) {
    return NextResponse.json({
      enabled: false,
      configurable: false,
      message:
        'Your token cannot manage webhooks on this repository. A fine-grained token needs Webhooks: Read and write, and you must have admin access.',
    })
  }
  if (!res.ok) {
    return NextResponse.json({ enabled: false, configurable: false }, { status: 502 })
  }

  const hooks = (await res.json()) as Hook[]
  // Match on the path, so a hook created before the account discriminator was
  // added to the query string is still recognised as ours.
  const mine = hooks.find((h) => (h.config?.url ?? '').startsWith(`${site}/api/webhooks/github`))

  return NextResponse.json({
    enabled: !!mine,
    configurable: webhooksAvailable(),
    hook_id: mine?.id ?? null,
    events: mine?.events ?? null,
    webhook_url: target,
  })
}

/** POST — enable automatic review. */
export async function POST(request: Request) {
  const r = await resolve(request)
  if ('error' in r) return r.error
  const { auth, token, slug } = r

  // Derived per user from a server-side key that always exists — no manual
  // GITHUB_WEBHOOK_SECRET needed, and no shared global secret.
  const secret = await deriveWebhookSecret(auth.userId)
  const site = resolveSiteUrl(request)

  if (!secret || !site) {
    return NextResponse.json(
      {
        error: 'Automatic review is unavailable on this deployment',
        message: !secret
          ? 'The server has no SUPABASE_SERVICE_ROLE_KEY, which is required to sign webhook deliveries.'
          : 'Could not determine this deployment’s public URL. Set NEXT_PUBLIC_SITE_URL.',
      },
      { status: 503 }
    )
  }

  const target = webhookEndpoint(site, auth.userId)

  // Idempotent: re-enabling should not create duplicate hooks.
  const existing = await fetch(`https://api.github.com/repos/${slug}/hooks`, {
    headers: ghHeaders(token),
    cache: 'no-store',
  })
  if (existing.ok) {
    const hooks = (await existing.json()) as Hook[]
    const mine = hooks.find((h) =>
      (h.config?.url ?? '').startsWith(`${site}/api/webhooks/github`)
    )
    if (mine) {
      return NextResponse.json({ enabled: true, hook_id: mine.id, already: true })
    }
  }

  const res = await fetch(`https://api.github.com/repos/${slug}/hooks`, {
    method: 'POST',
    headers: ghHeaders(token),
    body: JSON.stringify({
      name: 'web',
      active: true,
      events: ['push', 'pull_request'],
      config: {
        url: target,
        content_type: 'json',
        secret,
        insecure_ssl: '0',
      },
    }),
  })

  if (!res.ok) {
    const detail = await res.text().catch(() => '')
    const forbidden = res.status === 403 || res.status === 404
    return NextResponse.json(
      {
        error: forbidden ? 'Not permitted on this repository' : `GitHub returned ${res.status}`,
        message: forbidden
          ? 'You need admin access, and the token needs Webhooks: Read and write for this repository.'
          : detail.slice(0, 300),
      },
      { status: forbidden ? 403 : 502 }
    )
  }

  const hook = (await res.json()) as Hook
  await audit(auth.supabase, auth.userId, 'webhook.enabled', 'repository', null, { repo: slug })

  return NextResponse.json({ enabled: true, hook_id: hook.id })
}

/** DELETE — disable automatic review. */
export async function DELETE(request: Request) {
  const r = await resolve(request)
  if ('error' in r) return r.error
  const { auth, token, slug } = r

  const site = resolveSiteUrl(request)
  if (!site) return NextResponse.json({ enabled: false })

  const listed = await fetch(`https://api.github.com/repos/${slug}/hooks`, {
    headers: ghHeaders(token),
    cache: 'no-store',
  })
  if (!listed.ok) return NextResponse.json({ error: 'Could not list hooks' }, { status: 502 })

  const hooks = (await listed.json()) as Hook[]
  const mine = hooks.find((h) =>
    (h.config?.url ?? '').startsWith(`${site}/api/webhooks/github`)
  )
  if (!mine) return NextResponse.json({ enabled: false })

  const del = await fetch(`https://api.github.com/repos/${slug}/hooks/${mine.id}`, {
    method: 'DELETE',
    headers: ghHeaders(token),
  })

  if (!del.ok && del.status !== 404) {
    return NextResponse.json({ error: `GitHub returned ${del.status}` }, { status: 502 })
  }

  await audit(auth.supabase, auth.userId, 'webhook.disabled', 'repository', null, { repo: slug })
  return NextResponse.json({ enabled: false })
}
