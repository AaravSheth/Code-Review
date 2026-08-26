/**
 * Review orchestrator.
 *
 * Pipeline: resolve target → collect files → deterministic analysers → AI pass
 * → merge + dedupe → score. The AI pass is best-effort: if it fails the scan
 * still completes with pattern findings and records why the AI step was
 * skipped, rather than failing the whole run.
 *
 * Budgets are deliberately tight because this runs inside a serverless request.
 */

import {
  getFileContent,
  getPullRequest,
  getPullRequestFiles,
  getRepo,
  listRepoFiles,
  parsePatchAddedLines,
  parseRepoUrl,
  riskRank,
  isReviewable,
  GitHubError,
} from './github'
import {
  analyseFile,
  fingerprint,
  gradeFor,
  scoreRisk,
  zeroCounts,
  SEVERITY_RANK,
  type RawFinding,
  type SeverityCounts,
} from './analyzers'
import { aiConfigured, reviewWithAi, type ModelFile } from './ai'

export { GitHubError }

/**
 * Budgets.
 *
 * Deterministic analysis is cheap (regex over already-fetched text), so the file
 * ceiling is set by GitHub fetch latency rather than CPU. The AI pass is the
 * expensive part, so it runs on the highest-risk subset, split into batches that
 * are issued concurrently to keep the whole request inside the serverless limit.
 */
const MAX_FILES = 80
/** Files forwarded to the model in total. */
const MAX_AI_FILES = 18
/** Files per model request. Smaller batches reduce truncation risk. */
const AI_BATCH_SIZE = 6
/** Parallel GitHub requests. Above ~8 secondary rate limits start to bite. */
const CONCURRENCY = 8

export type ReviewOutcome = {
  repo_full_name: string
  pr_title: string | null
  head_sha: string | null
  files_analysed: number
  findings: Array<RawFinding & { fingerprint: string }>
  counts: SeverityCounts
  risk_score: number
  grade: string
  ai_summary: string
  ai_provider: string | null
  notes: string[]
  duration_ms: number
}

/** Bounded-concurrency map; preserves input order in the result. */
async function pool<T, R>(items: T[], limit: number, fn: (item: T) => Promise<R>): Promise<R[]> {
  const out: R[] = new Array(items.length)
  let cursor = 0
  const workers = Array.from({ length: Math.min(limit, items.length) }, async () => {
    while (cursor < items.length) {
      const i = cursor++
      const item = items[i]
      // `i < items.length` guarantees presence; the guard just satisfies the
      // compiler under noUncheckedIndexedAccess.
      if (item === undefined) continue
      out[i] = await fn(item)
    }
  })
  await Promise.all(workers)
  return out
}

type Collected = {
  path: string
  content: string
  /** Present for PR reviews: only these lines are in the diff. */
  onlyLines?: Set<number>
}

export async function runReview(opts: {
  repositoryUrl: string
  prNumber?: number | null
  githubToken?: string | null
  /**
   * Branch or commit to review, for a whole-repository scan. Defaults to the
   * repository's default branch.
   *
   * The webhook must pass this: a push to a feature branch would otherwise be
   * reported against the default branch, so the pushed code was never actually
   * reviewed and the scan came back misleadingly clean.
   */
  ref?: string | null
}): Promise<ReviewOutcome> {
  const started = Date.now()
  const notes: string[] = []
  const ref = parseRepoUrl(opts.repositoryUrl)
  const token = opts.githubToken || process.env.GITHUB_TOKEN || null

  const meta = await getRepo(ref, token)

  let collected: Collected[] = []
  let prTitle: string | null = null
  let headSha: string | null = meta.default_branch

  /* ---------------------------------------------------------------------- */
  /* Pull request review: analyse only what changed                         */
  /* ---------------------------------------------------------------------- */
  if (opts.prNumber) {
    const pr = await getPullRequest(ref, opts.prNumber, token)
    prTitle = pr.title
    headSha = pr.head.sha

    const files = await getPullRequestFiles(ref, opts.prNumber, token)
    const candidates = files
      .filter((f) => f.status !== 'removed' && isReviewable(f.filename))
      .sort((a, b) => riskRank(b.filename) - riskRank(a.filename))
      .slice(0, MAX_FILES)

    if (files.length === 0) {
      notes.push('This pull request contains no file changes.')
    } else if (candidates.length === 0) {
      notes.push(
        `${files.length} file(s) changed but none are reviewable source files (lockfiles, binaries and vendored code are skipped).`
      )
    }

    collected = await pool(candidates, CONCURRENCY, async (f) => {
      const added = f.patch ? parsePatchAddedLines(f.patch) : new Map<number, string>()
      // Prefer the full file at the PR head so the model sees real context;
      // fall back to reconstructing just the added lines from the patch.
      const full = await getFileContent(ref, f.filename, pr.head.sha, token)
      if (full) {
        return { path: f.filename, content: full, onlyLines: new Set(added.keys()) }
      }
      const synthetic = Array.from(added.entries())
        .sort((a, b) => a[0] - b[0])
        .map(([, text]) => text)
        .join('\n')
      return { path: f.filename, content: synthetic }
    })
  } else {
    /* -------------------------------------------------------------------- */
    /* Whole-repository review: highest-risk files first                     */
    /* -------------------------------------------------------------------- */
    const branch = opts.ref || meta.default_branch
    headSha = branch

    const all = await listRepoFiles(ref, branch, token)
    if (all.length === 0) {
      notes.push(`No reviewable source files were found on ${branch}.`)
    }
    const candidates = all
      .sort((a, b) => riskRank(b.path) - riskRank(a.path))
      .slice(0, MAX_FILES)

    if (all.length > MAX_FILES) {
      notes.push(
        `Repository has ${all.length} reviewable files; analysed the ${MAX_FILES} highest-risk ones. Scan a specific pull request for full coverage of a change.`
      )
    }

    const fetched = await pool(candidates, CONCURRENCY, async (f) => {
      const content = await getFileContent(ref, f.path, branch, token)
      return content ? { path: f.path, content } : null
    })
    collected = fetched.filter((x): x is Collected => x !== null)
  }

  /* ---------------------------------------------------------------------- */
  /* Deterministic analysers                                               */
  /* ---------------------------------------------------------------------- */
  const findings: RawFinding[] = []
  for (const file of collected) {
    findings.push(...analyseFile(file.path, file.content, file.onlyLines))
  }

  /* ---------------------------------------------------------------------- */
  /* AI pass (best effort)                                                 */
  /* ---------------------------------------------------------------------- */
  let aiSummary = ''
  let aiProvider: string | null = null

  if (!aiConfigured()) {
    notes.push('AI review skipped: no GEMINI_API_KEY or GROQ_API_KEY is configured.')
  } else if (collected.length === 0) {
    notes.push('AI review skipped: no file contents were available to analyse.')
  } else {
    const aiFiles: ModelFile[] = collected
      .slice()
      .sort((a, b) => riskRank(b.path) - riskRank(a.path))
      .slice(0, MAX_AI_FILES)
      .map((f) => ({ path: f.path, content: f.content }))

    const context = opts.prNumber
      ? `Repository: ${meta.full_name}\nPull request #${opts.prNumber}: ${prTitle ?? ''}\nPrimary language: ${meta.language ?? 'unknown'}\nOnly comment on code visible below.`
      : `Repository: ${meta.full_name}\nDefault branch: ${meta.default_branch}\nPrimary language: ${meta.language ?? 'unknown'}`

    // Split into batches so more files get real attention than one huge prompt
    // would allow, and issue them together to stay inside the time budget.
    const batches: ModelFile[][] = []
    for (let i = 0; i < aiFiles.length; i += AI_BATCH_SIZE) {
      batches.push(aiFiles.slice(i, i + AI_BATCH_SIZE))
    }

    const results = await Promise.allSettled(
      batches.map((batch, i) =>
        reviewWithAi(
          batch,
          `${context}\n(Batch ${i + 1} of ${batches.length}.)`
        )
      )
    )

    const summaries: string[] = []
    const failures: string[] = []

    for (const outcome of results) {
      if (outcome.status === 'rejected') {
        failures.push((outcome.reason as Error)?.message ?? 'unknown error')
        continue
      }
      const review = outcome.value
      aiProvider = review.provider
      if (review.summary) summaries.push(review.summary)

      for (const f of review.findings) {
        findings.push({
          rule_id: `ai.${f.category}`,
          title: f.title,
          description: f.description,
          recommendation: f.recommendation,
          severity: f.severity,
          category: f.category,
          file_path: f.file_path,
          line_start: f.line_start,
          line_end: f.line_start,
          evidence: null,
          confidence: f.confidence,
          cwe: null,
          source: 'llm',
        })
      }
    }

    aiSummary = summaries.join(' ').slice(0, 2000)

    // Partial failure is worth reporting: the review is thinner than it looks.
    if (failures.length === batches.length) {
      notes.push(`AI review unavailable: ${failures[0]}`)
    } else if (failures.length > 0) {
      notes.push(
        `${failures.length} of ${batches.length} AI batches failed (${failures[0]}); findings from the rest are included.`
      )
    }
  }

  /* ---------------------------------------------------------------------- */
  /* Dedupe + score                                                        */
  /* ---------------------------------------------------------------------- */
  const seen = new Set<string>()
  const deduped: Array<RawFinding & { fingerprint: string }> = []

  for (const f of findings) {
    // Same rule on the same line is the same issue regardless of source.
    const fp = await fingerprint(f.rule_id, f.file_path, f.line_start, f.title)
    if (seen.has(fp)) continue
    seen.add(fp)
    deduped.push({ ...f, fingerprint: fp })
  }

  deduped.sort(
    (a, b) =>
      SEVERITY_RANK[b.severity] - SEVERITY_RANK[a.severity] ||
      b.confidence - a.confidence ||
      a.file_path.localeCompare(b.file_path) ||
      (a.line_start ?? 0) - (b.line_start ?? 0)
  )

  const counts = zeroCounts()
  for (const f of deduped) counts[f.severity]++

  const risk = scoreRisk(counts)

  return {
    repo_full_name: meta.full_name,
    pr_title: prTitle,
    head_sha: headSha,
    files_analysed: collected.length,
    findings: deduped,
    counts,
    risk_score: risk,
    grade: gradeFor(risk),
    ai_summary: aiSummary,
    ai_provider: aiProvider,
    notes,
    duration_ms: Date.now() - started,
  }
}
