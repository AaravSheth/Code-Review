/**
 * GET /api/github/prs?repo=owner/repo — open pull requests for a repository.
 *
 * Powers the Pull Requests page: pick a repo, see its open PRs, review one.
 * Uses the caller's stored token when present so private repos work.
 */

import { NextResponse } from 'next/server'
import { requireUser } from '@/lib/auth'
import { GitHubError, getRepo, listPullRequests, parseRepoUrl } from '@/lib/github'

export const dynamic = 'force-dynamic'

export async function GET(request: Request) {
  const auth = await requireUser()
  if (!auth.ok) return auth.response
  const { profile } = auth

  const repoParam = new URL(request.url).searchParams.get('repo')
  if (!repoParam) {
    return NextResponse.json(
      { error: 'Repository is required', message: 'Pass ?repo=owner/repo' },
      { status: 400 }
    )
  }

  try {
    const ref = parseRepoUrl(repoParam)
    const token = profile.github_token || process.env.GITHUB_TOKEN || null

    const [meta, prs] = await Promise.all([
      getRepo(ref, token),
      listPullRequests(ref, token, 'open'),
    ])

    return NextResponse.json({
      repo: {
        full_name: meta.full_name,
        default_branch: meta.default_branch,
        private: meta.private,
        language: meta.language,
        description: meta.description,
        stars: meta.stargazers_count,
        html_url: meta.html_url,
      },
      pull_requests: prs.map((pr) => ({
        number: pr.number,
        title: pr.title,
        draft: pr.draft,
        author: pr.user?.login ?? 'unknown',
        avatar: pr.user?.avatar_url ?? null,
        head: pr.head.ref,
        base: pr.base.ref,
        updated_at: pr.updated_at,
        html_url: pr.html_url,
      })),
    })
  } catch (err) {
    if (err instanceof GitHubError) {
      return NextResponse.json({ error: err.message, message: err.hint }, { status: err.status })
    }
    return NextResponse.json(
      { error: 'GitHub request failed', message: (err as Error).message },
      { status: 500 }
    )
  }
}
