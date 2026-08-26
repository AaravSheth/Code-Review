import { beforeEach, describe, expect, it } from 'vitest'
import {
  deriveWebhookSecret,
  resolveSiteUrl,
  safeEqual,
  verifySignature,
  webhookEndpoint,
  webhooksAvailable,
} from './webhook'

/**
 * Enabling automatic review used to fail with "Webhooks are not configured on
 * the server" until someone hand-set two env vars and redeployed. These pin the
 * self-configuring behaviour, and the security properties it must keep.
 */

const FAKE_SERVICE_KEY = 'test-service-role-key-not-a-real-credential'

beforeEach(() => {
  delete process.env.GITHUB_WEBHOOK_SECRET
  delete process.env.NEXT_PUBLIC_SITE_URL
  delete process.env.VERCEL_PROJECT_PRODUCTION_URL
  delete process.env.VERCEL_URL
  process.env.SUPABASE_SERVICE_ROLE_KEY = FAKE_SERVICE_KEY
})

describe('deriveWebhookSecret', () => {
  it('works with no manual webhook secret configured', async () => {
    expect(webhooksAvailable()).toBe(true)
    const secret = await deriveWebhookSecret('user-a')
    expect(secret).toMatch(/^[0-9a-f]{64}$/)
  })

  it('is deterministic, so delivery can recompute it without storage', async () => {
    const a = await deriveWebhookSecret('user-a')
    const b = await deriveWebhookSecret('user-a')
    expect(a).toBe(b)
  })

  it('differs per user, so one leaked hook cannot forge another account', async () => {
    const a = await deriveWebhookSecret('user-a')
    const b = await deriveWebhookSecret('user-b')
    expect(a).not.toBe(b)
  })

  it('is unavailable when the server has no key at all', async () => {
    delete process.env.SUPABASE_SERVICE_ROLE_KEY
    expect(webhooksAvailable()).toBe(false)
    expect(await deriveWebhookSecret('user-a')).toBeNull()
  })

  it('honours an explicit secret when an operator sets one', async () => {
    const derived = await deriveWebhookSecret('user-a')
    process.env.GITHUB_WEBHOOK_SECRET = 'operator-chosen-secret'
    expect(await deriveWebhookSecret('user-a')).not.toBe(derived)
  })

  it('never returns the underlying key itself', async () => {
    const secret = await deriveWebhookSecret('user-a')
    expect(secret).not.toContain(FAKE_SERVICE_KEY)
  })
})

describe('verifySignature', () => {
  const body = '{"action":"opened","number":7}'

  async function sign(secret: string, payload: string) {
    const key = await crypto.subtle.importKey(
      'raw',
      new TextEncoder().encode(secret),
      { name: 'HMAC', hash: 'SHA-256' },
      false,
      ['sign']
    )
    const mac = await crypto.subtle.sign('HMAC', key, new TextEncoder().encode(payload))
    return (
      'sha256=' +
      Array.from(new Uint8Array(mac))
        .map((b) => b.toString(16).padStart(2, '0'))
        .join('')
    )
  }

  it('accepts a correctly signed delivery', async () => {
    const secret = (await deriveWebhookSecret('user-a'))!
    expect(await verifySignature(secret, body, await sign(secret, body))).toBe(true)
  })

  it('rejects a tampered body', async () => {
    const secret = (await deriveWebhookSecret('user-a'))!
    const header = await sign(secret, body)
    expect(await verifySignature(secret, '{"action":"closed"}', header)).toBe(false)
  })

  it("rejects a delivery signed with another user's secret", async () => {
    const a = (await deriveWebhookSecret('user-a'))!
    const b = (await deriveWebhookSecret('user-b'))!
    expect(await verifySignature(a, body, await sign(b, body))).toBe(false)
  })

  it('rejects missing or malformed signature headers', async () => {
    const secret = (await deriveWebhookSecret('user-a'))!
    expect(await verifySignature(secret, body, null)).toBe(false)
    expect(await verifySignature(secret, body, '')).toBe(false)
    expect(await verifySignature(secret, body, 'sha1=deadbeef')).toBe(false)
    expect(await verifySignature(secret, body, 'deadbeef')).toBe(false)
  })
})

describe('safeEqual', () => {
  it('compares correctly', () => {
    expect(safeEqual('abc', 'abc')).toBe(true)
    expect(safeEqual('abc', 'abd')).toBe(false)
    expect(safeEqual('abc', 'abcd')).toBe(false)
    expect(safeEqual('', '')).toBe(true)
  })
})

describe('resolveSiteUrl', () => {
  it('prefers an explicitly configured URL and strips trailing slashes', () => {
    process.env.NEXT_PUBLIC_SITE_URL = 'https://explicit.example.com/'
    expect(resolveSiteUrl()).toBe('https://explicit.example.com')
  })

  it('falls back to the platform production host with no manual config', () => {
    process.env.VERCEL_PROJECT_PRODUCTION_URL = 'code-review-bdn2.vercel.app'
    expect(resolveSiteUrl()).toBe('https://code-review-bdn2.vercel.app')
  })

  it('falls back to the current deployment host', () => {
    process.env.VERCEL_URL = 'code-review-bdn2-abc123.vercel.app'
    expect(resolveSiteUrl()).toBe('https://code-review-bdn2-abc123.vercel.app')
  })

  it('uses the request origin as a last resort', () => {
    const req = new Request('https://fallback.example.com/api/github/webhook')
    expect(resolveSiteUrl(req)).toBe('https://fallback.example.com')
  })

  it('returns null when nothing identifies the host', () => {
    expect(resolveSiteUrl()).toBeNull()
  })
})

describe('webhookEndpoint', () => {
  it('includes the account discriminator so the secret can be recomputed', () => {
    expect(webhookEndpoint('https://x.example.com', 'user-a')).toBe(
      'https://x.example.com/api/webhooks/github?u=user-a'
    )
  })

  it('encodes ids safely', () => {
    expect(webhookEndpoint('https://x.example.com', 'a/b?c')).toContain('u=a%2Fb%3Fc')
  })
})
