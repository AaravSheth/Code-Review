/**
 * Minimal GitHub REST client for the review pipeline.
 *
 * Works unauthenticated for public repositories (60 requests/hour), and uses a
 * user-supplied personal access token when present to lift that to 5,000/hour
 * and unlock private repositories.
 */

const API = 'https://api.github.com'

export type RepoRef = { owner: string; repo: string }

export class GitHubError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly hint?: string
  ) {
    super(message)
    this.name = 'GitHubError'
  }
}

/** Accepts full URLs, `owner/repo`, and `git@` remotes. */
export function parseRepoUrl(input: string): RepoRef {
  const raw = input.trim().replace(/\.git$/, '').replace(/\/+$/, '')

  const patterns = [
    /^https?:\/\/(?:www\.)?github\.com\/([^/]+)\/([^/]+)/i,
    /^git@github\.com:([^/]+)\/([^/]+)$/i,
    /^([\w.-]+)\/([\w.-]+)$/,
  ]

  for (const re of patterns) {
    const m = raw.match(re)
    const owner = m?.[1]
    const repo = m?.[2]
    if (owner && repo) return { owner, repo }
  }

  throw new GitHubError(
    `"${input}" is not a GitHub repository`,
    400,
    'Use a URL like https://github.com/owner/repo or the short form owner/repo.'
  )
}

async function ghFetch<T>(path: string, token?: string | null): Promise<T> {
  const headers: Record<string, string> = {
    Accept: 'application/vnd.github+json',
    'X-GitHub-Api-Version': '2022-11-28',
    'User-Agent': 'CodeSentinel-AI',
  }
  if (token) headers.Authorization = `Bearer ${token}`

  const res = await fetch(`${API}${path}`, { headers, cache: 'no-store' })

  if (res.ok) return res.json() as Promise<T>

  // Translate GitHub's status codes into messages a user can act on.
  const remaining = res.headers.get('x-ratelimit-remaining')
  if (res.status === 403 && remaining === '0') {
    throw new GitHubError(
      'GitHub API rate limit reached',
      429,
      token
        ? 'Your token has hit its hourly limit. Try again shortly.'
        : 'Add a GitHub personal access token in Settings to raise the limit from 60 to 5,000 requests per hour.'
    )
  }
  if (res.status === 404) {
    throw new GitHubError(
      'Repository not found',
      404,
      token
        ? 'Check the name, and that your token has access to this repository.'
        : 'If this repository is private, add a GitHub token in Settings.'
    )
  }
  if (res.status === 401) {
    throw new GitHubError('GitHub rejected the token', 401, 'Re-add your token in Settings.')
  }

  throw new GitHubError(`GitHub request failed (${res.status})`, res.status)
}

/* -------------------------------------------------------------------------- */
/* Which files are worth reviewing                                            */
/* -------------------------------------------------------------------------- */

const REVIEWABLE = new Set([
  // JS/TS ecosystem
  'ts', 'tsx', 'js', 'jsx', 'mjs', 'cjs', 'mts', 'cts',
  'vue', 'svelte', 'astro',
  // other languages
  'py', 'rb', 'go', 'rs', 'java', 'kt', 'kts', 'swift', 'dart',
  'php', 'cs', 'c', 'h', 'cpp', 'hpp', 'cc', 'hh', 'm', 'mm',
  'scala', 'groovy', 'gradle', 'lua', 'pl', 'pm', 'r', 'jl',
  'ex', 'exs', 'erl', 'clj', 'cljs', 'hs', 'zig', 'nim', 'sol',
  // shell and infra
  'sh', 'bash', 'zsh', 'fish', 'ps1', 'psm1', 'bat', 'cmd',
  'tf', 'tfvars', 'hcl', 'dockerfile',
  // data, config and schema — where credentials usually hide
  'sql', 'prisma', 'graphql', 'gql', 'proto',
  'yml', 'yaml', 'json', 'json5', 'toml', 'ini', 'conf', 'cfg',
  'properties', 'env', 'plist', 'xml',
  // templates that can carry injection
  'html', 'htm', 'ejs', 'hbs', 'pug', 'erb', 'jinja', 'j2', 'twig',
])

/** Extensionless files that still matter for security review. */
const REVIEWABLE_NAMES = new Set([
  'dockerfile',
  'makefile',
  'jenkinsfile',
  'procfile',
  'gemfile',
  'rakefile',
  'brewfile',
  'vagrantfile',
])

const SKIP_DIR =
  /(^|\/)(node_modules|dist|build|out|vendor|\.next|\.venv|venv|__pycache__|target|coverage|\.git|third_party|fixtures|migrations)(\/|$)/i

const SKIP_FILE =
  /(package-lock\.json|yarn\.lock|pnpm-lock\.yaml|poetry\.lock|Cargo\.lock|go\.sum|composer\.lock|\.min\.(js|css)$|\.map$|\.snap$)/i

export function isReviewable(path: string): boolean {
  if (SKIP_DIR.test(path) || SKIP_FILE.test(path)) return false

  const base = (path.split('/').pop() ?? '').toLowerCase()

  // Dotfiles that commonly hold credentials or CI configuration.
  if (base.startsWith('.env')) return true
  if (base.startsWith('.npmrc') || base.startsWith('.netrc') || base.startsWith('.pypirc')) {
    return true
  }

  if (REVIEWABLE_NAMES.has(base)) return true
  // Dockerfile.backend, Dockerfile.worker, etc.
  if (base.startsWith('dockerfile')) return true

  const ext = base.includes('.') ? (base.split('.').pop() ?? '') : ''
  return REVIEWABLE.has(ext)
}

/**
 * Files that most often carry real risk, ranked highest. Used to decide which
 * files get the (rate-limited, token-costly) AI pass when a repo is large.
 */
export function riskRank(path: string): number {
  const p = path.toLowerCase()
  let score = 0
  if (/\.env|secret|credential|token|key|password/.test(p)) score += 100
  if (/auth|login|session|jwt|oauth|permission|acl|crypto|hash/.test(p)) score += 60
  if (/api|route|handler|controller|endpoint|middleware|graphql/.test(p)) score += 40
  if (/sql|query|db|database|model|repository|migration/.test(p)) score += 30
  if (/upload|file|exec|command|shell|proc|eval|serial/.test(p)) score += 30
  if (/config|setting|deploy|docker|terraform|\.tf$/.test(p)) score += 20
  if (/util|helper|lib/.test(p)) score += 5
  if (/test|spec|mock|example|doc/.test(p)) score -= 40
  return score
}

/* -------------------------------------------------------------------------- */
/* API surface                                                                */
/* -------------------------------------------------------------------------- */

export type RepoMeta = {
  full_name: string
  default_branch: string
  private: boolean
  stargazers_count: number
  language: string | null
  description: string | null
  html_url: string
  pushed_at: string
}

export function getRepo(ref: RepoRef, token?: string | null) {
  return ghFetch<RepoMeta>(`/repos/${ref.owner}/${ref.repo}`, token)
}

export type PullRequest = {
  number: number
  title: string
  state: string
  draft: boolean
  user: { login: string; avatar_url: string } | null
  head: { sha: string; ref: string }
  base: { ref: string }
  additions?: number
  deletions?: number
  changed_files?: number
  created_at: string
  updated_at: string
  html_url: string
  body: string | null
}

export function listPullRequests(
  ref: RepoRef,
  token?: string | null,
  state: 'open' | 'closed' | 'all' = 'open'
) {
  return ghFetch<PullRequest[]>(
    `/repos/${ref.owner}/${ref.repo}/pulls?state=${state}&per_page=30&sort=updated&direction=desc`,
    token
  )
}

export function getPullRequest(ref: RepoRef, number: number, token?: string | null) {
  return ghFetch<PullRequest>(`/repos/${ref.owner}/${ref.repo}/pulls/${number}`, token)
}

export type PrFile = {
  filename: string
  status: string
  additions: number
  deletions: number
  patch?: string
}

export function getPullRequestFiles(ref: RepoRef, number: number, token?: string | null) {
  return ghFetch<PrFile[]>(
    `/repos/${ref.owner}/${ref.repo}/pulls/${number}/files?per_page=100`,
    token
  )
}

type TreeResponse = {
  tree: Array<{ path: string; type: string; size?: number; sha: string }>
  truncated: boolean
}

/** Reviewable blobs on a branch, smallest-risk-first ordering left to caller. */
export async function listRepoFiles(
  ref: RepoRef,
  branch: string,
  token?: string | null
): Promise<Array<{ path: string; size: number }>> {
  const tree = await ghFetch<TreeResponse>(
    `/repos/${ref.owner}/${ref.repo}/git/trees/${encodeURIComponent(branch)}?recursive=1`,
    token
  )
  return tree.tree
    .filter((n) => n.type === 'blob' && isReviewable(n.path) && (n.size ?? 0) < 120_000)
    .map((n) => ({ path: n.path, size: n.size ?? 0 }))
}

/** Raw file contents. Uses the raw host to avoid base64 + JSON overhead. */
export async function getFileContent(
  ref: RepoRef,
  path: string,
  branch: string,
  token?: string | null
): Promise<string | null> {
  const headers: Record<string, string> = {
    Accept: 'application/vnd.github.raw',
    'X-GitHub-Api-Version': '2022-11-28',
    'User-Agent': 'CodeSentinel-AI',
  }
  if (token) headers.Authorization = `Bearer ${token}`

  const res = await fetch(
    `${API}/repos/${ref.owner}/${ref.repo}/contents/${path
      .split('/')
      .map(encodeURIComponent)
      .join('/')}?ref=${encodeURIComponent(branch)}`,
    { headers, cache: 'no-store' }
  )
  if (!res.ok) return null

  const text = await res.text()
  // Skip anything that looks binary.
  if (text.includes('\u0000')) return null
  return text
}

/** Added lines only, keyed by new-file line number, parsed from a unified diff. */
export function parsePatchAddedLines(patch: string): Map<number, string> {
  const added = new Map<number, string>()
  let line = 0
  for (const row of patch.split('\n')) {
    const hunk = row.match(/^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@/)
    if (hunk?.[1]) {
      line = parseInt(hunk[1], 10)
      continue
    }
    if (row.startsWith('+') && !row.startsWith('+++')) {
      added.set(line, row.slice(1))
      line++
    } else if (!row.startsWith('-') && !row.startsWith('---')) {
      line++
    }
  }
  return added
}
