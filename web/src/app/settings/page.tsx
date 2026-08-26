'use client'

import { useState } from 'react'
import Link from 'next/link'
import { Shield, Terminal, BookOpen, Download, CheckCircle, AlertCircle, Sparkles, ExternalLink } from 'lucide-react'

export default function SettingsPage() {
  const [copiedCommand, setCopiedCommand] = useState<string | null>(null)

  const copyToClipboard = (text: string, label: string) => {
    navigator.clipboard.writeText(text)
    setCopiedCommand(label)
    setTimeout(() => setCopiedCommand(null), 2000)
  }

  const installCommands = {
    macLinux: `# Download and run installer
curl -O https://raw.githubusercontent.com/your-repo/codesentry/main/install-hooks.sh
chmod +x install-hooks.sh
./install-hooks.sh`,
    windowsPowerShell: `# Download and run installer
Invoke-WebRequest -Uri https://raw.githubusercontent.com/your-repo/codesentry/main/install-hooks.ps1 -OutFile install-hooks.ps1
.\\install-hooks.ps1`,
    windowsGitBash: `# Download and run installer
curl -O https://raw.githubusercontent.com/your-repo/codesentry/main/install-hooks.sh
chmod +x install-hooks.sh
./install-hooks.sh`,
    manual: `# Navigate to your repository
cd /path/to/your/repo

# Copy pre-push hook
cp hooks/pre-push .git/hooks/
chmod +x .git/hooks/pre-push

# Test it
git push --dry-run`,
  }

  return (
    <div className="min-h-screen bg-gray-50 dark:bg-gray-900">
      {/* Header */}
      <header className="border-b border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6">
          <div className="flex items-center justify-between">
            <div>
              <h1 className="text-3xl font-bold text-gray-900 dark:text-white">Settings</h1>
              <p className="mt-1 text-sm text-gray-600 dark:text-gray-400">
                Configure security hooks and access help
              </p>
            </div>
            <Link
              href="/"
              className="px-4 py-2 text-sm font-medium text-gray-700 dark:text-gray-300 bg-white dark:bg-gray-700 border border-gray-300 dark:border-gray-600 rounded-lg hover:bg-gray-50 dark:hover:bg-gray-600 transition-colors"
            >
              Back to Dashboard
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
                className="group relative overflow-hidden bg-gradient-to-br from-blue-500 to-purple-600 rounded-xl p-6 text-white hover:shadow-xl transition-all duration-300"
              >
                <div className="relative z-10">
                  <Sparkles className="w-8 h-8 mb-3" />
                  <h3 className="text-xl font-bold mb-2">AI Help Assistant</h3>
                  <p className="text-blue-100 text-sm">
                    Get instant answers about commands, errors, and troubleshooting
                  </p>
                </div>
                <div className="absolute inset-0 bg-gradient-to-br from-blue-600 to-purple-700 opacity-0 group-hover:opacity-100 transition-opacity" />
              </Link>

              <a
                href="https://github.com/your-repo/codesentry/blob/main/CLI_GUIDE.md"
                target="_blank"
                rel="noopener noreferrer"
                className="group relative overflow-hidden bg-gradient-to-br from-green-500 to-teal-600 rounded-xl p-6 text-white hover:shadow-xl transition-all duration-300"
              >
                <div className="relative z-10 flex flex-col h-full">
                  <BookOpen className="w-8 h-8 mb-3" />
                  <h3 className="text-xl font-bold mb-2">Documentation</h3>
                  <p className="text-green-100 text-sm mb-4 flex-grow">
                    Complete guides, API reference, and examples
                  </p>
                  <ExternalLink className="w-4 h-4 ml-auto" />
                </div>
                <div className="absolute inset-0 bg-gradient-to-br from-green-600 to-teal-700 opacity-0 group-hover:opacity-100 transition-opacity" />
              </a>

              <div className="bg-gradient-to-br from-orange-500 to-red-600 rounded-xl p-6 text-white">
                <Terminal className="w-8 h-8 mb-3" />
                <h3 className="text-xl font-bold mb-2">CLI Commands</h3>
                <p className="text-orange-100 text-sm">
                  <code className="text-xs bg-black/20 px-2 py-1 rounded">codesentry --help</code>
                </p>
              </div>
            </div>
          </div>

          {/* Git Hooks Installation */}
          <div className="lg:col-span-2 space-y-6">
            <div className="bg-white dark:bg-gray-800 rounded-xl shadow-sm border border-gray-200 dark:border-gray-700">
              <div className="p-6 border-b border-gray-200 dark:border-gray-700">
                <div className="flex items-center gap-3">
                  <div className="w-12 h-12 rounded-lg bg-blue-100 dark:bg-blue-900/30 flex items-center justify-center">
                    <Shield className="w-6 h-6 text-blue-600 dark:text-blue-400" />
                  </div>
                  <div>
                    <h2 className="text-xl font-bold text-gray-900 dark:text-white">Git Hooks Installation</h2>
                    <p className="text-sm text-gray-600 dark:text-gray-400">
                      Prevent commits and pushes with security issues
                    </p>
                  </div>
                </div>
              </div>

              <div className="p-6 space-y-6">
                {/* macOS/Linux */}
                <div>
                  <div className="flex items-center justify-between mb-3">
                    <h3 className="font-semibold text-gray-900 dark:text-white">macOS / Linux</h3>
                    <button
                      onClick={() => copyToClipboard(installCommands.macLinux, 'macLinux')}
                      className="text-xs px-3 py-1 bg-gray-100 dark:bg-gray-700 text-gray-700 dark:text-gray-300 rounded hover:bg-gray-200 dark:hover:bg-gray-600 transition-colors"
                    >
                      {copiedCommand === 'macLinux' ? '✓ Copied!' : 'Copy'}
                    </button>
                  </div>
                  <pre className="bg-gray-900 text-gray-100 p-4 rounded-lg text-sm overflow-x-auto">
                    <code>{installCommands.macLinux}</code>
                  </pre>
                </div>

                {/* Windows PowerShell */}
                <div>
                  <div className="flex items-center justify-between mb-3">
                    <h3 className="font-semibold text-gray-900 dark:text-white">Windows (PowerShell)</h3>
                    <button
                      onClick={() => copyToClipboard(installCommands.windowsPowerShell, 'windowsPowerShell')}
                      className="text-xs px-3 py-1 bg-gray-100 dark:bg-gray-700 text-gray-700 dark:text-gray-300 rounded hover:bg-gray-200 dark:hover:bg-gray-600 transition-colors"
                    >
                      {copiedCommand === 'windowsPowerShell' ? '✓ Copied!' : 'Copy'}
                    </button>
                  </div>
                  <pre className="bg-gray-900 text-gray-100 p-4 rounded-lg text-sm overflow-x-auto">
                    <code>{installCommands.windowsPowerShell}</code>
                  </pre>
                </div>

                {/* Windows Git Bash */}
                <div>
                  <div className="flex items-center justify-between mb-3">
                    <h3 className="font-semibold text-gray-900 dark:text-white">Windows (Git Bash)</h3>
                    <button
                      onClick={() => copyToClipboard(installCommands.windowsGitBash, 'windowsGitBash')}
                      className="text-xs px-3 py-1 bg-gray-100 dark:bg-gray-700 text-gray-700 dark:text-gray-300 rounded hover:bg-gray-200 dark:hover:bg-gray-600 transition-colors"
                    >
                      {copiedCommand === 'windowsGitBash' ? '✓ Copied!' : 'Copy'}
                    </button>
                  </div>
                  <pre className="bg-gray-900 text-gray-100 p-4 rounded-lg text-sm overflow-x-auto">
                    <code>{installCommands.windowsGitBash}</code>
                  </pre>
                </div>

                {/* Manual Installation */}
                <div>
                  <div className="flex items-center justify-between mb-3">
                    <h3 className="font-semibold text-gray-900 dark:text-white">Manual Installation</h3>
                    <button
                      onClick={() => copyToClipboard(installCommands.manual, 'manual')}
                      className="text-xs px-3 py-1 bg-gray-100 dark:bg-gray-700 text-gray-700 dark:text-gray-300 rounded hover:bg-gray-200 dark:hover:bg-gray-600 transition-colors"
                    >
                      {copiedCommand === 'manual' ? '✓ Copied!' : 'Copy'}
                    </button>
                  </div>
                  <pre className="bg-gray-900 text-gray-100 p-4 rounded-lg text-sm overflow-x-auto">
                    <code>{installCommands.manual}</code>
                  </pre>
                </div>

                {/* Download Links */}
                <div className="pt-4 border-t border-gray-200 dark:border-gray-700">
                  <h3 className="font-semibold text-gray-900 dark:text-white mb-3">Direct Downloads</h3>
                  <div className="flex flex-wrap gap-2">
                    <a
                      href="/install-hooks.sh"
                      download
                      className="inline-flex items-center gap-2 px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition-colors text-sm"
                    >
                      <Download className="w-4 h-4" />
                      install-hooks.sh
                    </a>
                    <a
                      href="/install-hooks.ps1"
                      download
                      className="inline-flex items-center gap-2 px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition-colors text-sm"
                    >
                      <Download className="w-4 h-4" />
                      install-hooks.ps1
                    </a>
                  </div>
                </div>
              </div>
            </div>

            {/* Troubleshooting */}
            <div className="bg-white dark:bg-gray-800 rounded-xl shadow-sm border border-gray-200 dark:border-gray-700 p-6">
              <h2 className="text-lg font-bold text-gray-900 dark:text-white mb-4">Common Issues</h2>
              <div className="space-y-4">
                <div>
                  <h3 className="font-semibold text-gray-900 dark:text-white mb-2 flex items-center gap-2">
                    <AlertCircle className="w-4 h-4 text-yellow-500" />
                    Hooks not executing
                  </h3>
                  <p className="text-sm text-gray-600 dark:text-gray-400 ml-6">
                    Ensure hooks are executable: <code className="bg-gray-100 dark:bg-gray-700 px-2 py-1 rounded text-xs">chmod +x .git/hooks/*</code>
                  </p>
                </div>
                <div>
                  <h3 className="font-semibold text-gray-900 dark:text-white mb-2 flex items-center gap-2">
                    <AlertCircle className="w-4 h-4 text-yellow-500" />
                    Windows line endings
                  </h3>
                  <p className="text-sm text-gray-600 dark:text-gray-400 ml-6">
                    Convert line endings: <code className="bg-gray-100 dark:bg-gray-700 px-2 py-1 rounded text-xs">dos2unix .git/hooks/*</code>
                  </p>
                </div>
                <div>
                  <h3 className="font-semibold text-gray-900 dark:text-white mb-2 flex items-center gap-2">
                    <AlertCircle className="w-4 h-4 text-yellow-500" />
                    Test before committing
                  </h3>
                  <p className="text-sm text-gray-600 dark:text-gray-400 ml-6">
                    Run manually: <code className="bg-gray-100 dark:bg-gray-700 px-2 py-1 rounded text-xs">./.git/hooks/pre-push</code>
                  </p>
                </div>
              </div>
            </div>
          </div>

          {/* Info Panel */}
          <div className="space-y-6">
            {/* Hooks Status */}
            <div className="bg-white dark:bg-gray-800 rounded-xl shadow-sm border border-gray-200 dark:border-gray-700 p-6">
              <h2 className="text-lg font-bold text-gray-900 dark:text-white mb-4">Available Hooks</h2>
              <div className="space-y-3">
                <div className="flex items-start gap-3">
                  <CheckCircle className="w-5 h-5 text-green-500 mt-0.5" />
                  <div>
                    <h3 className="font-semibold text-gray-900 dark:text-white text-sm">Pre-push</h3>
                    <p className="text-xs text-gray-600 dark:text-gray-400">Blocks pushes with secrets</p>
                  </div>
                </div>
                <div className="flex items-start gap-3">
                  <CheckCircle className="w-5 h-5 text-green-500 mt-0.5" />
                  <div>
                    <h3 className="font-semibold text-gray-900 dark:text-white text-sm">Pre-commit</h3>
                    <p className="text-xs text-gray-600 dark:text-gray-400">Scans before committing</p>
                  </div>
                </div>
                <div className="flex items-start gap-3">
                  <CheckCircle className="w-5 h-5 text-green-500 mt-0.5" />
                  <div>
                    <h3 className="font-semibold text-gray-900 dark:text-white text-sm">Commit-msg</h3>
                    <p className="text-xs text-gray-600 dark:text-gray-400">Validates messages</p>
                  </div>
                </div>
              </div>
            </div>

            {/* Quick Links */}
            <div className="bg-white dark:bg-gray-800 rounded-xl shadow-sm border border-gray-200 dark:border-gray-700 p-6">
              <h2 className="text-lg font-bold text-gray-900 dark:text-white mb-4">Quick Links</h2>
              <div className="space-y-2">
                <Link
                  href="/help"
                  className="block px-3 py-2 text-sm text-blue-600 dark:text-blue-400 hover:bg-blue-50 dark:hover:bg-blue-900/20 rounded-lg transition-colors"
                >
                  → AI Help Assistant
                </Link>
                <a
                  href="/PRE_PUSH_SECURITY.md"
                  className="block px-3 py-2 text-sm text-blue-600 dark:text-blue-400 hover:bg-blue-50 dark:hover:bg-blue-900/20 rounded-lg transition-colors"
                >
                  → Pre-push Security Guide
                </a>
                <a
                  href="/CLI_GUIDE.md"
                  className="block px-3 py-2 text-sm text-blue-600 dark:text-blue-400 hover:bg-blue-50 dark:hover:bg-blue-900/20 rounded-lg transition-colors"
                >
                  → CLI Command Reference
                </a>
                <a
                  href="/HELP_SYSTEM.md"
                  className="block px-3 py-2 text-sm text-blue-600 dark:text-blue-400 hover:bg-blue-50 dark:hover:bg-blue-900/20 rounded-lg transition-colors"
                >
                  → Help System Documentation
                </a>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
