/**
 * Next.js configuration.
 *
 * The security headers here are the browser-side half of the threat model. The
 * important one is the CSP: this app renders file paths and code excerpts that
 * came from a stranger's repository, so a filename like
 * `<img src=x onerror=fetch('//evil')>` is an expected input, not a hypothetical.
 * React escapes text by default, but the CSP is what makes a mistake non-fatal.
 *
 * `unsafe-inline` for styles is required by Tailwind's runtime-injected styles.
 * Inline *style* cannot execute script, so it is a far weaker concession than the
 * script-src equivalent would be.
 */

const isDev = process.env.NODE_ENV === 'development';

const supabaseOrigin = (() => {
  try {
    return new URL(process.env.NEXT_PUBLIC_SUPABASE_URL ?? '').origin;
  } catch {
    return '';
  }
})();

const csp = [
  "default-src 'self'",
  // Next.js needs 'unsafe-inline' for its bootstrap script; in dev it also needs
  // eval for fast refresh. Nothing else is permitted.
  isDev
    ? "script-src 'self' 'unsafe-inline' 'unsafe-eval'"
    : "script-src 'self' 'unsafe-inline'",
  "style-src 'self' 'unsafe-inline'",
  // Google/GitHub avatars only. No arbitrary remote images.
  "img-src 'self' data: blob: https://lh3.googleusercontent.com https://avatars.githubusercontent.com",
  "font-src 'self' data:",
  `connect-src 'self' ${supabaseOrigin} https://api.github.com`.trim(),
  "frame-ancestors 'none'",
  "form-action 'self'",
  "base-uri 'none'",
  "object-src 'none'",
  'upgrade-insecure-requests',
].join('; ');

/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  poweredByHeader: false,
  productionBrowserSourceMaps: false,

  async headers() {
    return [
      {
        source: '/(.*)',
        headers: [
          { key: 'Content-Security-Policy', value: csp },
          { key: 'X-Content-Type-Options', value: 'nosniff' },
          { key: 'X-Frame-Options', value: 'DENY' },
          { key: 'Referrer-Policy', value: 'strict-origin-when-cross-origin' },
          { key: 'Cross-Origin-Opener-Policy', value: 'same-origin' },
          {
            key: 'Permissions-Policy',
            value: 'geolocation=(), microphone=(), camera=(), payment=(), usb=()',
          },
          {
            key: 'Strict-Transport-Security',
            value: 'max-age=31536000; includeSubDomains',
          },
        ],
      },
      {
        // Review data is sensitive and user-scoped. Never let a proxy or the
        // browser disk cache hold it.
        source: '/api/(.*)',
        headers: [
          { key: 'Cache-Control', value: 'no-store, no-cache, must-revalidate, private' },
        ],
      },
    ];
  },
};

export default nextConfig;
