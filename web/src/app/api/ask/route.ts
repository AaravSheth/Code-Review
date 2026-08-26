/**
 * POST /api/ask — review assistant.
 *
 * Answers questions about a specific scan ("what does this pull request
 * change?", "is the auth logic safe?"). The scan's findings are supplied as
 * context, and the changed files are re-fetched so the model reasons about real
 * code rather than the finding titles alone.
 */

import { NextResponse } from 'next/server'
import { requireUser } from '@/lib/auth'
import { askAboutCode, type ModelFile } from '@/lib/ai'
import {
  getFileContent,
  getPullRequest,
  getPullRequestFiles,
  isReviewable,
  parseRepoUrl,
  riskRank,
} from '@/lib/github'

export const maxDuration = 60
export const dynamic = 'force-dynamic'

export async function POST(request: Request) {
  const auth = await requireUser()
  if (!auth.ok) return auth.response
  const { supabase, userId, profile } = auth

  let question: string
  let scanId: string
  try {
    const body = await request.json()
    question = String(body.question ?? '').trim()
    scanId = String(body.scan_id ?? '')
  } catch {
    return NextResponse.json({ error: 'Invalid request body' }, { status: 400 })
  }

  if (!question) {
    return NextResponse.json({ error: 'Ask a question first' }, { status: 400 })
  }
  if (question.length > 500) {
    return NextResponse.json(
      { error: 'Question too long', message: 'Keep it under 500 characters.' },
      { status: 400 }
    )
  }

  const { data: scan } = await supabase
    .from('scans')
    .select('*')
    .eq('id', scanId)
    .eq('user_id', userId)
    .maybeSingle()

  if (!scan) return NextResponse.json({ error: 'Scan not found' }, { status: 404 })

  const { data: findings } = await supabase
    .from('findings')
    .select('severity, title, file_path, line_start, description')
    .eq('scan_id', scanId)
    .limit(40)

  /* ---- rebuild code context --------------------------------------------- */
  const files: ModelFile[] = []
  try {
    const ref = parseRepoUrl(scan.repository_url)
    const token = profile.github_token || process.env.GITHUB_TOKEN || null

    if (scan.pr_number) {
      const pr = await getPullRequest(ref, scan.pr_number, token)
      const changed = await getPullRequestFiles(ref, scan.pr_number, token)
      const top = changed
        .filter((f) => f.status !== 'removed' && isReviewable(f.filename))
        .sort((a, b) => riskRank(b.filename) - riskRank(a.filename))
        .slice(0, 6)

      for (const f of top) {
        const content = await getFileContent(ref, f.filename, pr.head.sha, token)
        if (content) files.push({ path: f.filename, content })
        else if (f.patch) files.push({ path: f.filename, content: f.patch })
      }
    } else {
      // Whole-repo scan: use the files findings actually point at.
      const paths = [...new Set((findings ?? []).map((f) => f.file_path))].slice(0, 6)
      for (const path of paths) {
        const content = await getFileContent(ref, path, scan.head_sha || 'HEAD', token)
        if (content) files.push({ path, content })
      }
    }
  } catch {
    // Context is a bonus; the findings summary alone still yields a useful answer.
  }

  const context = [
    `Repository: ${scan.repository_url}`,
    scan.pr_number ? `Pull request #${scan.pr_number}: ${scan.pr_title ?? ''}` : 'Whole-repository scan',
    `Scan verdict: grade ${scan.grade ?? 'n/a'}, risk score ${scan.risk_score ?? 0}/100, ${scan.findings_count ?? 0} findings.`,
    scan.ai_summary ? `Earlier summary: ${scan.ai_summary}` : '',
    (findings ?? []).length
      ? `Findings already recorded:\n${(findings ?? [])
          .map((f) => `- [${f.severity}] ${f.title} (${f.file_path}:${f.line_start ?? '?'})`)
          .join('\n')}`
      : 'No findings were recorded for this scan.',
  ]
    .filter(Boolean)
    .join('\n')

  try {
    const { answer, provider, refused } = await askAboutCode(question, context, files)
    return NextResponse.json({
      answer,
      provider,
      refused: refused === true,
      files_used: files.length,
    })
  } catch (err) {
    return NextResponse.json(
      { error: 'Assistant unavailable', message: (err as Error).message },
      { status: 502 }
    )
  }
}
