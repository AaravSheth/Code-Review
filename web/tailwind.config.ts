import type { Config } from 'tailwindcss';

const config: Config = {
  content: ['./src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        bg: '#0a0d13',
        surface: '#111621',
        surface2: '#161c29',
        surface3: '#1c2333',
        line: '#232b3d',
        lineSoft: '#1a2130',
        ink: '#e8edf7',
        ink2: '#9aa6bd',
        ink3: '#6b7689',
        accent: '#5b8cff',
        ok: '#3ddc84',
        warn: '#f5c451',
        critical: '#ff5d5d',
        high: '#ff8a5b',
        medium: '#f5c451',
        low: '#5b8cff',
        info: '#6b7689',
      },
      fontFamily: {
        sans: [
          '-apple-system',
          'BlinkMacSystemFont',
          'Segoe UI',
          'Inter',
          'Roboto',
          'Helvetica Neue',
          'Arial',
          'sans-serif',
        ],
        mono: ['ui-monospace', 'SFMono-Regular', 'SF Mono', 'Menlo', 'Consolas', 'monospace'],
      },
      borderRadius: { xl: '12px' },
      keyframes: {
        spin: { to: { transform: 'rotate(360deg)' } },
        rise: { from: { opacity: '0', transform: 'translateY(6px)' } },
      },
      animation: { rise: 'rise .2s ease' },
    },
  },
  plugins: [],
};

export default config;
