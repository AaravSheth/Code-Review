/**
 * Webhook secret derivation and site-URL resolution.
 *
 * The first version demanded a hand-set GITHUB_WEBHOOK_SECRET and
 * NEXT_PUBLIC_SITE_URL, so enabling automatic review returned
 * "Webhooks are not configured on the server" until someone edited the
 * deployment and redeployed. That is a bad default: everything needed is
 * already available.
 *
 *   - The secret is derived per user with HMAC-SHA256 over a server-side key
 *     that always exists (the service role key). Deriving rather than sharing
 *     one global secret also means a leak in one repository's hook cannot be
 *     used to forge deliveries for another user.
 *   - The site URL comes from the platform's own environment variables, which
 *     Vercel injects automatically.
 *
 * An explicit GITHUB_WEBHOOK_SECRET is still honoured if set, for anyone who
 * prefers to manage it themselves.
 */

const DERIVATION_LABEL = 'codesentinel-webhook-v1:'

function serverKey(): string | null {
  return (
    process.env.GITHUB_WEBHOOK_SECRET ||
    process.env.SUPABASE_SERVICE_ROLE_KEY ||
    null
  )
}

/** True when automatic review can be configured at all. */
export function webhooksAvailable(): boolean {
  return serverKey() !== null
}

/**
 * Per-user webhook secret. Deterministic, so it can be recomputed on delivery
 * without storing anything, and distinct per user.
 */
export async function deriveWebhookSecret(userId: string): Promise<string | null> {
  const base = serverKey()
  if (!base) return null

  const key = await crypto.subtle.importKey(
    'raw',
    new TextEncoder().encode(base),
    { name: 'HMAC', hash: 'SHA-256' },
    false,
    ['sign']
  )
  const mac = await crypto.subtle.sign(
    'HMAC',
    key,
    new TextEncoder().encode(DERIVATION_LABEL + userId)
  )

  return Array.from(new Uint8Array(mac))
    .map((b) => b.toString(16).padStart(2, '0'))
    .join('')
}

/**
 * This deployment's public origin.
 *
 * Order matters: an explicitly configured value wins, then the platform's
 * production host, then the current deployment host, and only then the
 * request's own forwarded host. The forwarded header is last because it is
 * caller-controlled; here it only ever shapes a URL we hand to GitHub for our
 * own endpoint, but the safe sources are still preferred.
 */
export function resolveSiteUrl(request?: Request): string | null {
  const explicit = process.env.NEXT_PUBLIC_SITE_URL
  if (explicit) return explicit.replace(/\/+$/, '')

  const platform =
    process.env.VERCEL_PROJECT_PRODUCTION_URL || process.env.VERCEL_URL
  if (platform) return `https://${platform.replace(/^https?:\/\//, '').replace(/\/+$/, '')}`

  if (request) {
    const forwardedHost = request.headers.get('x-forwarded-host')
    const proto = request.headers.get('x-forwarded-proto') ?? 'https'
    if (forwardedHost) return `${proto}://${forwardedHost}`
    try {
      return new URL(request.url).origin
    } catch {
      /* fall through */
    }
  }

  return null
}

/** The endpoint GitHub should deliver to, including the account discriminator. */
export function webhookEndpoint(siteUrl: string, userId: string): string {
  // The user id is not a secret; authenticity comes from the HMAC signature.
  // It is present so delivery can recompute the right per-user secret.
  return `${siteUrl}/api/webhooks/github?u=${encodeURIComponent(userId)}`
}

/** Timing-safe hex comparison. */
export function safeEqual(a: string, b: string): boolean {
  if (a.length !== b.length) return false
  let diff = 0
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i)
  return diff === 0
}

/** Verify GitHub's X-Hub-Signature-256 against a secret. */
export async function verifySignature(
  secret: string,
  body: string,
  header: string | null
): Promise<boolean> {
  if (!header?.startsWith('sha256=')) return false

  const key = await crypto.subtle.importKey(
    'raw',
    new TextEncoder().encode(secret),
    { name: 'HMAC', hash: 'SHA-256' },
    false,
    ['sign']
  )
  const mac = await crypto.subtle.sign('HMAC', key, new TextEncoder().encode(body))
  const expected =
    'sha256=' +
    Array.from(new Uint8Array(mac))
      .map((b) => b.toString(16).padStart(2, '0'))
      .join('')

  return safeEqual(expected, header)
}
