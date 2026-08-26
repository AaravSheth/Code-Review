'use client'

import { useState } from 'react'
import Link from 'next/link'
import { Shield, Terminal, HelpCircle, Download, Copy, Check } from 'lucide-react'

export default function SettingsPage() {
  const [copied, setCopied] = useState<string | null>(null)

  const copy = (text: string, id: string) => {
    navigator.clipboard.writeText(text)
    setCopied(id)
    setTimeout(() => setCopied(null), 2000)
  }

  return (
    <div className="min-h-screen bg-[rgb(8,9,12)]">
      {/* Header */}
      <header className="border-b border-[rgb(35,38,47)] bg-[rgb(15,17,22)]">
        <div className="max-w-6xl mx-auto px-6 py-6">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-3">
              <Shield className="w-8 h-8 text-[rgb(45,212,191)]" />
              <div>
                <h1 className="text-2xl font-bold text-[rgb(232,237,247)]">Settings</h1>
                <p className="text-sm text-[rgb(154,166,189)]">Configure security hooks and help</p>
              </div>
            </div>
            <Link
              href="/"
              className="px-4 py-2 text-sm text-[rgb(232,237,247)] bg-[rgb(21,24,31)] border border-[rgb(35,38,47)] rounded-lg hover:border-[rgb(45,212,191)] transition-all"
            >
              ← Dashboard
            </Link>
          </div>
        </div>
      </header>

      <div className="max-w-6xl mx-auto px-6 py-8 space-y-6">
        {/* Quick Access */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <Link
            href="/help"
            className="group p-6 bg-[rgb(15,17,22)] border border-[rgb(35,38,47)] rounded-xl hover:border-[rgb(45,212,191)] transition-all"
          >
            <HelpCircle className="w-8 h-8 text-[rgb(45,212,191)] mb-3" />
            <h3 className="text-lg font-semibold text-[rgb(232,237,247)] mb-2">AI Help Assistant</h3>
            <p className="text-sm text-[rgb(154,166,189)]">
              Get instant answers about commands, errors, and features
            </p>
          </Link>

          <a
            href="/CLI_GUIDE.md"
            className="group p-6 bg-[rgb(15,17,22)] border border-[rgb(35,38,47)] rounded-xl hover:border-[rgb(45,212,191)] transition-all"
          >
            <Terminal className="w-8 h-8 text-[rgb(45,212,191)] mb-3" />
            <h3 className="text-lg font-semibold text-[rgb(232,237,247)] mb-2">CLI Documentation</h3>
            <p className="text-sm text-[rgb(154,166,189)]">
              Complete command reference and usage guides
            </p>
          </a>
        </div>

        {/* Git Hooks */}
        <div className="bg-[rgb(15,17,22)] border border-[rgb(35,38,47)] rounded-xl p-6">
          <div className="flex items-center gap-3 mb-6">
            <Shield className="w-6 h-6 text-[rgb(45,212,191)]" />
            <h2 className="text-xl font-bold text-[rgb(232,237,247)]">Git Hooks Installation</h2>
          </div>

          <div className="space-y-6">
            {/* macOS/Linux */}
            <div>
              <div className="flex items-center justify-between mb-2">
                <h3 className="text-sm font-semibold text-[rgb(232,237,247)]">macOS / Linux</h3>
                <button
                  onClick={() => copy('./install-hooks.sh', 'mac')}
                  className="flex items-center gap-2 px-3 py-1 text-xs bg-[rgb(21,24,31)] text-[rgb(154,166,189)] rounded hover:text-[rgb(45,212,191)] transition-colors"
                >
                  {copied === 'mac' ? <Check className="w-3 h-3" /> : <Copy className="w-3 h-3" />}
                  {copied === 'mac' ? 'Copied' : 'Copy'}
                </button>
              </div>
              <pre className="bg-[rgb(8,9,12)] border border-[rgb(35,38,47)] text-[rgb(232,237,247)] p-4 rounded-lg text-sm overflow-x-auto">
                <code>./install-hooks.sh</code>
              </pre>
            </div>

            {/* Windows */}
            <div>
              <div className="flex items-center justify-between mb-2">
                <h3 className="text-sm font-semibold text-[rgb(232,237,247)]">Windows (PowerShell)</h3>
                <button
                  onClick={() => copy('.\\install-hooks.ps1', 'win')}
                  className="flex items-center gap-2 px-3 py-1 text-xs bg-[rgb(21,24,31)] text-[rgb(154,166,189)] rounded hover:text-[rgb(45,212,191)] transition-colors"
                >
                  {copied === 'win' ? <Check className="w-3 h-3" /> : <Copy className="w-3 h-3" />}
                  {copied === 'win' ? 'Copied' : 'Copy'}
                </button>
              </div>
              <pre className="bg-[rgb(8,9,12)] border border-[rgb(35,38,47)] text-[rgb(232,237,247)] p-4 rounded-lg text-sm overflow-x-auto">
                <code>.\\install-hooks.ps1</code>
              </pre>
            </div>

            {/* Downloads */}
            <div className="pt-4 border-t border-[rgb(35,38,47)]">
              <h3 className="text-sm font-semibold text-[rgb(232,237,247)] mb-3">Download Scripts</h3>
              <div className="flex flex-wrap gap-2">
                <a
                  href="/install-hooks.sh"
                  download
                  className="inline-flex items-center gap-2 px-4 py-2 bg-[rgb(45,212,191)] text-[rgb(8,9,12)] rounded-lg hover:bg-[rgb(13,148,136)] transition-colors text-sm font-medium"
                >
                  <Download className="w-4 h-4" />
                  install-hooks.sh
                </a>
                <a
                  href="/install-hooks.ps1"
                  download
                  className="inline-flex items-center gap-2 px-4 py-2 bg-[rgb(45,212,191)] text-[rgb(8,9,12)] rounded-lg hover:bg-[rgb(13,148,136)] transition-colors text-sm font-medium"
                >
                  <Download className="w-4 h-4" />
                  install-hooks.ps1
                </a>
              </div>
            </div>
          </div>
        </div>

        {/* Troubleshooting */}
        <div className="bg-[rgb(15,17,22)] border border-[rgb(35,38,47)] rounded-xl p-6">
          <h2 className="text-lg font-bold text-[rgb(232,237,247)] mb-4">Common Issues</h2>
          <div className="space-y-3">
            <div>
              <h3 className="text-sm font-semibold text-[rgb(232,237,247)] mb-1">Hooks not executing</h3>
              <p className="text-sm text-[rgb(154,166,189)]">
                Make executable: <code className="bg-[rgb(8,9,12)] px-2 py-0.5 rounded text-[rgb(45,212,191)]">chmod +x .git/hooks/*</code>
              </p>
            </div>
            <div>
              <h3 className="text-sm font-semibold text-[rgb(232,237,247)] mb-1">Test hooks manually</h3>
              <p className="text-sm text-[rgb(154,166,189)]">
                Run: <code className="bg-[rgb(8,9,12)] px-2 py-0.5 rounded text-[rgb(45,212,191)]">.git/hooks/pre-push</code>
              </p>
            </div>
            <div>
              <h3 className="text-sm font-semibold text-[rgb(232,237,247)] mb-1">Need help?</h3>
              <p className="text-sm text-[rgb(154,166,189)]">
                Use the <Link href="/help" className="text-[rgb(45,212,191)] hover:underline">AI Help Assistant</Link> for troubleshooting
              </p>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
