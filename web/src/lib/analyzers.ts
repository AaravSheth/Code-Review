/**
 * Deterministic analysers: secret detection and insecure-pattern matching.
 *
 * These run locally in a few milliseconds and are the reason a scan still
 * returns useful results when the AI provider is rate-limited or unreachable.
 * Every finding is redacted before it leaves this module, so no raw credential
 * is ever persisted or sent to a model.
 */

export type Severity = 'critical' | 'high' | 'medium' | 'low' | 'info'

/**
 * Counts keyed by every severity. Using a fully-keyed Record rather than an
 * index signature keeps increment sites type-safe under
 * noUncheckedIndexedAccess without needing casts.
 */
export type SeverityCounts = Record<Severity, number>

export function zeroCounts(): SeverityCounts {
  return { critical: 0, high: 0, medium: 0, low: 0, info: 0 }
}

export const SEVERITY_RANK: SeverityCounts = {
  critical: 4,
  high: 3,
  medium: 2,
  low: 1,
  info: 0,
}

export type RawFinding = {
  rule_id: string
  title: string
  description: string
  recommendation: string
  severity: Severity
  category: string
  file_path: string
  line_start: number | null
  line_end: number | null
  evidence: string | null
  confidence: number
  cwe: string | null
  source: string
}

/* -------------------------------------------------------------------------- */
/* Redaction                                                                  */
/* -------------------------------------------------------------------------- */

/** Keeps a 4-char prefix so a human can locate the value, hides the rest. */
export function redactSecret(value: string): string {
  const v = value.trim()
  if (v.length <= 8) return '*'.repeat(v.length)
  return `${v.slice(0, 4)}${'*'.repeat(Math.min(24, v.length - 4))}`
}

/**
 * Truncate and redact a source line so it is safe to render and store.
 *
 * Accepts every candidate string to mask, longest first. Masking longest-first
 * matters: if a rule captures both the full match and an inner group, redacting
 * the short one first can leave the longer one partially visible.
 */
export function safeEvidence(line: string, ...secrets: Array<string | undefined>): string {
  let out = line.trim().slice(0, 240)

  const unique = [...new Set(secrets.filter((s): s is string => !!s && s.length >= 4))].sort(
    (a, b) => b.length - a.length
  )

  for (const secret of unique) {
    out = out.split(secret).join(redactSecret(secret))
  }
  return out
}

/** Shannon entropy — separates real keys from placeholders like "changeme". */
function entropy(s: string): number {
  const freq = new Map<string, number>()
  for (const ch of s) freq.set(ch, (freq.get(ch) ?? 0) + 1)
  let h = 0
  for (const n of freq.values()) {
    const p = n / s.length
    h -= p * Math.log2(p)
  }
  return h
}

const PLACEHOLDER_PREFIX =
  /^(x{3,}|y{3,}|\*{3,}|\.{3,}|changeme|placeholder|your[-_]?\w*|example|sample|dummy|test|fake|todo|none|null|undefined|redacted|xxx+|abc123|secret|password|<[^>]+>|\$\{[^}]+\}|process\.env\.|os\.environ)/i

/**
 * Words that appear *anywhere* inside a stub value. Checked unanchored because
 * real-world placeholders keep the vendor prefix, e.g.
 * `sk-your-openai-api-key-here`, which an anchored pattern would miss and
 * report as a live key.
 */
const PLACEHOLDER_ANYWHERE =
  /(your[-_]?(?:api|openai|secret|token|key|app)?|goes[-_]?here|[-_]here$|changeme|change[-_]me|placeholder|replace[-_]?me|example|sample|dummy|insert[-_]?your|my[-_]?secret|todo|xxxx+|\.{3,}|\*{4,})/i

/** True when a value is a stub rather than a live credential. */
export function looksPlaceholder(value: string): boolean {
  const v = value.trim().replace(/^['"`]|['"`]$/g, '')
  if (PLACEHOLDER_PREFIX.test(v)) return true
  if (PLACEHOLDER_ANYWHERE.test(v)) return true
  // Interpolation or an env lookup is correct practice, not a leak.
  if (/\$\{|process\.env|os\.getenv|os\.environ|ENV\[/.test(v)) return true
  // A run of asterisks means it was already redacted.
  if (/\*{4,}/.test(v)) return true
  return false
}

function looksReal(value: string): boolean {
  const v = value.trim().replace(/^['"`]|['"`]$/g, '')
  if (v.length < 12) return false
  if (looksPlaceholder(v)) return false
  return entropy(v) > 3.2
}

/**
 * Template files exist to hold fake values, so a match there is far more likely
 * to be documentation than a leak. Findings in them are downgraded rather than
 * suppressed, because a genuine key committed to `.env.example` is still real.
 */
const TEMPLATE_FILE =
  /(\.example$|\.sample$|\.template$|\.dist$|\.env\.example|\.env\.sample|\.env\.template|(^|\/)(example|sample|template)[^/]*$|README|\.md$)/i

const DOWNGRADE: Record<Severity, Severity> = {
  critical: 'low',
  high: 'low',
  medium: 'low',
  low: 'info',
  info: 'info',
}

/* -------------------------------------------------------------------------- */
/* Secret rules                                                               */
/* -------------------------------------------------------------------------- */

type SecretRule = {
  id: string
  title: string
  re: RegExp
  severity: RawFinding['severity']
  /** Skip the entropy gate for formats that are unambiguous on their own. */
  strong?: boolean
}

const SECRET_RULES: SecretRule[] = [
  // Groups here are deliberately non-capturing: a capturing group that holds
  // only part of the pattern (a prefix, say) would be the thing redacted, which
  // masked "AKIA" and left the key body in plain sight.
  { id: 'secret.aws-access-key', title: 'AWS access key ID', re: /\b(?:AKIA|ASIA)[0-9A-Z]{16}\b/g, severity: 'critical', strong: true },
  { id: 'secret.aws-secret-key', title: 'AWS secret access key', re: /aws_?secret_?access_?key\s*[:=]\s*['"]?([A-Za-z0-9/+=]{40})['"]?/gi, severity: 'critical', strong: true },
  { id: 'secret.private-key', title: 'Private key material', re: /-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY(?: BLOCK)?-----/g, severity: 'critical', strong: true },
  { id: 'secret.github-token', title: 'GitHub token', re: /\b(gh[pousr]_[A-Za-z0-9]{36,})\b/g, severity: 'critical', strong: true },
  { id: 'secret.slack-token', title: 'Slack token', re: /\bxox[abposr]-[A-Za-z0-9-]{10,}\b/g, severity: 'critical', strong: true },
  { id: 'secret.stripe-key', title: 'Stripe secret key', re: /\b(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{20,}\b/g, severity: 'critical', strong: true },
  { id: 'secret.google-api-key', title: 'Google API key', re: /\bAIza[0-9A-Za-z_-]{35}\b/g, severity: 'critical', strong: true },
  { id: 'secret.openai-key', title: 'OpenAI API key', re: /\bsk-(?:proj-)?[A-Za-z0-9_-]{20,}\b/g, severity: 'critical', strong: true },
  { id: 'secret.anthropic-key', title: 'Anthropic API key', re: /\bsk-ant-[A-Za-z0-9_-]{20,}\b/g, severity: 'critical', strong: true },
  { id: 'secret.slack-webhook', title: 'Slack webhook URL', re: /https:\/\/hooks\.slack\.com\/services\/[A-Za-z0-9/]+/g, severity: 'high', strong: true },
  { id: 'secret.jwt', title: 'Hardcoded JWT', re: /\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b/g, severity: 'high', strong: true },
  { id: 'secret.connection-string', title: 'Database URI with inline credentials', re: /\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis|amqp):\/\/[^\s:'"]+:([^\s@'"]{3,})@/gi, severity: 'critical', strong: true },
  { id: 'secret.generic-api-key', title: 'Hardcoded API key', re: /\b(?:api[_-]?key|apikey|access[_-]?token|auth[_-]?token|client[_-]?secret|secret[_-]?key)\s*[:=]\s*['"]([^'"\s]{16,})['"]/gi, severity: 'high' },
  { id: 'secret.hardcoded-password', title: 'Hardcoded password', re: /\b(?:password|passwd|pwd|db[_-]?pass)\s*[:=]\s*['"]([^'"\s]{8,})['"]/gi, severity: 'high' },
]

/* -------------------------------------------------------------------------- */
/* Insecure pattern rules                                                     */
/* -------------------------------------------------------------------------- */

type PatternRule = {
  id: string
  title: string
  re: RegExp
  severity: RawFinding['severity']
  category: string
  cwe: string | null
  description: string
  recommendation: string
  /** Restrict to matching file extensions when the rule is language-specific. */
  ext?: RegExp
  /**
   * Additional patterns that must ALL match the same line.
   *
   * Lets a rule be expressed as a conjunction instead of one unreadable mega
   * regex. The SQL injection rule needs this: a single pattern trying to span
   * the SQL string breaks as soon as the string contains a quote, which
   * `WHERE name = '` always does — so the most classic form of the bug was
   * being missed.
   */
  all?: RegExp[]
}

const PATTERN_RULES: PatternRule[] = [
  {
    id: 'sec.sql-injection',
    title: 'SQL query built by string concatenation',
    // Conjunction: a query call, a SQL verb, and dynamic interpolation on the
    // same line. Expressed as three patterns because a single one cannot span a
    // SQL string that itself contains quotes.
    re: /(?:execute|executemany|executescript|query|raw|prepare)\s*\(/i,
    all: [
      /\b(?:SELECT|INSERT\s+INTO|UPDATE|DELETE\s+FROM|DROP\s+TABLE|UNION\s+SELECT)\b/i,
      /*
       * Interpolation, distinguished from parameter placeholders.
       *
       * `%` only counts when it appears AFTER a closing quote, i.e. as the
       * formatting operator: `"... %s" % owner`. A bare `%s` inside the string
       * followed by a separate argument — `execute("... %s", [name])` — is a
       * correctly parameterised query and must not be reported.
       */
      /(?:\+\s*[A-Za-z_$]|['"]\s*%\s*[A-Za-z_({]|\.format\s*\(|\$\{|f["'`]|\|\|\s*[A-Za-z_$])/,
    ],
    severity: 'critical',
    category: 'security',
    cwe: 'CWE-89',
    description:
      'User-controlled values interpolated into SQL let an attacker change the query structure and read or destroy data.',
    recommendation:
      'Use parameterised queries — pass values as bind parameters rather than concatenating them into the statement.',
  },
  {
    id: 'sec.command-injection',
    title: 'Shell command built from a variable',
    re: /(?:os\.system|subprocess\.(?:call|run|Popen)|exec|execSync|spawnSync)\s*\([^)]*(?:\+|\$\{|%s|f['"])/g,
    severity: 'critical',
    category: 'security',
    cwe: 'CWE-78',
    description:
      'Interpolating input into a shell command allows arbitrary command execution via metacharacters such as ; and |.',
    recommendation:
      'Pass arguments as an array and avoid a shell. In Python use subprocess.run([...]) without shell=True.',
  },
  {
    id: 'sec.shell-true',
    title: 'subprocess called with shell=True',
    re: /shell\s*=\s*True/g,
    severity: 'high',
    category: 'security',
    cwe: 'CWE-78',
    ext: /\.py$/,
    description: 'shell=True routes the command through a shell, making injection possible if any part is dynamic.',
    recommendation: 'Drop shell=True and pass the command as a list of arguments.',
  },
  {
    id: 'sec.eval',
    title: 'Dynamic code evaluation',
    re: /\b(?:eval|new\s+Function)\s*\(|\bexec\s*\(\s*(?!['"])/g,
    severity: 'high',
    category: 'security',
    cwe: 'CWE-95',
    description: 'Evaluating strings as code turns any untrusted input into remote code execution.',
    recommendation: 'Replace with an explicit parser, a lookup table, or JSON.parse for data.',
  },
  {
    id: 'sec.xss-innerhtml',
    title: 'Unsanitised HTML injection',
    re: /(?:\.innerHTML\s*=|dangerouslySetInnerHTML|\.outerHTML\s*=|document\.write\s*\()/g,
    severity: 'high',
    category: 'security',
    cwe: 'CWE-79',
    description: 'Assigning unsanitised markup lets attacker-supplied script run in the victim browser.',
    recommendation: 'Set textContent instead, or sanitise with a library such as DOMPurify first.',
  },
  {
    id: 'sec.weak-hash',
    title: 'Weak hash algorithm',
    re: /\b(?:md5|sha1)\s*\(|createHash\s*\(\s*['"](?:md5|sha1)['"]|hashlib\.(?:md5|sha1)\s*\(/gi,
    severity: 'medium',
    category: 'security',
    cwe: 'CWE-327',
    description: 'MD5 and SHA-1 are collision-prone and unsuitable for signatures or password storage.',
    recommendation: 'Use SHA-256 for integrity, and bcrypt/argon2/scrypt for passwords.',
  },
  {
    id: 'sec.tls-disabled',
    title: 'TLS certificate verification disabled',
    re: /(?:verify\s*=\s*False|rejectUnauthorized\s*:\s*false|NODE_TLS_REJECT_UNAUTHORIZED\s*=\s*['"]?0|InsecureSkipVerify\s*:\s*true)/g,
    severity: 'high',
    category: 'security',
    cwe: 'CWE-295',
    description: 'Skipping certificate validation removes protection against machine-in-the-middle interception.',
    recommendation: 'Enable verification and install the correct CA bundle instead of disabling the check.',
  },
  {
    id: 'sec.cors-wildcard',
    title: 'Permissive CORS configuration',
    re: /Access-Control-Allow-Origin['"]?\s*[:,]\s*['"]\*['"]|origin\s*:\s*['"]\*['"]/g,
    severity: 'medium',
    category: 'security',
    cwe: 'CWE-942',
    description: 'A wildcard origin lets any site call this endpoint with the caller’s ambient credentials.',
    recommendation: 'Return an explicit allow-list of trusted origins.',
  },
  {
    id: 'sec.insecure-random',
    title: 'Non-cryptographic randomness',
    re: /Math\.random\s*\(\s*\)|\brandom\.(?:random|randint|choice)\s*\(/g,
    severity: 'medium',
    category: 'security',
    cwe: 'CWE-338',
    description:
      'Math.random and the random module are predictable, so values derived from them are guessable when used as tokens.',
    recommendation: 'Use crypto.randomUUID(), crypto.getRandomValues(), or Python secrets for anything security-relevant.',
  },
  {
    id: 'sec.deserialization',
    title: 'Unsafe deserialisation',
    re: /\b(?:pickle\.loads?|yaml\.load\s*\((?![^)]*Loader)|marshal\.loads?)\s*\(/g,
    severity: 'critical',
    category: 'security',
    cwe: 'CWE-502',
    description: 'Deserialising untrusted data with these functions can execute arbitrary code.',
    recommendation: 'Use yaml.safe_load or JSON, and never unpickle data you did not produce.',
  },
  {
    id: 'sec.path-traversal',
    title: 'Path built from unvalidated input',
    re: /(?:open|readFile|readFileSync|createReadStream|sendFile)\s*\([^)]*(?:req\.(?:query|params|body)|request\.(?:args|form)|params\[)/g,
    severity: 'high',
    category: 'security',
    cwe: 'CWE-22',
    description: 'Unvalidated path segments allow ../ traversal to files outside the intended directory.',
    recommendation: 'Resolve the path and assert it stays within an allowed base directory before reading.',
  },
  {
    id: 'sec.jwt-none',
    title: 'JWT signature verification skipped',
    re: /verify\s*:\s*false|algorithms\s*:\s*\[\s*['"]none['"]|verify_signature['"]?\s*:\s*False/gi,
    severity: 'critical',
    category: 'security',
    cwe: 'CWE-347',
    description: 'An unverified token can be forged, so any identity or claim it carries is attacker-controlled.',
    recommendation: 'Always verify the signature and pin the expected algorithm.',
  },
  {
    id: 'quality.debugger',
    title: 'Debug statement left in source',
    re: /\b(?:debugger|breakpoint\s*\(\s*\)|pdb\.set_trace\s*\(|console\.debug\s*\()/g,
    severity: 'low',
    category: 'maintainability',
    cwe: null,
    description: 'Debug hooks left in shipped code can pause execution or leak internals.',
    recommendation: 'Remove before merging.',
  },
  {
    id: 'quality.todo-security',
    title: 'Unresolved security TODO',
    re: /(?:\/\/|#|\/\*)\s*(?:TODO|FIXME|HACK|XXX)\b[^\n]{0,80}(?:secur|auth|inject|sanitiz|validat|encrypt|permission)/gi,
    severity: 'low',
    category: 'maintainability',
    cwe: null,
    description: 'A security concern is acknowledged in a comment but not addressed.',
    recommendation: 'Resolve it or track it in an issue with an owner.',
  },
]

/* -------------------------------------------------------------------------- */
/* Fingerprinting                                                             */
/* -------------------------------------------------------------------------- */

/** Stable id so the same issue dedupes across re-scans of the same file. */
export async function fingerprint(...parts: Array<string | number | null>): Promise<string> {
  const data = new TextEncoder().encode(parts.map((p) => String(p ?? '')).join('\u0000'))
  const digest = await crypto.subtle.digest('SHA-256', data)
  return Array.from(new Uint8Array(digest))
    .slice(0, 8)
    .map((b) => b.toString(16).padStart(2, '0'))
    .join('')
}

/* -------------------------------------------------------------------------- */
/* Entry point                                                                */
/* -------------------------------------------------------------------------- */

/**
 * Scan one file's contents.
 * @param onlyLines when supplied (PR review), report only these line numbers.
 */
export function analyseFile(
  path: string,
  content: string,
  onlyLines?: Set<number>
): RawFinding[] {
  const out: RawFinding[] = []
  const lines = content.split('\n')
  const relevant = (n: number) => !onlyLines || onlyLines.has(n)
  const isTemplate = TEMPLATE_FILE.test(path)

  // --- secrets ---
  for (const rule of SECRET_RULES) {
    for (let i = 0; i < lines.length; i++) {
      const lineNo = i + 1
      if (!relevant(lineNo)) continue
      const line = lines[i]
      if (line === undefined || line.length > 1000) continue

      rule.re.lastIndex = 0
      let m: RegExpExecArray | null
      while ((m = rule.re.exec(line)) !== null) {
        const whole = m[0] ?? ''
        // The captured group is the value to *judge* (e.g. just the password out
        // of a connection string); the whole match is also redacted, so a rule
        // whose group covers only part of the pattern cannot leak the remainder.
        const captured = m[1] ?? whole
        if (!captured) break

        /*
         * The placeholder gate applies to every rule, including the
         * unambiguous formats. A value like `sk-your-openai-api-key-here`
         * matches the OpenAI key shape exactly but is documentation, and
         * reporting it as critical destroys trust in the whole report.
         */
        if (looksPlaceholder(captured)) {
          if (!rule.re.global) break
          continue
        }
        if (!rule.strong && !looksReal(captured)) {
          if (!rule.re.global) break
          continue
        }

        const severity = isTemplate ? DOWNGRADE[rule.severity] : rule.severity

        out.push({
          rule_id: rule.id,
          title: isTemplate ? `${rule.title} in a template file` : rule.title,
          description: isTemplate
            ? `A value matching the ${rule.title} format appears in ${path}:${lineNo}. Template files normally hold examples, so this is reported at reduced severity — confirm it is not a real credential.`
            : `A credential appears to be committed in source at ${path}:${lineNo}. Anything in version control should be treated as public — repository history keeps the value even after it is deleted.`,
          recommendation: isTemplate
            ? 'If this is a real credential, revoke it and replace the value with an obvious placeholder.'
            : 'Revoke and rotate this credential now, then load it from an environment variable or a secrets manager. Purge it from git history if the repository is shared.',
          severity,
          category: 'secret',
          file_path: path,
          line_start: lineNo,
          line_end: lineNo,
          evidence: safeEvidence(line, whole, captured),
          confidence: isTemplate ? 0.35 : rule.strong ? 0.95 : 0.7,
          cwe: 'CWE-798',
          source: 'secret',
        })
        if (!rule.re.global) break
      }
    }
  }

  // --- insecure patterns ---
  for (const rule of PATTERN_RULES) {
    if (rule.ext && !rule.ext.test(path)) continue

    for (let i = 0; i < lines.length; i++) {
      const lineNo = i + 1
      if (!relevant(lineNo)) continue
      const line = lines[i]
      if (line === undefined || line.length > 1000) continue
      // Skip obvious comment-only lines for code-shaped rules.
      if (/^\s*(?:\/\/|#|\*)/.test(line) && !rule.id.startsWith('quality.')) continue

      rule.re.lastIndex = 0
      if (!rule.re.test(line)) continue

      // Conjunction rules: every extra pattern must also match this line.
      if (rule.all?.some((extra) => !extra.test(line))) continue

      {
        out.push({
          rule_id: rule.id,
          title: rule.title,
          description: rule.description,
          recommendation: rule.recommendation,
          severity: rule.severity,
          category: rule.category,
          file_path: path,
          line_start: lineNo,
          line_end: lineNo,
          evidence: safeEvidence(line),
          confidence: 0.65,
          cwe: rule.cwe,
          source: 'pattern',
        })
      }
    }
  }

  return out
}

/** Risk weighting: one critical must outrank a pile of style nits. */
export function scoreRisk(counts: SeverityCounts): number {
  const weights: SeverityCounts = { critical: 40, high: 15, medium: 5, low: 1, info: 0 }
  let total = 0
  for (const sev of Object.keys(weights) as Severity[]) {
    total += weights[sev] * counts[sev]
  }
  return Math.min(100, total)
}

export function gradeFor(score: number): string {
  if (score === 0) return 'A'
  if (score < 10) return 'B'
  if (score < 25) return 'C'
  if (score < 50) return 'D'
  return 'F'
}
