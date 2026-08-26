"""Insecure code and configuration patterns.

A curated rule set covering weaknesses that are valid code — so a type checker and
an ordinary linter both accept them — but wrong in intent. Each rule maps to a
recognised weakness class (OWASP Top 10, CWE) and applies across ecosystems:
Python, JavaScript/TypeScript, SQL, shell, YAML/CI, Terraform, Dockerfiles.

Rules carry a `confidence` because a regex cannot know the surrounding context.
High-confidence rules match syntax that is essentially always wrong
(`shell=True`, `verify=False`). Low-confidence rules flag something a human should
look at (a new route handler with no visible auth check). The dashboard sorts on
severity but displays confidence, so a reviewer knows how much weight to give it.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Final

from codesentry.analyzers.base import Analyzer, AnalyzerContext
from codesentry.models import Category, Confidence, Finding, Severity, SourceFile
from codesentry.security.redaction import redact

OWASP_INJECTION = "https://owasp.org/Top10/A03_2021-Injection/"
OWASP_ACCESS = "https://owasp.org/Top10/A01_2021-Broken_Access_Control/"
OWASP_MISCONFIG = "https://owasp.org/Top10/A05_2021-Security_Misconfiguration/"
OWASP_CRYPTO = "https://owasp.org/Top10/A02_2021-Cryptographic_Failures/"


@dataclass(frozen=True)
class PatternRule:
    rule_id: str
    title: str
    pattern: re.Pattern[str]
    severity: Severity
    category: Category
    message: str
    suggestion: str
    confidence: Confidence = "medium"
    languages: frozenset[str] = frozenset()
    #: Extra regex that must ALSO match the file for the rule to fire. Used to cut
    #: false positives where a single line is ambiguous.
    requires: re.Pattern[str] | None = None
    #: Regex that suppresses the rule when found on the same line.
    unless: re.Pattern[str] | None = None
    #: Regex that suppresses the rule when found ANYWHERE in the file.
    #:
    #: Needed for "absence of X" rules. Those match a line (an exported handler)
    #: but their evidence of safety lives elsewhere in the file (an auth helper
    #: imported at the top, a guard in a wrapper). Using line-scoped `unless` for
    #: those can never suppress anything, because the matched line by definition
    #: does not contain the thing being looked for.
    unless_file: re.Pattern[str] | None = None
    #: Regex matched against the file PATH to suppress the rule.
    #:
    #: Some locations are legitimately exempt: an OAuth callback, a webhook
    #: receiver and a health check are all *supposed* to be unauthenticated, so
    #: flagging them is noise that trains people to ignore the tool.
    unless_path: re.Pattern[str] | None = None
    references: tuple[str, ...] = field(default=())
    cwe: str = ""


RULES: Final[tuple[PatternRule, ...]] = (
    # ---------------------------------------------------------------- injection
    PatternRule(
        "inject.shell-true",
        "Subprocess spawned through a shell",
        re.compile(r"\bshell\s*=\s*True\b"),
        Severity.HIGH,
        Category.SECURITY,
        "With `shell=True` the command string is parsed by a shell, so any metacharacter "
        "in an interpolated value (`;`, `|`, `$()`, backticks) becomes command execution.",
        "Pass argv as a list and leave shell=False: `subprocess.run(['git', 'log', path])`.",
        confidence="high",
        languages=frozenset({"python"}),
        references=(OWASP_INJECTION,),
        cwe="CWE-78",
    ),
    PatternRule(
        "inject.os-system",
        "Command executed via os.system",
        re.compile(r"\bos\.system\s*\("),
        Severity.HIGH,
        Category.SECURITY,
        "`os.system` always runs a shell and offers no argument separation, so any "
        "interpolated value is a command-injection sink.",
        "Use `subprocess.run([...])` with a list and shell=False.",
        confidence="high",
        languages=frozenset({"python"}),
        cwe="CWE-78",
    ),
    PatternRule(
        "inject.sql-string-building",
        "SQL assembled by string formatting",
        re.compile(
            r"""(?ix)
            (?: execute | executemany | \.query | \.raw | cursor\.execute ) \s*\(\s*
            (?: f["'] | ["'][^"']{0,200}["']\s*(?:\+|%) | ["'][^"']{0,200}\$\{ |
                ["'][^"']{0,200}["']\s*\.\s*format\s*\( )
            """
        ),
        Severity.HIGH,
        Category.SECURITY,
        "The query text is built from variables. If any component originates from a "
        "request, this is SQL injection — and an ORM does not protect a raw query.",
        "Bind parameters and let the driver escape them: "
        "`cursor.execute('SELECT * FROM t WHERE id = %s', (user_id,))`.",
        confidence="medium",
        references=(OWASP_INJECTION,),
        cwe="CWE-89",
    ),
    PatternRule(
        "inject.dynamic-eval",
        "Dynamic evaluation of a constructed string",
        re.compile(r"(?<![\w.])(?:eval|exec)\s*\(|\bnew\s+Function\s*\(|\bsetTimeout\s*\(\s*[\"'`]"),
        Severity.HIGH,
        Category.SECURITY,
        "Evaluating a built string executes whatever it contains. With any "
        "attacker-influenced input this is remote code execution.",
        "Parse explicitly instead: `json.loads`, `ast.literal_eval`, or a dispatch dict "
        "of permitted operations.",
        confidence="medium",
        unless=re.compile(r"(?i)#\s*noqa|eslint-disable|\.evaluate\(|safe_eval"),
        cwe="CWE-95",
    ),
    PatternRule(
        "inject.unsafe-deserialization",
        "Untrusted data deserialized unsafely",
        re.compile(r"\b(?:pickle|cPickle|dill|marshal)\.loads?\s*\(|\byaml\.load\s*\((?![^)]*Safe)"),
        Severity.HIGH,
        Category.SECURITY,
        "`pickle` and non-safe `yaml.load` construct arbitrary Python objects while "
        "parsing, so deserializing untrusted bytes executes code.",
        "Use `json` for data interchange, or `yaml.safe_load` for YAML.",
        confidence="high",
        languages=frozenset({"python"}),
        cwe="CWE-502",
    ),
    PatternRule(
        "inject.path-traversal",
        "Filesystem path built from a request value",
        re.compile(r"(?i)(?:open|readFile|readFileSync|sendFile|createReadStream)\s*\(\s*(?:[^)]*\b(?:req|request|params|query|body|args|form)\b)"),
        Severity.HIGH,
        Category.SECURITY,
        "A path derived from request data allows `../` traversal to read files outside "
        "the intended directory.",
        "Resolve the path, then verify it stays within the permitted root before opening. "
        "Prefer looking up an id in a whitelist over accepting a filename.",
        confidence="medium",
        cwe="CWE-22",
    ),
    # ------------------------------------------------------------------- XSS
    PatternRule(
        "xss.raw-html-injection",
        "Raw HTML written into the DOM",
        re.compile(r"\bdangerouslySetInnerHTML\b|\.innerHTML\s*=|\bv-html\s*=|\{\{\{"),
        Severity.MEDIUM,
        Category.SECURITY,
        "Assigning raw HTML executes any embedded script. If the value can contain "
        "user-supplied text this is cross-site scripting.",
        "Render as text. Where HTML is genuinely required, sanitize with a vetted "
        "library such as DOMPurify first.",
        confidence="medium",
        cwe="CWE-79",
    ),
    # ----------------------------------------------------- transport & crypto
    PatternRule(
        "net.tls-verification-disabled",
        "TLS certificate verification disabled",
        re.compile(r"(?i)\bverify\s*=\s*False\b|rejectUnauthorized\s*:\s*false|NODE_TLS_REJECT_UNAUTHORIZED\s*=\s*[\"']?0|InsecureSkipVerify\s*:\s*true|curl\s+[^\n]*(?:-k\b|--insecure)"),
        Severity.HIGH,
        Category.SECURITY,
        "Disabling certificate verification keeps the connection encrypted but no longer "
        "authenticated, so a man-in-the-middle can read and rewrite traffic undetected.",
        "Leave verification enabled and add the internal CA to the trust store instead.",
        confidence="high",
        references=(OWASP_CRYPTO,),
        cwe="CWE-295",
    ),
    PatternRule(
        "crypto.weak-hash-for-password",
        "Fast or broken hash used",
        re.compile(r"(?i)\b(?:md5|sha1)\s*\(|hashlib\.(?:md5|sha1)\s*\("),
        Severity.MEDIUM,
        Category.SECURITY,
        "MD5 and SHA-1 are broken for collision resistance, and both are far too fast "
        "to hash passwords — a GPU tries billions per second.",
        "SHA-256 for integrity. For passwords use bcrypt, scrypt or Argon2id.",
        confidence="low",
        unless=re.compile(r"(?i)etag|cache|checksum|fingerprint|dedupe|content.?hash|usedforsecurity\s*=\s*False"),
        references=(OWASP_CRYPTO,),
        cwe="CWE-327",
    ),
    PatternRule(
        "crypto.insecure-random-for-secrets",
        "Non-cryptographic RNG used for a security value",
        re.compile(r"(?i)(?:random\.(?:random|randint|choice|randrange)|Math\.random)\s*\([^)]*\)"),
        Severity.MEDIUM,
        Category.SECURITY,
        "`random` and `Math.random` are predictable from observed output, so tokens, "
        "session ids, OTPs or password-reset links generated from them are guessable.",
        "Use `secrets.token_urlsafe()` in Python or `crypto.randomUUID()` / "
        "`crypto.getRandomValues()` in JavaScript.",
        confidence="low",
        requires=re.compile(r"(?i)\b(token|secret|password|otp|nonce|salt|session|key|reset|verify|code)\b"),
        cwe="CWE-338",
    ),
    PatternRule(
        "crypto.hardcoded-iv-or-salt",
        "Static IV or salt",
        re.compile(r"(?i)\b(?:iv|nonce|salt)\s*[:=]\s*[\"'][A-Za-z0-9+/=]{8,}[\"']"),
        Severity.MEDIUM,
        Category.SECURITY,
        "A fixed IV or salt makes encryption deterministic: identical plaintexts produce "
        "identical ciphertexts, which leaks information and enables precomputation.",
        "Generate a fresh random IV/salt per operation and store it alongside the output.",
        confidence="low",
        cwe="CWE-329",
    ),
    # --------------------------------------------------------- access control
    PatternRule(
        "access.public-storage-bucket",
        "Storage bucket configured as public",
        re.compile(r"(?i)\bpublic\s*[:=]\s*(?:true|True)\b|acl\s*[:=]\s*[\"']public-read[\"']|BlockPublicAcls\s*[:=]\s*(?:false|False)"),
        Severity.CRITICAL,
        Category.SECURITY,
        "A public bucket is readable by anyone with the URL — no key, no session, no "
        "audit trail, and a URL cannot be revoked. When the bucket holds user uploads, "
        "this is a data breach rather than a misconfiguration.",
        "Keep the bucket private and issue short-lived signed URLs from a route that "
        "authenticates the caller and confirms they own the object.",
        confidence="medium",
        references=(OWASP_ACCESS,),
        cwe="CWE-732",
    ),
    PatternRule(
        "access.permanent-public-object-url",
        "Permanent public object URL constructed",
        re.compile(r"/object/public/|\.getPublicUrl\s*\(|s3\.amazonaws\.com/[^\s\"']+\?"),
        Severity.HIGH,
        Category.SECURITY,
        "A permanent public URL grants unauthenticated access forever to anyone who "
        "obtains the string, whether from a database dump, a log line, a referrer header "
        "or a screenshot.",
        "Mint a signed URL with a short TTL per request, after an authorization check.",
        confidence="medium",
        references=(OWASP_ACCESS,),
        cwe="CWE-732",
    ),
    PatternRule(
        "access.wildcard-cors-with-credentials",
        "Wildcard CORS combined with credentials",
        re.compile(r"(?i)Access-Control-Allow-Origin[\"']?\s*[:,]\s*[\"']\*[\"']|origin\s*:\s*[\"']\*[\"']"),
        Severity.MEDIUM,
        Category.SECURITY,
        "A wildcard origin lets any website call this API from a victim's browser. "
        "Combined with cookie credentials it is cross-site request forgery by design.",
        "Echo back an explicit allowlist of origins, and never pair `*` with "
        "`Allow-Credentials: true`.",
        confidence="low",
        cwe="CWE-942",
    ),
    PatternRule(
        "access.sql-rls-disabled",
        "Row Level Security disabled",
        re.compile(r"(?i)\balter\s+table\s+[\w.\"]+\s+disable\s+row\s+level\s+security\b"),
        Severity.CRITICAL,
        Category.SECURITY,
        "Disabling RLS removes the only barrier between a client-side API key and the "
        "entire table. Public/anon keys ship inside the browser bundle, so they must be "
        "treated as known to everyone.",
        "Keep RLS enabled and express the rule as a policy scoped to the caller.",
        confidence="high",
        languages=frozenset({"sql"}),
        references=(OWASP_ACCESS,),
        cwe="CWE-732",
    ),
    PatternRule(
        "access.sql-policy-negation-widens",
        "RLS policy written as a negation may widen access",
        re.compile(r"(?is)create\s+policy.{0,400}?\busing\s*\([^)]{0,200}?\bnot\s+in\s*\("),
        Severity.HIGH,
        Category.SECURITY,
        "Postgres combines permissive policies with OR, so a `NOT IN (...)` condition "
        "evaluates true for everything outside the listed set. Instead of restricting "
        "the named items, such a policy can grant access to every other row and "
        "override a narrower policy on the same table.",
        "State the rule positively — name what IS allowed. To deny by default add no "
        "policy at all, since RLS refuses anything not explicitly permitted.",
        confidence="medium",
        languages=frozenset({"sql"}),
        references=("https://www.postgresql.org/docs/current/ddl-rowsecurity.html",),
        cwe="CWE-732",
    ),
    PatternRule(
        "access.sql-security-definer-unpinned-path",
        "SECURITY DEFINER function without a pinned search_path",
        re.compile(r"(?is)security\s+definer(?!.{0,400}?set\s+search_path)"),
        Severity.HIGH,
        Category.SECURITY,
        "A SECURITY DEFINER function executes with its owner's privileges. Without a "
        "pinned `search_path`, a caller can create a same-named object in a schema they "
        "control and have the privileged function call theirs instead.",
        "Add `SET search_path = public` (or an explicit schema list) to the definition.",
        confidence="medium",
        languages=frozenset({"sql"}),
        cwe="CWE-426",
    ),
    PatternRule(
        "access.self-assignable-privilege",
        "Privilege-bearing column may be self-assignable",
        re.compile(r"(?i)\b(?:update|set)\b[^;\n]{0,140}?\b(?:role|is_admin|is_staff|status|permissions?|plan|tier|scopes?)\s*[:=]"),
        Severity.HIGH,
        Category.SECURITY,
        "This writes a column that governs privilege. If a caller can reach this path "
        "for their own record they can escalate — a pending account approving itself, or "
        "a user granting itself admin.",
        "Exclude privilege columns from any self-service update, and enforce it in the "
        "database as well so the rule survives a request that bypasses the application.",
        confidence="low",
        references=(OWASP_ACCESS,),
        cwe="CWE-269",
    ),
    # ------------------------------------------------------------------- CI/CD
    PatternRule(
        "ci.pull-request-target-untrusted-checkout",
        "Privileged workflow checks out untrusted pull-request code",
        re.compile(r"(?s)pull_request_target.{0,800}?actions/checkout.{0,300}?ref:\s*\$\{\{\s*github\.event\.pull_request\.head"),
        Severity.CRITICAL,
        Category.SECURITY,
        "`pull_request_target` runs with the base repository's secrets and a writable "
        "token. Checking out the pull-request head then executes attacker-controlled "
        "code in that privileged context, so a fork can exfiltrate every secret or push "
        "to the repository. This is the documented 'pwn request' pattern.",
        "Use the `pull_request` trigger for anything that touches PR code. If "
        "`pull_request_target` is required, do not check out the head and keep the job "
        "to inert metadata work such as labelling.",
        confidence="high",
        languages=frozenset({"yaml"}),
        references=("https://securitylab.github.com/resources/github-actions-preventing-pwn-requests/",),
        cwe="CWE-829",
    ),
    PatternRule(
        "ci.workflow-script-injection",
        "Untrusted workflow context interpolated into a shell step",
        re.compile(r"\$\{\{\s*github\.event\.(?:issue|pull_request|comment|review)\.(?:title|body)"),
        Severity.HIGH,
        Category.SECURITY,
        "A pull-request or issue title/body is substituted directly into a run step. "
        "Because `${{ }}` expansion happens before the shell executes, a crafted title "
        "runs commands on the runner.",
        'Pass the value through `env:` and reference it as a quoted shell variable ("$TITLE"), '
        "which the shell does not re-parse.",
        confidence="high",
        languages=frozenset({"yaml"}),
        cwe="CWE-78",
    ),
    PatternRule(
        "ci.unpinned-third-party-action",
        "Third-party action pinned to a mutable tag",
        re.compile(r"uses:\s*(?!actions/|github/)[\w.\-]+/[\w.\-]+@(?:v?\d+(?:\.\d+)*|main|master|latest)\s*$"),
        Severity.MEDIUM,
        Category.DEPENDENCY,
        "A tag or branch can be repointed by the action's owner, so this runs whatever "
        "that repository contains at the time your workflow triggers — a supply-chain "
        "risk in a job that holds your secrets.",
        "Pin to a full commit SHA: `uses: owner/action@<40-char-sha>`.",
        confidence="medium",
        languages=frozenset({"yaml"}),
        cwe="CWE-1357",
    ),
    # ------------------------------------------------------- containers / infra
    PatternRule(
        "infra.container-runs-as-root",
        "Container image does not drop root",
        re.compile(r"(?im)^\s*USER\s+root\s*$"),
        Severity.MEDIUM,
        Category.SECURITY,
        "Running as root means a process escape has host-level privileges inside the "
        "container namespace, widening the impact of any RCE.",
        "Create an unprivileged user and switch to it: `USER 10001`.",
        confidence="high",
        languages=frozenset({"dockerfile"}),
        cwe="CWE-250",
    ),
    PatternRule(
        "infra.privileged-container",
        "Privileged container or host namespace",
        re.compile(r"(?i)privileged\s*:\s*true|hostNetwork\s*:\s*true|hostPID\s*:\s*true|--privileged\b"),
        Severity.HIGH,
        Category.SECURITY,
        "A privileged container effectively disables isolation from the host, so a "
        "compromise inside it becomes a host compromise.",
        "Drop the privilege and grant only the specific capabilities required.",
        confidence="high",
        languages=frozenset({"yaml"}),
        cwe="CWE-250",
    ),
    PatternRule(
        "infra.open-security-group",
        "Network exposed to the whole internet",
        re.compile(r"0\.0\.0\.0/0|\"::/0\"|::/0"),
        Severity.MEDIUM,
        Category.SECURITY,
        "This opens the resource to every source address. On an administrative port "
        "(22, 3389, 5432, 6379, 27017) it is routinely found and attacked within "
        "minutes of going live.",
        "Restrict to known CIDRs, or front the service with a bastion/VPN.",
        confidence="low",
        languages=frozenset({"terraform", "yaml", "json"}),
        cwe="CWE-284",
    ),
    # ------------------------------------------------ data handling / disclosure
    PatternRule(
        "data.credential-written-to-log",
        "Credential-bearing value written to logs",
        re.compile(r"(?i)(?:console\.(?:log|error|warn|info)|print|logger?\.\w+|fmt\.Print\w*)\s*\([^)\n]{0,160}\b(?:password|passwd|token|secret|api_?key|credential|authorization)\b"),
        Severity.MEDIUM,
        Category.SECURITY,
        "Logging a credential copies it into log aggregation, crash reports and CI "
        "output — systems that usually have far broader access than the secret store "
        "it came from, and much longer retention.",
        "Log a non-reversible identifier instead, or redact before emitting.",
        confidence="medium",
        cwe="CWE-532",
    ),
    PatternRule(
        "data.internal-error-returned",
        "Internal error detail returned to the client",
        re.compile(r"(?i)(?:message|error|detail)\s*[:=]\s*(?:err|error|e|exc|ex)\.(?:message|stack|detail|args)"),
        Severity.LOW,
        Category.SECURITY,
        "Returning raw exception text leaks table names, driver versions, library "
        "versions and absolute file paths — useful reconnaissance for an attacker.",
        "Log the detail server-side and return a generic message with a correlation id.",
        confidence="low",
        cwe="CWE-209",
    ),
    PatternRule(
        "data.debug-mode-enabled",
        "Debug mode enabled",
        re.compile(r"(?i)\bdebug\s*[:=]\s*(?:true|True|1)\b|FLASK_DEBUG\s*=\s*1|app\.run\([^)]*debug\s*=\s*True"),
        Severity.MEDIUM,
        Category.SECURITY,
        "Debug mode exposes stack traces and, in some frameworks, an interactive console "
        "that executes code. If this configuration reaches production it is a critical "
        "hole rather than a convenience.",
        "Drive it from an environment variable that defaults to off.",
        confidence="low",
        references=(OWASP_MISCONFIG,),
        cwe="CWE-489",
    ),
    PatternRule(
        "auth.missing-authorization-check",
        "HTTP handler with no visible authorization check",
        re.compile(r"(?m)^\s*export\s+async\s+function\s+(?:GET|POST|PUT|PATCH|DELETE)\s*\("),
        Severity.MEDIUM,
        Category.SECURITY,
        "An exported HTTP handler was found with no session or permission check nearby. "
        "Confirm it authenticates the caller and verifies they may access the specific "
        "record — not merely that they are logged in.",
        "Resolve the session first and return 401/403 before any data access, then scope "
        "every query by the caller's owner id.",
        confidence="low",
        languages=frozenset({"typescript", "javascript"}),
        # File-scoped, not line-scoped. The evidence of an auth check is an import
        # or a call somewhere else in the module; the handler signature line itself
        # never contains it, so a line-scoped `unless` here suppressed nothing and
        # every route in every Next.js app was reported.
        unless_file=re.compile(
            r"(?i)getCurrentUser|getCurrentAgent|requireAuth|getSession|getUser\b"
            r"|auth\(\)|verifyToken|withAuth|currentUser|useSession|getServerSession"
            r"|createRouteHandlerClient|supabase\.auth|clerkClient|getToken\("
            r"|isAuthenticated|authorize|permission|\bacl\b|\brbac\b"
        ),
        # Endpoints that are supposed to be reachable without a session. Flagging
        # an OAuth callback for "no auth check" is wrong by definition, and noise
        # like that is what teaches people to ignore a scanner.
        unless_path=re.compile(
            r"(?i)(?:^|/)(?:auth|login|signin|sign-in|signup|sign-up|register"
            r"|callback|oauth|sso|logout|signout|webhook|webhooks|hooks"
            r"|health|healthz|readyz|livez|ping|status|metrics"
            r"|public|robots|sitemap|og|rss|feed|csp-report)(?:/|\.|$)"
        ),
        references=(OWASP_ACCESS,),
        cwe="CWE-862",
    ),
    # ------------------------------------------------------------- correctness
    PatternRule(
        "bug.bare-except-swallows-errors",
        "Exception silently swallowed",
        re.compile(r"(?m)^\s*except\s*(?:Exception\s*)?:\s*\n\s*pass\s*$|catch\s*\([^)]*\)\s*\{\s*\}"),
        Severity.LOW,
        Category.BUG,
        "Catching everything and doing nothing hides real failures, so the program "
        "continues in an unexpected state and the eventual symptom appears far from the "
        "cause.",
        "Catch the specific exception you expect, and at minimum log the rest.",
        confidence="medium",
        cwe="CWE-390",
    ),
    PatternRule(
        "bug.mutable-default-argument",
        "Mutable default argument",
        re.compile(r"def\s+\w+\s*\([^)]*=\s*(?:\[\]|\{\}|set\(\))"),
        Severity.MEDIUM,
        Category.BUG,
        "A default argument is evaluated once at definition time, so the same list or "
        "dict is shared by every call and accumulates state between them.",
        "Default to `None` and create the container inside the function body.",
        confidence="high",
        languages=frozenset({"python"}),
        cwe="CWE-665",
    ),
    PatternRule(
        "bug.await-inside-loop",
        "Await inside a loop",
        re.compile(r"(?m)^\s*(?:for|while)\s*\(?[^\n{]{0,80}\)?\s*\{?[^\n]*\n(?:[^\n]*\n){0,3}?\s*await\s"),
        Severity.LOW,
        Category.MAINTAINABILITY,
        "Awaiting inside a loop serialises the requests, so latency scales with the "
        "number of iterations.",
        "Collect the promises and await them together with `Promise.all` / "
        "`asyncio.gather` where the operations are independent.",
        confidence="low",
        languages=frozenset({"typescript", "javascript"}),
    ),
)


class InsecurePatternAnalyzer(Analyzer):
    """Applies the curated insecure-pattern rules across all supported languages."""

    name = "insecure-patterns"
    description = "Detects insecure code and configuration patterns (OWASP / CWE mapped)"

    def analyze(self, ctx: AnalyzerContext) -> list[Finding]:
        findings: list[Finding] = []
        seen: set[tuple[str, str | None, int | None]] = set()

        for file in ctx.text_files():
            if file.kind.value == "lockfile":
                continue
            for finding in self._scan_file(file):
                if finding.dedupe_key in seen:
                    continue
                seen.add(finding.dedupe_key)
                findings.append(finding)
        return findings

    def _scan_file(self, file: SourceFile) -> Iterator[Finding]:
        language = file.language
        content = file.content
        lines = file.lines()

        for rule in RULES:
            if rule.languages and language not in rule.languages:
                continue
            # Cheap whole-file pre-check: if the pattern cannot match anywhere,
            # skip the per-line walk entirely.
            if not rule.pattern.search(content):
                continue
            if rule.requires and not rule.requires.search(content):
                continue
            if rule.unless_path and rule.unless_path.search(file.path):
                continue
            if rule.unless_file and rule.unless_file.search(content):
                continue

            anchored = False
            for lineno, text in lines:
                if not rule.pattern.search(text):
                    continue
                if rule.unless and rule.unless.search(text):
                    continue
                if not file.can_report(lineno):
                    continue
                anchored = True
                yield self._finding(rule, file, lineno, text)

            # Multi-line rules (SQL policies, workflow blocks) match the whole
            # file but not any single line. Anchor them at the file level.
            if not anchored:
                if rule.unless and rule.unless.search(content):
                    continue
                if not file.can_report(None):
                    continue
                yield self._finding(rule, file, None, None)

    def _finding(
        self, rule: PatternRule, file: SourceFile, line: int | None, text: str | None
    ) -> Finding:
        message = rule.message
        if rule.cwe:
            message = f"{message}\n\nWeakness class: {rule.cwe}."
        return Finding(
            rule_id=rule.rule_id,
            title=rule.title,
            message=message,
            severity=rule.severity,
            category=rule.category,
            confidence=rule.confidence,
            file=file.path,
            line=line,
            excerpt=redact(text.strip())[:220] if text else None,
            analyzer=self.name,
            suggestion=rule.suggestion,
            references=rule.references,
        )
