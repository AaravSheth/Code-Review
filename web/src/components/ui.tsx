'use client'

/**
 * Shared primitives. Every page composes from here so spacing, radii, focus
 * rings and severity colours stay consistent instead of being re-invented per
 * page with ad-hoc utility strings.
 */

import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import type { ReactNode } from 'react'

export function cx(...parts: Array<string | false | null | undefined>) {
  return parts.filter(Boolean).join(' ')
}

/* ========================================================================== */
/* Button                                                                      */
/* ========================================================================== */

type ButtonProps = {
  variant?: 'primary' | 'secondary' | 'ghost' | 'danger'
  size?: 'sm' | 'md' | 'lg'
  loading?: boolean
  icon?: ReactNode
  children?: ReactNode
} & Omit<React.ButtonHTMLAttributes<HTMLButtonElement>, 'children'>

export function Button({
  variant = 'primary',
  size = 'md',
  loading = false,
  icon,
  children,
  className,
  disabled,
  ...rest
}: ButtonProps) {
  const variants = {
    primary:
      'bg-brand text-canvas font-semibold hover:bg-brand/90 active:bg-brand-dark disabled:bg-brand/40',
    secondary:
      'bg-elevated text-ink border border-line hover:border-line-strong hover:bg-raised',
    ghost: 'text-ink-dim hover:text-ink hover:bg-elevated',
    danger:
      'bg-critical/10 text-critical border border-critical/30 hover:bg-critical/20',
  }
  const sizes = {
    sm: 'h-8 px-3 text-xs gap-1.5',
    md: 'h-10 px-4 text-sm gap-2',
    lg: 'h-12 px-6 text-sm gap-2',
  }

  return (
    <button
      className={cx(
        'inline-flex items-center justify-center rounded-lg transition-colors',
        'disabled:cursor-not-allowed disabled:opacity-60',
        variants[variant],
        sizes[size],
        className
      )}
      disabled={disabled || loading}
      {...rest}
    >
      {loading ? <Spinner size={size === 'sm' ? 12 : 14} /> : icon}
      {children}
    </button>
  )
}

/* ========================================================================== */
/* Spinner                                                                     */
/* ========================================================================== */

export function Spinner({ size = 16, className }: { size?: number; className?: string }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      className={cx('animate-spin', className)}
      aria-hidden="true"
    >
      <circle cx="12" cy="12" r="9" stroke="currentColor" strokeOpacity="0.25" strokeWidth="3" />
      <path
        d="M21 12a9 9 0 0 0-9-9"
        stroke="currentColor"
        strokeWidth="3"
        strokeLinecap="round"
      />
    </svg>
  )
}

/* ========================================================================== */
/* Card                                                                       */
/* ========================================================================== */

export function Card({
  children,
  className,
  interactive = false,
}: {
  children: ReactNode
  className?: string
  interactive?: boolean
}) {
  return (
    <div className={cx('panel', interactive && 'panel-hover', className)}>{children}</div>
  )
}

export function CardHeader({
  title,
  subtitle,
  action,
}: {
  title: ReactNode
  subtitle?: ReactNode
  action?: ReactNode
}) {
  return (
    <div className="flex items-start justify-between gap-4 border-b border-line px-5 py-4">
      <div className="min-w-0">
        <h2 className="text-sm font-semibold text-ink">{title}</h2>
        {subtitle && <p className="mt-0.5 text-xs text-ink-faint">{subtitle}</p>}
      </div>
      {action}
    </div>
  )
}

/* ========================================================================== */
/* Severity + status badges                                                    */
/* ========================================================================== */

export type Severity = 'critical' | 'high' | 'medium' | 'low' | 'info'

const SEVERITY_STYLE: Record<Severity, string> = {
  critical: 'bg-critical/12 text-critical border-critical/25',
  high: 'bg-high/12 text-high border-high/25',
  medium: 'bg-medium/12 text-medium border-medium/25',
  low: 'bg-low/12 text-low border-low/25',
  info: 'bg-info/12 text-info border-info/25',
}

export function SeverityBadge({ severity, count }: { severity: Severity; count?: number }) {
  return (
    <span
      className={cx(
        'inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-2xs font-semibold uppercase tracking-wide',
        SEVERITY_STYLE[severity]
      )}
    >
      <span className="h-1.5 w-1.5 rounded-full bg-current" />
      {severity}
      {count !== undefined && <span className="nums opacity-70">{count}</span>}
    </span>
  )
}

const STATUS_STYLE: Record<string, string> = {
  completed: 'bg-ok/12 text-ok border-ok/25',
  running: 'bg-brand/12 text-brand border-brand/25',
  queued: 'bg-medium/12 text-medium border-medium/25',
  failed: 'bg-critical/12 text-critical border-critical/25',
  approved: 'bg-ok/12 text-ok border-ok/25',
  pending: 'bg-medium/12 text-medium border-medium/25',
  suspended: 'bg-critical/12 text-critical border-critical/25',
  open: 'bg-high/12 text-high border-high/25',
  resolved: 'bg-ok/12 text-ok border-ok/25',
  false_positive: 'bg-info/12 text-info border-info/25',
  ignored: 'bg-info/12 text-info border-info/25',
}

export function StatusBadge({ status }: { status: string }) {
  const live = status === 'running' || status === 'queued'
  return (
    <span
      className={cx(
        'inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-2xs font-semibold uppercase tracking-wide',
        STATUS_STYLE[status] ?? 'bg-elevated text-ink-dim border-line'
      )}
    >
      <span className={cx('h-1.5 w-1.5 rounded-full bg-current', live && 'animate-pulse')} />
      {status.replace('_', ' ')}
    </span>
  )
}

/* ========================================================================== */
/* Grade pill — single glanceable verdict for a scan                           */
/* ========================================================================== */

export function GradePill({ grade, size = 'md' }: { grade: string; size?: 'sm' | 'md' | 'lg' }) {
  const tone =
    grade === 'A' || grade === 'B'
      ? 'text-ok border-ok/30 bg-ok/10'
      : grade === 'C'
        ? 'text-medium border-medium/30 bg-medium/10'
        : grade === 'D'
          ? 'text-high border-high/30 bg-high/10'
          : 'text-critical border-critical/30 bg-critical/10'
  const dims = { sm: 'h-7 w-7 text-xs', md: 'h-10 w-10 text-base', lg: 'h-14 w-14 text-2xl' }
  return (
    <span
      className={cx(
        'inline-flex items-center justify-center rounded-xl border font-bold',
        tone,
        dims[size]
      )}
    >
      {grade}
    </span>
  )
}

/* ========================================================================== */
/* Stat tile                                                                   */
/* ========================================================================== */

export function Stat({
  label,
  value,
  hint,
  tone = 'default',
  icon,
}: {
  label: string
  value: ReactNode
  hint?: ReactNode
  tone?: 'default' | 'critical' | 'high' | 'ok' | 'brand'
  icon?: ReactNode
}) {
  const tones = {
    default: 'text-ink',
    critical: 'text-critical',
    high: 'text-high',
    ok: 'text-ok',
    brand: 'text-brand',
  }
  return (
    <Card interactive className="p-5">
      <div className="flex items-start justify-between gap-3">
        <p className="text-xs font-medium uppercase tracking-wide text-ink-faint">{label}</p>
        {icon && <span className="text-ink-faint">{icon}</span>}
      </div>
      <p className={cx('nums mt-3 text-3xl font-semibold tracking-tight', tones[tone])}>
        {value}
      </p>
      {hint && <p className="mt-1 text-xs text-ink-faint">{hint}</p>}
    </Card>
  )
}

/* ========================================================================== */
/* Empty state                                                                 */
/* ========================================================================== */

export function EmptyState({
  icon,
  title,
  description,
  action,
}: {
  icon?: ReactNode
  title: string
  description?: string
  action?: ReactNode
}) {
  return (
    <div className="flex flex-col items-center justify-center px-6 py-16 text-center">
      {icon && (
        <div className="mb-4 flex h-12 w-12 items-center justify-center rounded-xl border border-line bg-elevated text-ink-faint">
          {icon}
        </div>
      )}
      <h3 className="text-sm font-semibold text-ink">{title}</h3>
      {description && (
        <p className="mt-1.5 max-w-sm text-sm text-ink-faint text-pretty">{description}</p>
      )}
      {action && <div className="mt-5">{action}</div>}
    </div>
  )
}

/* ========================================================================== */
/* Modal                                                                       */
/* ========================================================================== */

export function Modal({
  open,
  onClose,
  title,
  description,
  children,
  width = 'md',
}: {
  open: boolean
  onClose: () => void
  title: string
  description?: string
  children: ReactNode
  width?: 'sm' | 'md' | 'lg'
}) {
  // Escape to dismiss, and lock background scroll while open.
  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    document.addEventListener('keydown', onKey)
    const prev = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      document.removeEventListener('keydown', onKey)
      document.body.style.overflow = prev
    }
  }, [open, onClose])

  if (!open) return null

  const widths = { sm: 'max-w-sm', md: 'max-w-lg', lg: 'max-w-2xl' }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
      <div
        className="absolute inset-0 bg-canvas/80 backdrop-blur-sm"
        onClick={onClose}
        aria-hidden="true"
      />
      <div
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className={cx(
          'animate-rise relative w-full rounded-2xl border border-line bg-surface shadow-lift',
          widths[width]
        )}
      >
        <div className="flex items-start justify-between gap-4 border-b border-line px-6 py-5">
          <div>
            <h2 className="text-base font-semibold text-ink">{title}</h2>
            {description && <p className="mt-1 text-sm text-ink-faint">{description}</p>}
          </div>
          <button
            onClick={onClose}
            className="rounded-lg p-1.5 text-ink-faint transition-colors hover:bg-elevated hover:text-ink"
            aria-label="Close dialog"
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
              <path d="M18 6 6 18M6 6l12 12" strokeLinecap="round" />
            </svg>
          </button>
        </div>
        <div className="px-6 py-5">{children}</div>
      </div>
    </div>
  )
}

/* ========================================================================== */
/* Inputs                                                                      */
/* ========================================================================== */

export function Field({
  label,
  hint,
  error,
  children,
}: {
  label: string
  hint?: string
  error?: string
  children: ReactNode
}) {
  return (
    <label className="block">
      <span className="mb-1.5 block text-xs font-medium text-ink-dim">{label}</span>
      {children}
      {error ? (
        <span className="mt-1.5 block text-xs text-critical">{error}</span>
      ) : (
        hint && <span className="mt-1.5 block text-xs text-ink-faint">{hint}</span>
      )}
    </label>
  )
}

export const inputClass =
  'w-full rounded-lg border border-line bg-canvas px-3 py-2.5 text-sm text-ink placeholder:text-ink-faint transition-colors hover:border-line-strong focus:border-brand focus:outline-none'

export function Input(props: React.InputHTMLAttributes<HTMLInputElement>) {
  return <input {...props} className={cx(inputClass, props.className)} />
}

export function Select(props: React.SelectHTMLAttributes<HTMLSelectElement>) {
  return <select {...props} className={cx(inputClass, 'cursor-pointer', props.className)} />
}

/* ========================================================================== */
/* Skeleton                                                                    */
/* ========================================================================== */

export function Skeleton({ className }: { className?: string }) {
  return <div className={cx('skeleton rounded-lg', className)} />
}

/* ========================================================================== */
/* CodeBlock — copyable command snippet                                        */
/* ========================================================================== */

/**
 * Shell snippet with a copy button.
 *
 * Commands were previously plain <pre>, so users hand-retyped them and hit
 * avoidable errors. `navigator.clipboard` needs a secure context, so there is a
 * textarea fallback for plain HTTP or older browsers.
 */
export function CodeBlock({
  code,
  label,
  className,
}: {
  code: string
  label?: string
  className?: string
}) {
  const [copied, setCopied] = useState(false)

  const copy = async () => {
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(code)
      } else {
        const ta = document.createElement('textarea')
        ta.value = code
        ta.style.position = 'fixed'
        ta.style.opacity = '0'
        document.body.appendChild(ta)
        ta.select()
        document.execCommand('copy')
        document.body.removeChild(ta)
      }
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    } catch {
      setCopied(false)
    }
  }

  return (
    <div className={cx('group relative', className)}>
      {label && (
        <p className="mb-1.5 text-2xs font-semibold uppercase tracking-wide text-ink-faint">
          {label}
        </p>
      )}
      <pre className="overflow-x-auto rounded-lg border border-line bg-canvas p-3 pr-12 font-mono text-xs leading-relaxed text-ink-dim">
        {code}
      </pre>
      <button
        onClick={copy}
        aria-label={copied ? 'Copied' : 'Copy to clipboard'}
        className={cx(
          'absolute right-2 flex h-7 items-center gap-1.5 rounded-md border px-2 text-2xs font-medium transition-colors',
          label ? 'top-7' : 'top-2',
          copied
            ? 'border-ok/40 bg-ok/10 text-ok'
            : 'border-line bg-elevated text-ink-faint hover:border-line-strong hover:text-ink'
        )}
      >
        {copied ? (
          <>
            <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="3">
              <path d="M20 6 9 17l-5-5" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
            Copied
          </>
        ) : (
          <>
            <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
              <rect x="9" y="9" width="11" height="11" rx="2" />
              <path d="M5 15V5a2 2 0 0 1 2-2h8" strokeLinecap="round" />
            </svg>
            Copy
          </>
        )}
      </button>
    </div>
  )
}

/* ========================================================================== */
/* Toasts — replaces alert() so failures explain themselves in-place            */
/* ========================================================================== */

type Toast = { id: number; tone: 'ok' | 'error' | 'info'; title: string; message?: string }

const ToastCtx = createContext<{
  push: (t: Omit<Toast, 'id'>) => void
}>({ push: () => {} })

export function useToast() {
  return useContext(ToastCtx)
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([])

  const push = useCallback((t: Omit<Toast, 'id'>) => {
    const id = Date.now() + Math.random()
    setToasts((prev) => [...prev, { ...t, id }])
    setTimeout(() => setToasts((prev) => prev.filter((x) => x.id !== id)), 6000)
  }, [])

  const tones = {
    ok: 'border-ok/30 text-ok',
    error: 'border-critical/30 text-critical',
    info: 'border-brand/30 text-brand',
  }

  return (
    <ToastCtx.Provider value={{ push }}>
      {children}
      <div
        className="pointer-events-none fixed bottom-4 right-4 z-[60] flex w-full max-w-sm flex-col gap-2"
        role="status"
        aria-live="polite"
      >
        {toasts.map((t) => (
          <div
            key={t.id}
            className={cx(
              'animate-rise pointer-events-auto rounded-xl border bg-surface/95 p-4 shadow-lift backdrop-blur',
              tones[t.tone]
            )}
          >
            <p className="text-sm font-semibold">{t.title}</p>
            {t.message && (
              <p className="mt-1 text-xs text-ink-dim text-pretty">{t.message}</p>
            )}
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  )
}
