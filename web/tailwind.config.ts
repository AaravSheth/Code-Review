import type { Config } from 'tailwindcss';

/**
 * Colours are driven by the CSS variables in globals.css so the palette has a
 * single source of truth. `<alpha-value>` lets Tailwind opacity modifiers
 * (e.g. `bg-surface/60`) work against the variable-backed colours.
 */
const config: Config = {
  content: ['./src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        canvas: 'rgb(var(--canvas) / <alpha-value>)',
        surface: 'rgb(var(--surface) / <alpha-value>)',
        elevated: 'rgb(var(--elevated) / <alpha-value>)',
        raised: 'rgb(var(--raised) / <alpha-value>)',

        line: 'rgb(var(--border) / <alpha-value>)',
        'line-soft': 'rgb(var(--border-soft) / <alpha-value>)',
        'line-strong': 'rgb(var(--border-strong) / <alpha-value>)',

        ink: 'rgb(var(--text) / <alpha-value>)',
        'ink-dim': 'rgb(var(--text-dim) / <alpha-value>)',
        'ink-faint': 'rgb(var(--text-faint) / <alpha-value>)',

        brand: {
          DEFAULT: 'rgb(var(--brand) / <alpha-value>)',
          dark: 'rgb(var(--brand-dark) / <alpha-value>)',
        },

        // Severity scale. These are fixed hexes on purpose: they are semantic
        // signals, not theme decoration, and must stay stable.
        critical: '#f87171',
        high: '#fb923c',
        medium: '#fbbf24',
        low: '#60a5fa',
        info: '#94a3b8',
        ok: '#34d399',
      },
      fontFamily: {
        sans: [
          'Inter',
          '-apple-system',
          'BlinkMacSystemFont',
          'Segoe UI',
          'Roboto',
          'Helvetica Neue',
          'Arial',
          'sans-serif',
        ],
        mono: [
          'ui-monospace',
          'SFMono-Regular',
          'SF Mono',
          'JetBrains Mono',
          'Menlo',
          'Consolas',
          'monospace',
        ],
      },
      fontSize: {
        '2xs': ['0.6875rem', { lineHeight: '1rem' }],
      },
      borderRadius: {
        xl: '14px',
        '2xl': '18px',
      },
      boxShadow: {
        soft: '0 1px 2px rgb(0 0 0 / 0.3), 0 8px 24px -12px rgb(0 0 0 / 0.5)',
        lift: '0 2px 4px rgb(0 0 0 / 0.35), 0 16px 40px -16px rgb(0 0 0 / 0.6)',
        glow: '0 0 0 1px rgb(var(--brand) / 0.35), 0 8px 32px -8px rgb(var(--brand) / 0.3)',
      },
      maxWidth: {
        content: '80rem',
      },
    },
  },
  plugins: [],
};

export default config;
