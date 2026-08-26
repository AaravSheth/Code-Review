'use client'

import { useState } from 'react'
import Link from 'next/link'
import { Shield, Terminal, BookOpen, Download, CheckCircle, AlertCircle, Sparkles, ExternalLink, Key } from 'lucide-react'

export default function SettingsPage() {
  const [copiedCommand, setCopiedCommand] = useState<string | null>(null)

  const copyToClipboard = (text: string, label: string) => {
    navigator.clipboard.writeText(text)
    setCopiedCommand(label)
    setTimeout(() => setCopiedCommand(null), 2000)
  }

  const installCommands = {
    macLinux: `./install-hooks.sh`,
    windowsPowerShell: `.\\install-hooks.ps1`,
    windowsGitBash: `./install-hooks.sh`,
    manual: `# Navigate to your repository
cd /path/to/your/repo

# Copy pre-push hook
cp hooks/pre-push .git/hooks/
chmod +x .git/hooks/pre-push

# Test it
git push --dry-run`,
  }

  const baseUrl = typeof window !== 'undefined' ? window.location.origin : 'https://code-review-bdn2.vercel.app'
  const cliAuthUrl = `${baseUrl}/api/cli/auth`

  return (
    <div className="min-h-screen bg-[rgb(8,9,12)]">
      {/* Header */}
      <header className="border-b border-[rgb(35,38,47)] bg-[rgb(15,17,22)]">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6">
          <div className="flex items-center justify-between">
            <div>
              <h1 className="text-3xl font-bold text-[rgb(232,237,247)]">Settings</h1>
              <p className="mt-1 text-sm text-[rgb(154,166,189)]">
                Configure security hooks and CLI authentication
              </p>
            </div>
            <Link
              href="/"
              className="px-4 py-2 text-sm font-medium text-[rgb(232,237,247)] bg-[rgb(21,24,31)] border border-[rgb(35,38,47)] rounded-lg hover:border-[rgb(45,212,191)] transition-all"
            >
              ← Dashboard
            </Link>
          </div>
        </div>
      </header>

      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          {/* Quick Actions */}
          <div className="lg:col-span-3">
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              <Link
                href="/help"
                className="group relative overflow-hidden bg-[rgb(15,17,22)] border border-[rgb(35,38,47)] rounded-xl p-6 hover:border-[rgb(45,212,191)] transition-all duration-300"
              >
                <div className="relative z-10">
                  <Sparkles className="w-8 h-8 mb-3 text-[rgb(45,212,191)]" />
                  <h3 className="text-xl font-bold mb-2 text-[rgb(232,237,247)]">AI Help Assistant</h3>
                  <p className="text-[rgb(154,166,189)] text-sm">
                    Get instant answers about commands, errors, and troubleshooting
                  </p>
                </div>
              </Link>

              <Link
                href={`${baseUrl}/CLI_GUIDE.md`}
                target="_blank"
                rel="noopener noreferrer"
                className="group relative overflow-hidden bg-[rgb(15,17,22)] border border-[rgb(35,38,47)] rounded-xl p-6 hover:border-[rgb(45,212,191)] transition-all duration-300"
              >
                <div className="relative z-10 flex flex-col h-full">
                  <BookOpen className="w-8 h-8 mb-3 text-[rgb(45,212,191)]" />
                  <h3 className="text-xl font-bold mb-2 text-[rgb(232,237,247)]">CLI Documentation</h3>
                  <p className="text-[rgb(154,166,189)] text-sm mb-4 flex-grow">
                    Complete command reference and usage guides
                  </p>
                  <ExternalLink className="w-4 h-4 ml-auto text-[rgb(45,212,191)]" />
                </div>
              </Link>

              <div className="bg-[rgb(15,17,22)] border border-[rgb(35,38,47)] rounded-xl p-6">
                <Terminal className="w-8 h-8 mb-3 text-[rgb(45,212,191)]" />
                <h3 className="text-xl font-bold mb-2 text-[rgb(232,237,247)]">CLI Commands</h3>
                <p className="text-[rgb(154,166,189)] text-sm">
                  <code className="text-xs bg-[rgb(8,9,12)] px-2 py-1 rounded text-[rgb(45,212,191)]">codesentry --help</code>
                </p>
              </div>
            </div>
          </div>

          {/* Main Content - Two Column */}
          <div className="lg:col-span-2 space-y-6">
            {/* CLI Authentication */}
            <div className="bg-[rgb(15,17,22)] border border-[rgb(35,38,47)] rounded-xl">
              <div className="p-6 border-b border-[rgb(35,38,47)]">
                <div className="flex items-center gap-3">
                  <div className="w-12 h-12 rounded-lg bg-[rgb(45,212,191)]/10 flex items-center justify-center">
                    <Key className="w-6 h-6 text-[rgb(45,212,191)]" />
                  </div>
                  <div>
                    <h2 className="text-xl font-bold text-[rgb(232,237,247)]">CLI Authentication</h2>
                    <p className="text-sm text-[rgb(154,166,189)]">
                      Connect your CLI to this dashboard
                    </p>
                  </div>
                </div>
              </div>

              <div className="p-6 space-y-4">
                <div>
                  <h3 className="text-sm font-semibold text-[rgb(232,237,247)] mb-2">Step 1: Run CLI Command</h3>
                  <pre className="bg-[rgb(8,9,12)] border border-[rgb(35,38,47)] text-[rgb(232,237,247)] p-4 rounded-lg text-sm overflow-x-auto">
                    <code>codesentry login</code>
                  </pre>
                </div>

                <div>
                  <h3 className="text-sm font-semibold text-[rgb(232,237,247)] mb-2">Step 2: Authentication URL</h3>
                  <div className="flex items-center gap-2">
                    <input
                      type="text"
                      readOnly
                      value={cliAuthUrl}
                      className="flex-1 bg-[rgb(8,9,12)] border border-[rgb(35,38,47)] text-[rgb(154,166,189)] px-4 py-2 rounded-lg text-sm"
                    />
                    <button
                      onClick={() => copyToClipboard(cliAuthUrl, 'authUrl')}
                      className="px-4 py-2 bg-[rgb(45,212,191)] text-[rgb(8,9,12)] rounded-lg hover:bg-[rgb(13,148,136)] transition-colors text-sm font-medium"
                    >
                      {copiedCommand === 'authUrl' ? '✓ Copied' : 'Copy'}
                    </button>
                  </div>
                  <p className="text-xs text-[rgb(107,118,137)] mt-2">
                    Paste this URL when prompted by the CLI
                  </p>
                </div>

                <div>
                  <h3 className="text-sm font-semibold text-[rgb(232,237,247)] mb-2">Step 3: Paste Token</h3>
                  <p className="text-sm text-[rgb(154,166,189)]">
                    After visiting the URL, copy the token from your browser and paste it into the CLI
                  </p>
                </div>

                <div className="pt-4 border-t border-[rgb(35,38,47)]">
                  <Link
                    href={`${baseUrl}/CLI_AUTH_GUIDE.md`}
                    target="_blank"
                    className="text-sm text-[rgb(45,212,191)] hover:underline flex items-center gap-2"
                  >
                    View complete CLI authentication guide
                    <ExternalLink className="w-3 h-3" />
                  </Link>
                </div>
              </div>
            </div>

            {/* Git Hooks Installation */}
            <div className="bg-[rgb(15,17,22)] border border-[rgb(35,38,47)] rounded-xl">
              <div className="p-6 border-b border-[rgb(35,38,47)]">
                <div className="flex items-center gap-3">
                  <div className="w-12 h-12 rounded-lg bg-[rgb(45,212,191)]/10 flex items-center justify-center">
                    <Shield className="w-6 h-6 text-[rgb(45,212,191)]" />
                  </div>
                  <div>
                    <h2 className="text-xl font-bold text-[rgb(232,237,247)]">Git Hooks Installation</h2>
                    <p className="text-sm text-[rgb(154,166,189)]">
                      Prevent commits and pushes with security issues
                    </p>
                  </div>
                </div>
              </div>

              <div className="p-6 space-y-6">
                {/* macOS/Linux */}
                <div>
                  <div className="flex items-center justify-between mb-3">
                    <h3 className="font-semibold text-[rgb(232,237,247)]">macOS / Linux</h3>
                    <button
                      onClick={() => copyToClipboard(installCommands.macLinux, 'macLinux')}
                      className="text-xs px-3 py-1 bg-[rgb(21,24,31)] text-[rgb(154,166,189)] rounded hover:text-[rgb(45,212,191)] transition-colors"
                    >
                      {copiedCommand === 'macLinux' ? '✓ Copied!' : 'Copy'}
                    </button>
                  </div>
                  <pre className="bg-[rgb(8,9,12)] border border-[rgb(35,38,47)] text-[rgb(232,237,247)] p-4 rounded-lg text-sm overflow-x-auto">
                    <code>{installCommands.macLinux}</code>
                  </pre>
                </div>

                {/* Windows PowerShell */}
                <div>
                  <div className="flex items-center justify-between mb-3">
                    <h3 className="font-semibold text-[rgb(232,237,247)]">Windows (PowerShell)</h3>
                    <button
                      onClick={() => copyToClipboard(installCommands.windowsPowerShell, 'windowsPowerShell')}
                      className="text-xs px-3 py-1 bg-[rgb(21,24,31)] text-[rgb(154,166,189)] rounded hover:text-[rgb(45,212,191)] transition-colors"
                    >
                      {copiedCommand === 'windowsPowerShell' ? '✓ Copied!' : 'Copy'}
                    </button>
                  </div>
                  <pre className="bg-[rgb(8,9,12)] border border-[rgb(35,38,47)] text-[rgb(232,237,247)] p-4 rounded-lg text-sm overflow-x-auto">
                    <code>{installCommands.windowsPowerShell}</code>
                  </pre>
                </div>

                {/* Windows Git Bash */}
                <div>
                  <div className="flex items-center justify-between mb-3">
                    <h3 className="font-semibold text-[rgb(232,237,247)]">Windows (Git Bash)</h3>
                    <button
                      onClick={() => copyToClipboard(installCommands.windowsGitBash, 'windowsGitBash')}
                      className="text-xs px-3 py-1 bg-[rgb(21,24,31)] text-[rgb(154,166,189)] rounded hover:text-[rgb(45,212,191)] transition-colors"
                    >
                      {copiedCommand === 'windowsGitBash' ? '✓ Copied!' : 'Copy'}
                    </button>
                  </div>
                  <pre className="bg-[rgb(8,9,12)] border border-[rgb(35,38,47)] text-[rgb(232,237,247)] p-4 rounded-lg text-sm overflow-x-auto">
                    <code>{installCommands.windowsGitBash}</code>
                  </pre>
                </div>

                {/* Download Links */}
                <div className="pt-4 border-t border-[rgb(35,38,47)]">
                  <h3 className="font-semibold text-[rgb(232,237,247)] mb-3">Download Scripts</h3>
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
              <div className="space-y-4">
                <div>
                  <h3 className="font-semibold text-[rgb(232,237,247)] mb-2 flex items-center gap-2">
                    <AlertCircle className="w-4 h-4 text-[rgb(45,212,191)]" />
                    Hooks not executing
                  </h3>
                  <p className="text-sm text-[rgb(154,166,189)] ml-6">
                    Ensure hooks are executable: <code className="bg-[rgb(8,9,12)] px-2 py-1 rounded text-[rgb(45,212,191)] text-xs">chmod +x .git/hooks/*</code>
                  </p>
                </div>
                <div>
                  <h3 className="font-semibold text-[rgb(232,237,247)] mb-2 flex items-center gap-2">
                    <AlertCircle className="w-4 h-4 text-[rgb(45,212,191)]" />
                    Windows line endings
                  </h3>
                  <p className="text-sm text-[rgb(154,166,189)] ml-6">
                    Convert line endings: <code className="bg-[rgb(8,9,12)] px-2 py-1 rounded text-[rgb(45,212,191)] text-xs">dos2unix .git/hooks/*</code>
                  </p>
                </div>
                <div>
                  <h3 className="font-semibold text-[rgb(232,237,247)] mb-2 flex items-center gap-2">
                    <AlertCircle className="w-4 h-4 text-[rgb(45,212,191)]" />
                    Test before committing
                  </h3>
                  <p className="text-sm text-[rgb(154,166,189)] ml-6">
                    Run manually: <code className="bg-[rgb(8,9,12)] px-2 py-1 rounded text-[rgb(45,212,191)] text-xs">./.git/hooks/pre-push</code>
                  </p>
                </div>
              </div>
            </div>
          </div>

          {/* Sidebar */}
          <div className="space-y-6">
            {/* Hooks Status */}
            <div className="bg-[rgb(15,17,22)] border border-[rgb(35,38,47)] rounded-xl p-6">
              <h2 className="text-lg font-bold text-[rgb(232,237,247)] mb-4">Available Hooks</h2>
              <div className="space-y-3">
                <div className="flex items-start gap-3">
                  <CheckCircle className="w-5 h-5 text-[rgb(45,212,191)] mt-0.5" />
                  <div>
                    <h3 className="font-semibold text-[rgb(232,237,247)] text-sm">Pre-push</h3>
                    <p className="text-xs text-[rgb(154,166,189)]">Blocks pushes with secrets</p>
                  </div>
                </div>
                <div className="flex items-start gap-3">
                  <CheckCircle className="w-5 h-5 text-[rgb(45,212,191)] mt-0.5" />
                  <div>
                    <h3 className="font-semibold text-[rgb(232,237,247)] text-sm">Pre-commit</h3>
                    <p className="text-xs text-[rgb(154,166,189)]">Scans before committing</p>
                  </div>
                </div>
                <div className="flex items-start gap-3">
                  <CheckCircle className="w-5 h-5 text-[rgb(45,212,191)] mt-0.5" />
                  <div>
                    <h3 className="font-semibold text-[rgb(232,237,247)] text-sm">Commit-msg</h3>
                    <p className="text-xs text-[rgb(154,166,189)]">Validates messages</p>
                  </div>
                </div>
              </div>
            </div>

            {/* Quick Links */}
            <div className="bg-[rgb(15,17,22)] border border-[rgb(35,38,47)] rounded-xl p-6">
              <h2 className="text-lg font-bold text-[rgb(232,237,247)] mb-4">Quick Links</h2>
              <div className="space-y-2">
                <Link
                  href="/help"
                  className="block px-3 py-2 text-sm text-[rgb(45,212,191)] hover:bg-[rgb(21,24,31)] rounded-lg transition-colors"
                >
                  → AI Help Assistant
                </Link>
                <Link
                  href={`${baseUrl}/PRE_PUSH_SECURITY.md`}
                  target="_blank"
                  className="block px-3 py-2 text-sm text-[rgb(45,212,191)] hover:bg-[rgb(21,24,31)] rounded-lg transition-colors"
                >
                  → Pre-push Security Guide
                </Link>
                <Link
                  href={`${baseUrl}/CLI_GUIDE.md`}
                  target="_blank"
                  className="block px-3 py-2 text-sm text-[rgb(45,212,191)] hover:bg-[rgb(21,24,31)] rounded-lg transition-colors"
                >
                  → CLI Command Reference
                </Link>
                <Link
                  href={`${baseUrl}/CLI_AUTH_GUIDE.md`}
                  target="_blank"
                  className="block px-3 py-2 text-sm text-[rgb(45,212,191)] hover:bg-[rgb(21,24,31)] rounded-lg transition-colors"
                >
                  → CLI Authentication Guide
                </Link>
                <Link
                  href={`${baseUrl}/HELP_SYSTEM.md`}
                  target="_blank"
                  className="block px-3 py-2 text-sm text-[rgb(45,212,191)] hover:bg-[rgb(21,24,31)] rounded-lg transition-colors"
                >
                  → Help System Documentation
                </Link>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
