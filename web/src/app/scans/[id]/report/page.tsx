'use client'

import { useEffect, useState } from 'react'
import { useParams, useSearchParams } from 'next/navigation'
import { Suspense } from 'react'

/**
 * Print-optimised report, used to produce the PDF.
 *
 * Rendered as a standalone light-theme document rather than inside the app
 * shell, and printed through the browser engine. That avoids shipping a PDF
 * library (which would add hundreds of kilobytes and reflow the layout badly),
 * gives selectable text and working links, and matches whatever paper size the
 * user actually chooses.
 */

type Scan = {
  id: string
  repository_url: string
  pr_number: number | null
  pr_title: string | null
  status: string
  findings_count: number
  critical_count: number
  high_count: number
  medium_count: number
  low_count: number
  info_count: number
  grade: string | null
  risk_score: number | null
  duration_ms: number | null
  files_analysed: number | null
  ai_summary: string | null
  ai_provider: string | null
  head_sha: string | null
  created_at: string
}

type Finding = {
  id: string
  severity: 'critical' | 'high' | 'medium' | 'low' | 'info'
  category: string
  rule_id: string
  file_path: string
  line_start: number | null
  title: string
  description: string | null
  recommendation: string | null
  confidence: number | null
  evidence: string | null
  cwe: string | null
  source: string | null
  status: string
}

const SEV_COLOR: Record<string, string> = {
  critical: '#b91c1c',
  high: '#c2410c',
  medium: '#a16207',
  low: '#1d4ed8',
  info: '#475569',
}

const ORDER = ['critical', 'high', 'medium', 'low', 'info'] as const

function repoName(url: string) {
  if (!url) return '(unnamed)'
  if (url.startsWith('http://') || url.startsWith('https://')) {
    return url.replace(/^https?:\/\/(www\.)?github\.com\//, '').replace(/\.git$/, '')
  }
  return url
}

function ReportBody() {
  const { id } = useParams<{ id: string }>()
  const params = useSearchParams()
  const [scan, setScan] = useState<Scan | null>(null)
  const [findings, setFindings] = useState<Finding[]>([])
  const [ready, setReady] = useState(false)

  useEffect(() => {
    fetch(`/api/scans/${id}`)
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (d) {
          setScan(d.scan)
          setFindings(d.findings ?? [])
        }
        setReady(true)
      })
      .catch(() => setReady(true))
  }, [id])

  // Auto-open the print dialog once content has painted, when asked to.
  useEffect(() => {
    if (!ready || !scan) return
    if (params?.get('print') !== '1') return
    const timer = setTimeout(() => window.print(), 600)
    return () => clearTimeout(timer)
  }, [ready, scan, params])

  if (!ready) return <p style={{ padding: 40, fontFamily: 'system-ui' }}>Preparing report…</p>
  if (!scan) return <p style={{ padding: 40, fontFamily: 'system-ui' }}>Report not found.</p>

  const open = findings.filter((f) => f.status === 'open')
  const triaged = findings.filter((f) => f.status !== 'open')

  // Fully-keyed record so indexing by the severity union stays defined under
  // noUncheckedIndexedAccess.
  const counts: Record<(typeof ORDER)[number], number> = {
    critical: scan.critical_count,
    high: scan.high_count,
    medium: scan.medium_count,
    low: scan.low_count,
    info: scan.info_count,
  }

  const gradeColour =
    scan.grade === 'A' || scan.grade === 'B'
      ? '#15803d'
      : scan.grade === 'C'
        ? '#a16207'
        : scan.grade === 'D'
          ? '#c2410c'
          : '#b91c1c'

  return (
    <div className="doc">
      <style>{`
        /* Light, print-first document. Independent of the app's dark theme. */
        :root { color-scheme: light; }
        html, body { background: #fff !important; margin: 0; }
        .doc {
          font-family: ui-sans-serif, -apple-system, "Segoe UI", Roboto, sans-serif;
          color: #0f172a;
          background: #fff;
          max-width: 800px;
          margin: 0 auto;
          padding: 40px 32px 64px;
          font-size: 13px;
          line-height: 1.55;
        }
        .doc h1 { font-size: 22px; margin: 0 0 4px; letter-spacing: -0.01em; }
        .doc h2 { font-size: 15px; margin: 32px 0 10px; padding-bottom: 6px; border-bottom: 1px solid #e2e8f0; }
        .doc h3 { font-size: 13.5px; margin: 0 0 6px; }
        .muted { color: #64748b; }
        .mono { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }

        .brand { display: flex; align-items: center; gap: 8px; margin-bottom: 20px; }
        .brand-mark {
          width: 22px; height: 22px; border-radius: 6px;
          background: #0d9488; color: #fff; font-weight: 700; font-size: 12px;
          display: flex; align-items: center; justify-content: center;
        }

        .verdict {
          display: flex; align-items: center; gap: 20px;
          border: 1px solid #e2e8f0; border-radius: 10px;
          padding: 16px 18px; margin: 18px 0 8px;
          background: #f8fafc;
        }
        .grade {
          width: 54px; height: 54px; flex: 0 0 auto;
          border: 2px solid ${gradeColour}; color: ${gradeColour};
          border-radius: 12px; font-size: 26px; font-weight: 700;
          display: flex; align-items: center; justify-content: center;
        }
        .kv { display: grid; grid-template-columns: repeat(4, auto); gap: 4px 26px; }
        .kv dt { font-size: 9.5px; text-transform: uppercase; letter-spacing: .06em; color: #64748b; }
        .kv dd { margin: 0 0 6px; font-size: 13px; font-weight: 600; font-variant-numeric: tabular-nums; }

        .pills { display: flex; flex-wrap: wrap; gap: 6px; margin: 10px 0 0; }
        .pill {
          border: 1px solid currentColor; border-radius: 5px;
          padding: 2px 7px; font-size: 9.5px; font-weight: 700;
          text-transform: uppercase; letter-spacing: .05em;
        }

        .summary {
          border-left: 3px solid #0d9488; background: #f0fdfa;
          padding: 11px 14px; border-radius: 0 7px 7px 0; margin: 6px 0 0;
        }

        .finding {
          border: 1px solid #e2e8f0; border-left-width: 3px;
          border-radius: 0 8px 8px 0; padding: 13px 15px; margin: 0 0 11px;
          break-inside: avoid; page-break-inside: avoid;
        }
        .finding .loc { font-size: 11px; margin: 3px 0 8px; }
        .finding .label {
          font-size: 9px; text-transform: uppercase; letter-spacing: .07em;
          color: #64748b; font-weight: 700; margin: 9px 0 2px;
        }
        .evidence {
          background: #0f172a; color: #e2e8f0; padding: 9px 11px;
          border-radius: 6px; font-size: 10.5px; white-space: pre-wrap;
          word-break: break-all; margin: 3px 0 0;
        }
        .fix { background: #f0fdf4; border-left: 2px solid #16a34a; padding: 7px 11px; border-radius: 0 5px 5px 0; }
        .meta { font-size: 9.5px; color: #94a3b8; margin-top: 9px; }

        table.toc { width: 100%; border-collapse: collapse; font-size: 11.5px; }
        table.toc th, table.toc td { text-align: left; padding: 5px 8px; border-bottom: 1px solid #eef2f6; }
        table.toc th { font-size: 9.5px; text-transform: uppercase; letter-spacing: .05em; color: #64748b; }

        .footer { margin-top: 34px; padding-top: 12px; border-top: 1px solid #e2e8f0; font-size: 10px; color: #94a3b8; }
        .noprint { margin-bottom: 22px; }

        @page { size: A4; margin: 14mm; }
        @media print {
          .doc { padding: 0; max-width: none; font-size: 10.5pt; }
          .noprint { display: none !important; }
          h2 { break-after: avoid; }
        }
      `}</style>

      <div className="noprint">
        <button
          onClick={() => window.print()}
          style={{
            background: '#0d9488',
            color: '#fff',
            border: 0,
            borderRadius: 8,
            padding: '10px 18px',
            fontSize: 13,
            fontWeight: 600,
            cursor: 'pointer',
          }}
        >
          Save as PDF
        </button>
        <span style={{ marginLeft: 12, fontSize: 12, color: '#64748b' }}>
          Choose “Save as PDF” as the destination.
        </span>
      </div>

      <div className="brand">
        <span className="brand-mark">CS</span>
        <strong style={{ fontSize: 13 }}>CodeSentinel</strong>
        <span className="muted" style={{ fontSize: 11 }}>· Security code review report</span>
      </div>

      <h1>{repoName(scan.repository_url)}</h1>
      <p className="muted" style={{ margin: '0 0 4px' }}>
        {scan.pr_number
          ? `Pull request #${scan.pr_number}${scan.pr_title ? ` — ${scan.pr_title}` : ''}`
          : 'Default branch review'}
      </p>
      <p className="muted mono" style={{ fontSize: 11, margin: 0 }}>
        {new Date(scan.created_at).toLocaleString()}
        {scan.head_sha ? ` · ${scan.head_sha.slice(0, 10)}` : ''}
      </p>

      <div className="verdict">
        <div className="grade">{scan.grade ?? '?'}</div>
        <dl className="kv">
          <div>
            <dt>Risk score</dt>
            <dd>{scan.risk_score ?? 0}/100</dd>
          </div>
          <div>
            <dt>Findings</dt>
            <dd>{scan.findings_count}</dd>
          </div>
          <div>
            <dt>Files analysed</dt>
            <dd>{scan.files_analysed ?? 0}</dd>
          </div>
          <div>
            <dt>Duration</dt>
            <dd>{scan.duration_ms ? `${(scan.duration_ms / 1000).toFixed(1)}s` : '—'}</dd>
          </div>
        </dl>
      </div>

      <div className="pills">
        {ORDER.filter((s) => counts[s] > 0).map((s) => (
          <span key={s} className="pill" style={{ color: SEV_COLOR[s] }}>
            {s} {counts[s]}
          </span>
        ))}
        {scan.findings_count === 0 && (
          <span className="pill" style={{ color: '#15803d' }}>
            {(scan.files_analysed ?? 0) === 0 ? 'nothing analysed' : 'no findings'}
          </span>
        )}
      </div>

      {scan.ai_summary && (
        <>
          <h2>Executive summary</h2>
          <div className="summary">
            {scan.ai_summary}
            {scan.ai_provider && (
              <div className="meta">Generated by {scan.ai_provider}</div>
            )}
          </div>
        </>
      )}

      {open.length > 0 && (
        <>
          <h2>Findings index</h2>
          <table className="toc">
            <thead>
              <tr>
                <th style={{ width: 30 }}>#</th>
                <th style={{ width: 62 }}>Severity</th>
                <th>Issue</th>
                <th style={{ width: 210 }}>Location</th>
              </tr>
            </thead>
            <tbody>
              {open.map((f, i) => (
                <tr key={f.id}>
                  <td className="mono">{i + 1}</td>
                  <td style={{ color: SEV_COLOR[f.severity], fontWeight: 700, fontSize: 10 }}>
                    {f.severity.toUpperCase()}
                  </td>
                  <td>{f.title}</td>
                  <td className="mono" style={{ fontSize: 10.5, wordBreak: 'break-all' }}>
                    {f.file_path}
                    {f.line_start ? `:${f.line_start}` : ''}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>

          <h2>Detailed findings</h2>
          {open.map((f, i) => (
            <div
              key={f.id}
              className="finding"
              style={{ borderLeftColor: SEV_COLOR[f.severity] }}
            >
              <h3>
                <span style={{ color: SEV_COLOR[f.severity] }}>
                  {i + 1}. [{f.severity.toUpperCase()}]
                </span>{' '}
                {f.title}
              </h3>
              <p className="loc muted mono">
                {f.file_path}
                {f.line_start ? `:${f.line_start}` : ''}
                {f.cwe ? ` · ${f.cwe}` : ''}
              </p>

              {f.description && (
                <>
                  <div className="label">Impact</div>
                  <div>{f.description}</div>
                </>
              )}

              {f.evidence && (
                <>
                  <div className="label">Evidence (credentials redacted)</div>
                  <pre className="evidence">{f.evidence}</pre>
                </>
              )}

              {f.recommendation && (
                <>
                  <div className="label">Remediation</div>
                  <div className="fix">{f.recommendation}</div>
                </>
              )}

              <div className="meta mono">
                {f.rule_id} · {f.category}
                {f.confidence != null ? ` · confidence ${Math.round(f.confidence * 100)}%` : ''}
                {f.source ? ` · ${f.source === 'llm' ? 'AI analysis' : f.source}` : ''}
              </div>
            </div>
          ))}
        </>
      )}

      {open.length === 0 && (
        <>
          <h2>Findings</h2>
          <p>
            {(scan.files_analysed ?? 0) === 0
              ? 'No reviewable source files were found, so this is not a clean result. Lockfiles, binaries and vendored directories are excluded from analysis.'
              : `No open findings across ${scan.files_analysed} reviewed files.`}
          </p>
        </>
      )}

      {triaged.length > 0 && (
        <>
          <h2>Triaged ({triaged.length})</h2>
          <table className="toc">
            <tbody>
              {triaged.map((f) => (
                <tr key={f.id}>
                  <td style={{ color: SEV_COLOR[f.severity], fontWeight: 700, fontSize: 10, width: 62 }}>
                    {f.severity.toUpperCase()}
                  </td>
                  <td>{f.title}</td>
                  <td className="muted" style={{ width: 100 }}>
                    {f.status.replace('_', ' ')}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}

      <h2>Method &amp; limitations</h2>
      <p className="muted" style={{ fontSize: 11.5 }}>
        Findings come from deterministic secret and insecure-pattern analysers combined with an AI
        review of the highest-risk files. Credential values are redacted before storage and are never
        transmitted to the AI provider. Code is read through the GitHub API and never executed.
      </p>
      <p className="muted" style={{ fontSize: 11.5 }}>
        This is an automated review. It does not prove the absence of vulnerabilities: coverage is
        limited to the files listed above, and findings should be confirmed by a human before action.
      </p>

      <div className="footer">
        CodeSentinel · scan {scan.id} · generated {new Date().toLocaleString()}
      </div>
    </div>
  )
}

export default function ReportPage() {
  return (
    <Suspense fallback={<p style={{ padding: 40, fontFamily: 'system-ui' }}>Loading…</p>}>
      <ReportBody />
    </Suspense>
  )
}
