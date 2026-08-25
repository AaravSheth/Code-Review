'use client'

import { useEffect, useState } from 'react'
import { use } from 'react'
import Link from 'next/link'
import { Navigation } from '@/components/Navigation'

interface Scan {
  id: string
  repository_url: string
  pr_number: number | null
  status: string
  findings_count: number
  critical_count: number
  high_count: number
  medium_count: number
  low_count: number
  info_count: number
  duration_ms: number | null
  error: string | null
  created_at: string
  completed_at: string | null
  report_markdown: string | null
}

interface Finding {
  id: string
  severity: 'critical' | 'high' | 'medium' | 'low' | 'info'
  category: string
  rule_id: string
  file_path: string
  line_start: number | null
  line_end: number | null
  title: string
  description: string
  recommendation: string
  confidence: number
  status: 'open' | 'resolved' | 'false_positive' | 'ignored'
  created_at: string
}

export default function ScanDetailsPage({ params }: { params: Promise<{ id: string }> }) {
  const resolvedParams = use(params)
  const [scan, setScan] = useState<Scan | null>(null)
  const [findings, setFindings] = useState<Finding[]>([])
  const [loading, setLoading] = useState(true)
  const [selectedSeverity, setSelectedSeverity] = useState<string>('all')

  useEffect(() => {
    fetchScanDetails()
  }, [resolvedParams.id])

  const fetchScanDetails = async () => {
    try {
      const response = await fetch(`/api/scans/${resolvedParams.id}`)
      if (response.ok) {
        const data = await response.json()
        setScan(data.scan)
        setFindings(data.findings || [])
      }
    } catch (error) {
      console.error('Failed to fetch scan details:', error)
    } finally {
      setLoading(false)
    }
  }

  const downloadReport = (format: 'json' | 'markdown') => {
    const blob = new Blob(
      [format === 'json' ? JSON.stringify(scan, null, 2) : scan?.report_markdown || '# No report'],
      { type: format === 'json' ? 'application/json' : 'text/markdown' }
    )
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `scan-${resolvedParams.id}.${format}`
    a.click()
  }

  const filteredFindings = selectedSeverity === 'all' 
    ? findings 
    : findings.filter(f => f.severity === selectedSeverity)

  const getSeverityColor = (severity: string) => {
    const colors = {
      critical: 'bg-red-100 text-red-800 dark:bg-red-900/20 dark:text-red-400 border-red-200 dark:border-red-800',
      high: 'bg-orange-100 text-orange-800 dark:bg-orange-900/20 dark:text-orange-400 border-orange-200 dark:border-orange-800',
      medium: 'bg-yellow-100 text-yellow-800 dark:bg-yellow-900/20 dark:text-yellow-400 border-yellow-200 dark:border-yellow-800',
      low: 'bg-blue-100 text-blue-800 dark:bg-blue-900/20 dark:text-blue-400 border-blue-200 dark:border-blue-800',
      info: 'bg-slate-100 text-slate-800 dark:bg-slate-900/20 dark:text-slate-400 border-slate-200 dark:border-slate-800',
    }
    return colors[severity as keyof typeof colors] || colors.info
  }

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 dark:bg-slate-900">
        <div className="text-center">
          <div className="inline-block h-8 w-8 animate-spin rounded-full border-4 border-solid border-blue-500 border-r-transparent" />
          <p className="mt-4 text-slate-600 dark:text-slate-400">Loading scan details...</p>
        </div>
      </div>
    )
  }

  if (!scan) {
    return (
      <div className="min-h-screen bg-slate-50 dark:bg-slate-900">
        <Navigation />
        <main className="mx-auto max-w-7xl px-4 py-16 sm:px-6 lg:px-8">
          <div className="text-center">
            <p className="text-slate-600 dark:text-slate-400">Scan not found</p>
            <Link href="/dashboard" className="mt-4 inline-block text-blue-600 hover:text-blue-800">
              Back to Dashboard
            </Link>
          </div>
        </main>
      </div>
    )
  }

  return (
    <div className="min-h-screen bg-gradient-to-br from-slate-50 via-blue-50 to-slate-50 dark:from-slate-900 dark:via-slate-800 dark:to-slate-900">
      <Navigation />

      <main className="mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:px-8">
        {/* Header */}
        <div className="mb-8">
          <Link href="/dashboard" className="inline-flex items-center text-sm text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-white mb-4">
            <svg className="mr-2 h-4 w-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 19l-7-7 7-7" />
            </svg>
            Back to Dashboard
          </Link>
          <div className="flex items-start justify-between">
            <div>
              <h1 className="text-3xl font-bold text-slate-900 dark:text-white">
                {scan.repository_url.split('/').slice(-2).join('/')}
              </h1>
              <p className="mt-2 text-sm text-slate-600 dark:text-slate-400">
                {scan.pr_number ? `Pull Request #${scan.pr_number}` : 'Full Repository Scan'}
              </p>
            </div>
            <div className="flex gap-3">
              <button
                onClick={() => downloadReport('json')}
                className="flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-600 dark:bg-slate-800 dark:text-slate-300 dark:hover:bg-slate-700"
              >
                <svg className="h-4 w-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 10v6m0 0l-3-3m3 3l3-3m2 8H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
                </svg>
                Download JSON
              </button>
              <button
                onClick={() => downloadReport('markdown')}
                className="flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-600 dark:bg-slate-800 dark:text-slate-300 dark:hover:bg-slate-700"
              >
                <svg className="h-4 w-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 10v6m0 0l-3-3m3 3l3-3m2 8H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
                </svg>
                Download Markdown
              </button>
            </div>
          </div>
        </div>

        {/* Stats Cards */}
        <div className="mb-8 grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
          <div className="rounded-xl bg-white p-6 shadow-md dark:bg-slate-800 border border-slate-200 dark:border-slate-700">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm font-medium text-slate-600 dark:text-slate-400">Status</p>
                <p className="mt-2 text-2xl font-bold text-slate-900 dark:text-white">
                  <span className={`inline-flex rounded-full px-3 py-1 text-sm font-semibold ${
                    scan.status === 'completed'
                      ? 'bg-green-100 text-green-800 dark:bg-green-900/20 dark:text-green-400'
                      : scan.status === 'running'
                      ? 'bg-blue-100 text-blue-800 dark:bg-blue-900/20 dark:text-blue-400'
                      : scan.status === 'queued'
                      ? 'bg-yellow-100 text-yellow-800 dark:bg-yellow-900/20 dark:text-yellow-400'
                      : 'bg-red-100 text-red-800 dark:bg-red-900/20 dark:text-red-400'
                  }`}>
                    {scan.status.toUpperCase()}
                  </span>
                </p>
              </div>
            </div>
          </div>

          <div className="rounded-xl bg-white p-6 shadow-md dark:bg-slate-800 border border-red-200 dark:border-red-800">
            <p className="text-sm font-medium text-red-600 dark:text-red-400">Critical</p>
            <p className="mt-2 text-4xl font-bold text-red-600 dark:text-red-400">{scan.critical_count}</p>
          </div>

          <div className="rounded-xl bg-white p-6 shadow-md dark:bg-slate-800 border border-orange-200 dark:border-orange-800">
            <p className="text-sm font-medium text-orange-600 dark:text-orange-400">High</p>
            <p className="mt-2 text-4xl font-bold text-orange-600 dark:text-orange-400">{scan.high_count}</p>
          </div>

          <div className="rounded-xl bg-white p-6 shadow-md dark:bg-slate-800 border border-slate-200 dark:border-slate-700">
            <p className="text-sm font-medium text-slate-600 dark:text-slate-400">Total Findings</p>
            <p className="mt-2 text-4xl font-bold text-slate-900 dark:text-white">{scan.findings_count}</p>
          </div>
        </div>

        {/* Findings */}
        <div className="rounded-xl bg-white shadow-md dark:bg-slate-800 border border-slate-200 dark:border-slate-700">
          <div className="border-b border-slate-200 px-6 py-4 dark:border-slate-700">
            <div className="flex items-center justify-between">
              <h2 className="text-xl font-bold text-slate-900 dark:text-white">Findings</h2>
              <select
                value={selectedSeverity}
                onChange={(e) => setSelectedSeverity(e.target.value)}
                className="rounded-lg border border-slate-300 px-4 py-2 text-sm text-slate-900 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500 dark:border-slate-600 dark:bg-slate-700 dark:text-white"
              >
                <option value="all">All Severities</option>
                <option value="critical">Critical</option>
                <option value="high">High</option>
                <option value="medium">Medium</option>
                <option value="low">Low</option>
                <option value="info">Info</option>
              </select>
            </div>
          </div>

          <div className="divide-y divide-slate-200 dark:divide-slate-700">
            {filteredFindings.length === 0 ? (
              <div className="px-6 py-12 text-center">
                <p className="text-sm text-slate-500 dark:text-slate-400">
                  No findings {selectedSeverity !== 'all' ? `with severity "${selectedSeverity}"` : ''}
                </p>
              </div>
            ) : (
              filteredFindings.map((finding) => (
                <div key={finding.id} className="px-6 py-6 hover:bg-slate-50 dark:hover:bg-slate-700/50 transition-colors">
                  <div className="flex items-start justify-between">
                    <div className="flex-1">
                      <div className="flex items-center gap-3 mb-3">
                        <span className={`inline-flex rounded-full border px-3 py-1 text-xs font-semibold ${getSeverityColor(finding.severity)}`}>
                          {finding.severity.toUpperCase()}
                        </span>
                        <span className="text-xs text-slate-500 dark:text-slate-400">{finding.category}</span>
                        <span className="text-xs font-mono text-slate-400 dark:text-slate-500">{finding.rule_id}</span>
                      </div>
                      <h3 className="text-lg font-semibold text-slate-900 dark:text-white mb-2">
                        {finding.title}
                      </h3>
                      <p className="text-sm text-slate-600 dark:text-slate-400 mb-4">
                        {finding.description}
                      </p>
                      <div className="flex items-center gap-4 text-xs text-slate-500 dark:text-slate-400 mb-4">
                        <span className="flex items-center gap-1">
                          <svg className="h-4 w-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
                          </svg>
                          {finding.file_path}
                        </span>
                        {finding.line_start && (
                          <span>Lines: {finding.line_start}–{finding.line_end || finding.line_start}</span>
                        )}
                        <span>Confidence: {Math.round(finding.confidence * 100)}%</span>
                      </div>
                      {finding.recommendation && (
                        <div className="rounded-lg bg-blue-50 p-4 dark:bg-blue-900/20 border border-blue-200 dark:border-blue-800">
                          <p className="text-xs font-semibold text-blue-900 dark:text-blue-400 mb-1">
                            💡 Recommendation
                          </p>
                          <p className="text-sm text-blue-800 dark:text-blue-300">
                            {finding.recommendation}
                          </p>
                        </div>
                      )}
                    </div>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      </main>
    </div>
  )
}
