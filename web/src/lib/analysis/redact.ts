/**
 * Secret redaction.
 *
 * This runs at four separate boundaries and each one matters independently:
 *
 *   1. before prompt assembly, so no LLM provider ever receives a live credential
 *   2. before logging, including inside catch blocks (a provider error can echo
 *      back part of the request body)
 *   3. before rendering, because a review is often screen-shared or pasted
 *   4. before persistence
 *
 * The goal is not to tell the user a secret exists. It is to make sure that
 * finding a secret does not cause the tool to *spread* it. A scanner that leaks
 * the credential it found is worse than no scanner, because the value was
 * previously in one place and is now in several.
 */

/** Vendor formats, matched first because they are unambiguous. */
const PROVIDER_PATTERNS: Array<{ label: string; re: RegExp }> = [
  { label: 'AWS_ACCESS_KEY_ID', re: /\b(?:AKIA|ASIA|ABIA|ACCA)[0-9A-Z]{16}\b/g },
  { label: 'GITHUB_TOKEN', re: /\bgh[pousr]_[A-Za-z0-9]{36,255}\b/g },
  { label: 'GITHUB_FINE_GRAINED', re: /\bgithub_pat_[A-Za-z0-9_]{22,}\b/g },
  { label: 'OPENAI_KEY', re: /\bsk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{20,}\b/g },
  { label: 'ANTHROPIC_KEY', re: /\bsk-ant-[A-Za-z0-9_-]{20,}\b/g },
  { label: 'GOOGLE_API_KEY', re: /\bAIza[0-9A-Za-z_-]{35}\b/g },
  { label: 'GROQ_KEY', re: /\bgsk_[A-Za-z0-9]{40,}\b/g },
  { label: 'SLACK_TOKEN', re: /\bxox[baprs]-[A-Za-z0-9-]{10,}\b/g },
  { label: 'STRIPE_KEY', re: /\b(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{20,}\b/g },
  { label: 'SENDGRID_KEY', re: /\bSG\.[A-Za-z0-9_-]{22}\.[A-Za-z0-9_-]{43}\b/g },
  { label: 'TWILIO_SID', re: /\bAC[0-9a-fA-F]{32}\b/g },
  { label: 'NPM_TOKEN', re: /\bnpm_[A-Za-z0-9]{36}\b/g },
  { label: 'SUPABASE_KEY', re: /\bsb_(?:secret|publishable)_[A-Za-z0-9_-]{20,}\b/g },
  { label: 'PRIVATE_KEY', re: /-----BEGIN[A-Z ]*PRIVATE KEY-----[\s\S]*?-----END[A-Z ]*PRIVATE KEY-----/g },
  { label: 'JWT', re: /\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b/g },
  { label: 'CONNECTION_STRING', re: /\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis|amqp):\/\/[^\s"'`<>]{0,64}:[^\s"'`<>@]{3,}@[^\s"'`<>]+/g },
];

/**
 * `key = "value"` where the key name looks sensitive.
 *
 * Note the backreference on the quote: without it, an unterminated string would
 * swallow the rest of the line and redact far more than the value.
 */
const ASSIGNMENT =
  /\b([A-Za-z0-9_.-]{0,40}(?:password|passwd|secret|token|api[_-]?key|apikey|access[_-]?key|private[_-]?key|credential|auth[_-]?key)[A-Za-z0-9_.-]{0,40})(\s*[:=]{1,2}\s*)(["'`])([^"'`\n]{4,200})\3/gi;

/**
 * Values that are obviously placeholders.
 *
 * Redacting these makes reports unreadable for zero security gain: nobody's
 * production system is protected by the string "changeme".
 */
const SAFE_VALUES = new Set(
  [
    'changeme', 'change_me', 'change-me', 'placeholder', 'example', 'test', 'dummy',
    'password', 'passwd', 'secret', 'token', 'none', 'null', 'nil', 'undefined',
    'todo', 'fixme', 'xxx', 'yourpassword', 'your_password', 'your-password',
    'redacted', 'sanitized', 'sanitised', 'hidden', 'removed', 'foo', 'bar', 'baz',
    'localhost', 'admin', 'root', 'user', 'guest', 'string', 'value', 'true', 'false',
  ].map((s) => s.toLowerCase()),
);

const PLACEHOLDER_SHAPE =
  /^(?:\$\{?[A-Za-z_][A-Za-z0-9_]*\}?|\{\{.*\}\}|<[^>]*>|process\.env\.|os\.environ|your[_-]?|xxx+|\*+|\.\.\.|…)/i;

export function isPlaceholder(value: string): boolean {
  const v = value.trim();
  if (v.length < 4) return true;
  if (SAFE_VALUES.has(v.toLowerCase())) return true;
  if (PLACEHOLDER_SHAPE.test(v)) return true;
  // A value with no variety is not a credential.
  if (new Set(v).size <= 2) return true;
  return false;
}

/** Redact every credential-shaped substring. Safe to call on any text. */
export function redact(text: string): string {
  if (!text) return '';
  let out = text;

  for (const { label, re } of PROVIDER_PATTERNS) {
    out = out.replace(re, `***REDACTED:${label}***`);
  }

  out = out.replace(ASSIGNMENT, (match, key: string, sep: string, quote: string, value: string) => {
    if (isPlaceholder(value)) return match;
    return `${key}${sep}${quote}***REDACTED***${quote}`;
  });

  return out;
}

/**
 * Non-reversible identifier for a secret.
 *
 * Lets the system say "this is the same credential as before" and group repeats
 * without ever storing the value. Uses Web Crypto so it works on the Edge runtime
 * as well as Node.
 */
export async function fingerprint(value: string): Promise<string> {
  const data = new TextEncoder().encode(value);
  const digest = await crypto.subtle.digest('SHA-256', data);
  return [...new Uint8Array(digest)]
    .map((b) => b.toString(16).padStart(2, '0'))
    .join('')
    .slice(0, 16);
}

/** A short, non-recoverable hint so a human can tell two findings apart. */
export function preview(value: string): string {
  const v = value.trim();
  if (v.length <= 8) return '*'.repeat(v.length);
  return `${v.slice(0, 4)}…${'*'.repeat(6)}`;
}

/** Shannon entropy in bits per character. High entropy suggests a real key. */
export function entropy(value: string): number {
  if (!value) return 0;
  const freq = new Map<string, number>();
  for (const ch of value) freq.set(ch, (freq.get(ch) ?? 0) + 1);
  let bits = 0;
  for (const count of freq.values()) {
    const p = count / value.length;
    bits -= p * Math.log2(p);
  }
  return bits;
}
