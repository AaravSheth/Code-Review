import type { Metadata, Viewport } from 'next'
import { Inter } from 'next/font/google'
import './globals.css'
import { ToastProvider } from '@/components/ui'
import { HelpButton } from '@/components/HelpButton'

const inter = Inter({
  subsets: ['latin'],
  display: 'swap',
  variable: '--font-inter',
})

export const metadata: Metadata = {
  title: {
    default: 'CodeSentinel — AI code review for GitHub',
    template: '%s · CodeSentinel',
  },
  description:
    'Security-first AI code review for GitHub repositories and pull requests. Finds hardcoded secrets, injection flaws and insecure patterns, then explains how to fix them.',
  applicationName: 'CodeSentinel',
}

export const viewport: Viewport = {
  themeColor: '#08090c',
  width: 'device-width',
  initialScale: 1,
}

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={inter.variable}>
      <body className="font-sans antialiased">
        <ToastProvider>
          {children}
          <HelpButton />
        </ToastProvider>
      </body>
    </html>
  )
}
