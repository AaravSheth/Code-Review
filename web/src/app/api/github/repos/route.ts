/**
 * GET /api/github/repos — repositories the connected token can reach.
 *
 * Uses the caller's stored personal access token. A fine-grained PAT only
 * returns the repositories it was explicitly granted, which is why a user who
 * selected "only select repositories" sees a short list — that is the token's
 * scope, not a bug here. The response says which, so the UI can explain it.
 */

import { NextResponse } from 'next/server'
import { requireUser } from '@/lib/auth'

export const dynamic = 'force-dynamic'

type GhRepo = {
  full_name: string
  name: string
  private: boolean
  fork: boolean
  archived: boolean
  language: string | null
  description: string | null
  default_branch: string
  pushed_at: string
  stargazers_count: number
  open_issues_count: number
  html_url: string
  permissions?: { push?: boolean; admin?: boolean }
}

export async function GET(request: Request) {
  const auth = await requireUser()
  if (!auth.ok) return auth.response
  const { profile } = auth

  const token = profile.github_token || process.env.GITHUB_TOKEN || null

  if (!token) {
    return NextResponse.json(
      {
        error: 'GitHub not connected',
        message: 'Add a personal access token in Settings to list your repositories.',
        repos: [],
      },
      { status: 400 }
    )
  }

  const url = new URL(request.url)
  const includeForks = url.searchParams.get('forks') === '1'

  const headers = {
    Authorization: `Bearer ${token}`,
    Accept: 'application/vnd.github+json',
    'X-GitHub-Api-Version': '2022-11-28',
    'User-Agent': 'CodeSentinel-AI',
  }

  try {
    // Two pages is 200 repositories — enough in practice, and bounded so a user
    // with a huge account cannot stall the request.
    const pages = await Promise.all(
      [1, 2].map((page) =>
        fetch(
          `https://api.github.com/user/repos?per_page=100&page=${page}&sort=pushed&affiliation=owner,collaborator,organization_member`,
          { headers, cache: 'no-store' }
        )
      )
    )

    const first = pages[0]
    if (!first || !first.ok) {
      const status = first?.status ?? 500
      if (status === 401) {
        return NextResponse.json(
          {
            error: 'GitHub rejected the token',
            message: 'It may have expired. Reconnect it in Settings.',
            repos: [],
          },
          { status: 400 }
        )
      }
      return NextResponse.json(
        { error: `GitHub request failed (${status})`, repos: [] },
        { status: 502 }
      )
    }

    const all: GhRepo[] = []
    for (const res of pages) {
      if (!res.ok) continue
      const chunk = (await res.json()) as GhRepo[]
      if (Array.isArray(chunk)) all.push(...chunk)
    }

    // Identify the token type so the UI can explain a short list.
    const scopeHeader = first.headers.get('x-oauth-scopes')
    const tokenKind = profile.github_token?.startsWith('github_pat_')
      ? 'fine-grained'
      : scopeHeader !== null
        ? 'classic'
        : 'unknown'

    const repos = all
      .filter((r) => !r.archived)
      .filter((r) => includeForks || !r.fork)
      .map((r) => ({
        full_name: r.full_name,
        name: r.name,
        private: r.private,
        fork: r.fork,
        language: r.language,
        description: r.description,
        default_branch: r.default_branch,
        pushed_at: r.pushed_at,
        stars: r.stargazers_count,
        html_url: r.html_url,
        can_admin: r.permissions?.admin === true,
      }))
      .sort((a, b) => new Date(b.pushed_at).getTime() - new Date(a.pushed_at).getTime())

    return NextResponse.json({
      repos,
      total: repos.length,
      token_kind: tokenKind,
      // Fine-grained tokens are scoped to selected repos; say so explicitly
      // rather than letting the user assume repositories are missing.
      note:
        tokenKind === 'fine-grained'
          ? 'Fine-grained tokens only expose the repositories you selected when creating them. To see more, edit the token on GitHub and grant access to additional repositories (or choose "All repositories").'
          : null,
    })
  } catch (err) {
    return NextResponse.json(
      { error: 'Could not reach GitHub', message: (err as Error).message, repos: [] },
      { status: 502 }
    )
  }
}
