'use client'

import Link from 'next/link'
import { Navigation } from '@/components/Navigation'

export default function RepositoriesPage() {
  return (
    <div className="min-h-screen bg-gradient-to-br from-slate-50 via-blue-50 to-slate-50 dark:from-slate-900 dark:via-slate-800 dark:to-slate-900">
      <Navigation />

      <main className="mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:px-8">
        <div className="text-center py-16">
          <div className="mx-auto h-24 w-24 rounded-full bg-gradient-to-br from-blue-100 to-purple-100 dark:from-blue-900/20 dark:to-purple-900/20 flex items-center justify-center mb-6">
            <svg
              className="h-12 w-12 text-blue-600 dark:text-blue-400"
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={2}
                d="M3 7v10a2 2 0 002 2h14a2 2 0 002-2V9a2 2 0 00-2-2h-6l-2-2H5a2 2 0 00-2 2z"
              />
            </svg>
          </div>
          
          <h1 className="text-3xl font-bold text-slate-900 dark:text-white mb-4">
            Repositories Coming Soon
          </h1>
          
          <p className="text-lg text-slate-600 dark:text-slate-400 mb-8">
            This feature is under development. For now, use the dashboard to create scans.
          </p>
          
          <div className="flex gap-4 justify-center">
            <Link
              href="/dashboard"
              className="inline-flex items-center gap-2 rounded-lg bg-gradient-to-r from-blue-600 to-purple-600 px-6 py-3 text-sm font-semibold text-white shadow-lg hover:from-blue-700 hover:to-purple-700 transition-all"
            >
              <svg className="h-5 w-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 19l-7-7 7-7" />
              </svg>
              Go to Dashboard
            </Link>
          </div>

          <div className="mt-12 rounded-xl bg-white dark:bg-slate-800 p-8 max-w-2xl mx-auto shadow-lg border border-slate-200 dark:border-slate-700">
            <h2 className="text-xl font-bold text-slate-900 dark:text-white mb-4">
              How to Scan Repositories
            </h2>
            
            <div className="text-left space-y-4">
              <div className="flex gap-4">
                <div className="flex-shrink-0 w-8 h-8 rounded-full bg-blue-100 dark:bg-blue-900/20 flex items-center justify-center text-blue-600 dark:text-blue-400 font-bold">
                  1
                </div>
                <div>
                  <h3 className="font-semibold text-slate-900 dark:text-white mb-1">
                    Dashboard Method
                  </h3>
                  <p className="text-sm text-slate-600 dark:text-slate-400">
                    Go to Dashboard → Click "New Scan" → Enter repository URL
                  </p>
                </div>
              </div>

              <div className="flex gap-4">
                <div className="flex-shrink-0 w-8 h-8 rounded-full bg-purple-100 dark:bg-purple-900/20 flex items-center justify-center text-purple-600 dark:text-purple-400 font-bold">
                  2
                </div>
                <div>
                  <h3 className="font-semibold text-slate-900 dark:text-white mb-1">
                    CLI Method
                  </h3>
                  <p className="text-sm text-slate-600 dark:text-slate-400 mb-2">
                    Use the command line interface:
                  </p>
                  <pre className="text-xs bg-slate-900 text-green-400 p-3 rounded-lg overflow-x-auto">
codesentry scan --url https://github.com/owner/repo</pre>
                </div>
              </div>

              <div className="flex gap-4">
                <div className="flex-shrink-0 w-8 h-8 rounded-full bg-green-100 dark:bg-green-900/20 flex items-center justify-center text-green-600 dark:text-green-400 font-bold">
                  3
                </div>
                <div>
                  <h3 className="font-semibold text-slate-900 dark:text-white mb-1">
                    Review Pull Requests
                  </h3>
                  <p className="text-sm text-slate-600 dark:text-slate-400 mb-2">
                    Analyze specific pull requests:
                  </p>
                  <pre className="text-xs bg-slate-900 text-green-400 p-3 rounded-lg overflow-x-auto">
codesentry review-pr owner/repo 123</pre>
                </div>
              </div>
            </div>
          </div>
        </div>
      </main>
    </div>
  )
}
