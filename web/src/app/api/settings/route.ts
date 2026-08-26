/**
 * GET / PATCH /api/settings — per-user preferences and GitHub token.
 *
 * The token is never returned to the browser. GET reports only whether one is
 * stored plus a short suffix, which is enough for the UI to show connection
 * state without re-exposing the credential on every page load.
 */

import { NextResponse } from 'next/server'
import { audit, requireUser } from '@/lib/auth'

export const dynamic = 'force-dynamic'

type GhUser = { login: string; avatar_url: string }

export async function GET() {
  const auth = await requireUser({ requireApproved: false })
  if (!auth.ok) return auth.response
  const { profile } = auth

  const token = profile.github_token

  return NextResponse.json({
    profile: {
      email: profile.email,
      full_name: profile.full_name,
      avatar_url: profile.avatar_url,
      role: profile.role,
      status: profile.status,
      scan_quota_per_day: profile.scan_quota_per_day,
      scans_used_today: profile.scans_used_today,
      ai_provider: profile.ai_provider ?? 'gemini',
    },
    github: {
      connected: !!token,
      // Last four characters only — enough to identify which token is stored.
      hint: token ? `••••${token.slice(-4)}` : null,
    },
    server: {
      ai_configured: !!(process.env.GEMINI_API_KEY || process.env.GOOGLE_API_KEY || process.env.GROQ_API_KEY),
      providers: [
        process.env.GEMINI_API_KEY || process.env.GOOGLE_API_KEY ? 'gemini' : null,
        process.env.GROQ_API_KEY ? 'groq' : null,
      ].filter(Boolean),
    },
  })
}

export async function PATCH(request: Request) {
  const auth = await requireUser({ requireApproved: false })
  if (!auth.ok) return auth.response
  const { supabase, userId } = auth

  let body: Record<string, unknown>
  try {
    body = await request.json()
  } catch {
    return NextResponse.json({ error: 'Invalid request body' }, { status: 400 })
  }

  const update: Record<string, unknown> = {}

  /* ---- GitHub token ------------------------------------------------------ */
  if ('github_token' in body) {
    const raw = body.github_token
    if (raw === null || raw === '') {
      update.github_token = null
      update.github_username = null
      update.github_mcp_connected = false
    } else {
      const token = String(raw).trim()

      if (!/^(gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})$/.test(token)) {
        return NextResponse.json(
          {
            error: 'That does not look like a GitHub token',
            message:
              'Expected a token starting with ghp_, gho_, ghu_, ghs_, ghr_ or github_pat_. Create one at github.com/settings/tokens with read-only repo scope.',
          },
          { status: 400 }
        )
      }

      // Verify before storing, so a bad token fails here rather than mid-scan.
      const res = await fetch('https://api.github.com/user', {
        headers: {
          Authorization: `Bearer ${token}`,
          Accept: 'application/vnd.github+json',
          'User-Agent': 'CodeSentinel-AI',
        },
        cache: 'no-store',
      })

      if (!res.ok) {
        return NextResponse.json(
          {
            error: 'GitHub rejected that token',
            message: 'Check it has not expired and that it has at least read access to repositories.',
          },
          { status: 400 }
        )
      }

      const ghUser = (await res.json()) as GhUser

      /*
       * /user succeeds for any valid token, including a fine-grained one with no
       * permissions and no repository access granted. Storing such a token looks
       * like success and then fails confusingly later: an empty repository list,
       * and "Not permitted on this repository" when enabling automatic review.
       * So check it can actually see a repository before accepting it.
       */
      const reposRes = await fetch('https://api.github.com/user/repos?per_page=1', {
        headers: {
          Authorization: `Bearer ${token}`,
          Accept: 'application/vnd.github+json',
          'X-GitHub-Api-Version': '2022-11-28',
          'User-Agent': 'CodeSentinel-AI',
        },
        cache: 'no-store',
      })

      if (reposRes.ok) {
        const sample = (await reposRes.json()) as unknown[]
        if (Array.isArray(sample) && sample.length === 0) {
          return NextResponse.json(
            {
              error: 'That token cannot see any repositories',
              message:
                'The token is valid but has no repository access. On github.com/settings/tokens open this token, set Repository access to "All repositories" (or select the ones you want), then under Repository permissions grant Contents: Read-only, Pull requests: Read-only, Webhooks: Read and write, and Checks: Read and write.',
            },
            { status: 400 }
          )
        }
      }

      update.github_token = token
      update.github_username = ghUser.login
      update.github_mcp_connected = true
    }
  }

  /* ---- preferences ------------------------------------------------------- */
  if ('ai_provider' in body) {
    const provider = String(body.ai_provider)
    if (!['gemini', 'groq'].includes(provider)) {
      return NextResponse.json({ error: 'Unsupported AI provider' }, { status: 400 })
    }
    update.ai_provider = provider
  }

  if ('notify_on_critical' in body) {
    update.notify_on_critical = !!body.notify_on_critical
  }

  if (Object.keys(update).length === 0) {
    return NextResponse.json({ error: 'Nothing to update' }, { status: 400 })
  }

  const { error } = await supabase.from('profiles').update(update).eq('user_id', userId)

  if (error) {
    return NextResponse.json(
      {
        error: 'Could not save settings',
        message: `${error.message} — if this mentions a missing column, run supabase/migration-v2.sql.`,
      },
      { status: 500 }
    )
  }

  await audit(supabase, userId, 'settings.updated', 'profile', userId, {
    fields: Object.keys(update).filter((k) => k !== 'github_token'),
  })

  return NextResponse.json({
    ok: true,
    github_username: (update.github_username as string) ?? null,
  })
}
