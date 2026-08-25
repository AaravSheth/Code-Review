"""Hardcoded-credential detector.

Runs three complementary strategies, because each one alone has a blind spot:

  1. **Provider patterns** (`AKIA…`, `ghp_…`, `sk-…`). Near-certain, but only for
     formats we know.
  2. **Contextual assignment** (`SMTP_PASS = "…"`). Catches unknown formats by
     using the variable name as the signal.
  3. **Shannon entropy** on long tokens near a credential keyword. Catches
     opaque keys that match no known prefix.

Why all three: a Google app password is sixteen lowercase letters in four groups.
Its entropy is unremarkable and it matches no vendor prefix, so strategies 1 and 3
both miss it — only the variable name gives it away. Conversely a bare `AKIA…`
in a Markdown file has no variable name, so only strategy 1 sees it. A scanner
that implements just one of these misses real credentials.

Documentation is scanned as aggressively as code. Deployment guides and READMEs
are where credentials most often get pasted, precisely because they feel like
notes rather than source.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Final

from codesentry.analyzers.base import Analyzer, AnalyzerContext
from codesentry.models import Category, Finding, Severity, SourceFile
from codesentry.security.redaction import fingerprint, preview, redact


@dataclass(frozen=True)
class SecretRule:
    rule_id: str
    title: str
    pattern: re.Pattern[str]
    severity: Severity
    remediation: str


PROVIDER_RULES: Final[tuple[SecretRule, ...]] = (
    SecretRule(
        "secret.aws-access-key-id", "AWS access key ID",
        re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), Severity.CRITICAL,
        "Deactivate the key in IAM now, then load it from the environment.",
    ),
    SecretRule(
        "secret.github-token", "GitHub token",
        re.compile(r"\bgh[pousr]_[A-Za-z0-9]{16,}\b"), Severity.CRITICAL,
        "Revoke at github.com/settings/tokens and replace with a least-privilege token.",
    ),
    SecretRule(
        "secret.google-api-key", "Google API key",
        re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b"), Severity.CRITICAL,
        "Revoke in Google Cloud Console; restrict the replacement by API and referrer.",
    ),
    SecretRule(
        "secret.openai-api-key", "OpenAI API key",
        re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_\-]{32,}\b"), Severity.CRITICAL,
        "Revoke in the OpenAI dashboard and rotate.",
    ),
    SecretRule(
        "secret.anthropic-api-key", "Anthropic API key",
        re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{24,}\b"), Severity.CRITICAL,
        "Revoke in the Anthropic console and rotate.",
    ),
    SecretRule(
        "secret.groq-api-key", "Groq API key",
        re.compile(r"\bgsk_[A-Za-z0-9]{40,}\b"), Severity.CRITICAL,
        "Revoke in the Groq console and rotate.",
    ),
    SecretRule(
        "secret.stripe-live-key", "Stripe live secret key",
        re.compile(r"\b(?:sk|rk)_live_[A-Za-z0-9]{20,}\b"), Severity.CRITICAL,
        "Roll the key in Stripe immediately — live keys can move money.",
    ),
    SecretRule(
        "secret.slack-token", "Slack token",
        re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"), Severity.HIGH,
        "Revoke in Slack app settings and rotate.",
    ),
    SecretRule(
        "secret.sendgrid-key", "SendGrid API key",
        re.compile(r"\bSG\.[A-Za-z0-9_\-]{16,}\.[A-Za-z0-9_\-]{16,}\b"), Severity.CRITICAL,
        "Revoke in SendGrid and rotate.",
    ),
    SecretRule(
        "secret.twilio-key", "Twilio account SID / auth token",
        re.compile(r"\bAC[0-9a-fA-F]{32}\b|\bSK[0-9a-fA-F]{32}\b"), Severity.HIGH,
        "Rotate the auth token in the Twilio console.",
    ),
    SecretRule(
        "secret.npm-token", "npm access token",
        re.compile(r"\bnpm_[A-Za-z0-9]{36}\b"), Severity.HIGH,
        "Revoke with `npm token revoke` — a publish token can ship malicious releases.",
    ),
    SecretRule(
        "secret.private-key-block", "Private key block",
        re.compile(r"-----BEGIN[A-Z ]*PRIVATE KEY-----"), Severity.CRITICAL,
        "Treat the key pair as compromised and reissue it.",
    ),
    SecretRule(
        "secret.jwt-token", "JWT / service key",
        re.compile(r"\beyJ[A-Za-z0-9_\-]{20,}\.[A-Za-z0-9_\-]{10,}\.?[A-Za-z0-9_\-]*"), Severity.HIGH,
        "If this is a service-role key it bypasses row-level security entirely. Rotate it.",
    ),
    SecretRule(
        "secret.database-uri-with-password", "Database URI containing a password",
        re.compile(r"\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis|amqp)://[^\s\"'<>]{0,80}:[^\s\"'<>@/]{3,}@"),
        Severity.CRITICAL,
        "Rotate the database password and pass the URI through the environment.",
    ),
    SecretRule(
        "secret.google-app-password", "Google app password",
        re.compile(
            r"(?i)\b(?:smtp[_-]?pass\w*|mail[_-]?pass\w*|email[_-]?pass\w*|app[_-]?password)"
            r"\s*[:=]\s*[\"']?([a-z]{4}[ -][a-z]{4}[ -][a-z]{4}[ -][a-z]{4})[\"']?"
        ),
        Severity.CRITICAL,
        "Delete it at myaccount.google.com/apppasswords — anyone holding it can send mail "
        "as that account. Then check the account for forwarding rules and filters an "
        "intruder may have added to retain access.",
    ),
    SecretRule(
        "secret.vapid-private-key", "Web-push VAPID private key",
        re.compile(r"(?i)\bvapid[_-]?private[_-]?key\s*[:=]\s*[\"']?([A-Za-z0-9_\-]{20,})[\"']?"),
        Severity.HIGH,
        "Regenerate the VAPID key pair. Note this invalidates existing push subscriptions.",
    ),
    SecretRule(
        "secret.basic-auth-header", "Hardcoded Authorization header",
        re.compile(r"(?i)authorization[\"']?\s*[:=]\s*[\"'](?:bearer|basic)\s+[A-Za-z0-9._\-+/=]{16,}"),
        Severity.HIGH,
        "Move the credential to configuration and inject it at request time.",
    ),
)

_SENSITIVE_ASSIGNMENT: Final[re.Pattern[str]] = re.compile(
    r"""(?ix)
    \b(?P<key>
        [A-Za-z0-9_.\-]{0,40}
        (?: password | passwd | secret | token | api[_-]?key | apikey
          | access[_-]?key | private[_-]?key | credential | auth[_-]?key )
        [A-Za-z0-9_.\-]{0,40}
    )
    \s* [:=]{1,2} \s*
    (?P<quote>["'])
    (?P<value>[^"'\n]{6,120})
    (?P=quote)
    """
)

_SAFE_VALUE_EXACT: Final[frozenset[str]] = frozenset(
    {
        "changeme", "change_me", "change-me", "placeholder", "example", "test",
        "dummy", "password", "passwd", "secret", "token", "none", "null", "nil",
        "undefined", "todo", "fixme", "redacted", "xxx", "xxxx", "foo", "bar",
        "baz", "abc123", "sample", "default", "your-api-key", "your_api_key",
        "my-secret", "s3cret", "hunter2", "letmein", "12345678", "password123",
        "supersecret", "topsecret", "notasecret", "empty", "unset",
    }
)

_SAFE_VALUE_MARKERS: Final[tuple[str, ...]] = (
    "process.env", "os.environ", "os.getenv", "getenv", "${", "{{", "<%", "%s",
    "%(", "secrets.", "vault:", "arn:aws:secretsmanager", "***redacted***",
    "config(", "env(", "settings.", "self.", "this.", "import.meta.env",
    "your-", "your_", "insert-", "replace-", "<enter", "example.com",
)

_SKIP_PATH_MARKERS: Final[tuple[str, ...]] = (
    ".env.example", ".env.sample", ".env.template", ".env.dist",
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock",
    "gemfile.lock", "cargo.lock", "composer.lock", "go.sum",
    ".min.js", ".min.css", ".map", "/snapshots/", "__snapshots__",
)

_ENTROPY_TOKEN: Final[re.Pattern[str]] = re.compile(r"[A-Za-z0-9+/=_\-]{28,}")
_ENTROPY_THRESHOLD: Final[float] = 4.3
_CREDENTIAL_KEYWORD: Final[re.Pattern[str]] = re.compile(
    r"(?i)\b(key|token|secret|password|passwd|auth|cred|bearer|signature|session)\b"
)
_KNOWN_DIGEST: Final[re.Pattern[str]] = re.compile(
    r"^(?:[0-9a-f]{32}|[0-9a-f]{40}|[0-9a-f]{64}|[0-9a-f]{128})$"
)


def shannon_entropy(value: str) -> float:
    """Bits of entropy per character. Random base64 ≈ 6.0, English prose ≈ 3.5."""
    if not value:
        return 0.0
    counts: dict[str, int] = {}
    for ch in value:
        counts[ch] = counts.get(ch, 0) + 1
    length = len(value)
    return -sum((c / length) * math.log2(c / length) for c in counts.values())


def _is_safe_value(value: str) -> bool:
    low = value.strip().strip("\"'").lower()
    if not low or low in _SAFE_VALUE_EXACT:
        return True
    if any(marker in low for marker in _SAFE_VALUE_MARKERS):
        return True
    if re.fullmatch(r"[<{\[(].*[>}\])]", low):
        return True
    if set(low) <= {"x", "*", "_", "-", ".", "#", "0"}:
        return True
    # A short pure-alpha word is unlikely to be a real credential.
    return bool(re.fullmatch(r"[a-z]{1,7}", low))


def _looks_like_reference(value: str) -> bool:
    """`password = user.password` / `token = getToken()` are not literals."""
    stripped = value.strip()
    return bool(
        re.fullmatch(r"[A-Za-z_$][A-Za-z0-9_$]*(?:\.[A-Za-z_$][A-Za-z0-9_$]*)+", stripped)
        or re.fullmatch(r"[A-Za-z_$][A-Za-z0-9_$]*\s*\([^)]*\)", stripped)
    )


class SecretScanner(Analyzer):
    """Detects credentials hardcoded anywhere in the repository."""

    name = "secret-scanner"
    description = "Finds hardcoded credentials in code, config, docs and test data"

    def analyze(self, ctx: AnalyzerContext) -> list[Finding]:
        findings: list[Finding] = []
        seen: set[tuple[str, str | None, int | None]] = set()

        for file in ctx.text_files():
            if self._skip_path(file.path):
                continue
            for finding in self._scan_file(file):
                if finding.dedupe_key in seen:
                    continue
                seen.add(finding.dedupe_key)
                findings.append(finding)
        return findings

    @staticmethod
    def _skip_path(path: str) -> bool:
        low = path.lower()
        return any(marker in low for marker in _SKIP_PATH_MARKERS)

    def _scan_file(self, file: SourceFile) -> Iterator[Finding]:
        in_test = file.is_test
        for lineno, text in file.lines():
            if len(text) > 3000:  # minified/generated: entropy is meaningless
                continue
            if not file.can_report(lineno):
                continue
            yielded = False
            for finding in self._scan_line(file, lineno, text, in_test):
                yielded = True
                yield finding
            if yielded:
                continue

    def _scan_line(
        self, file: SourceFile, lineno: int, text: str, in_test: bool
    ) -> Iterator[Finding]:
        # --- 1. provider patterns ---
        for rule in PROVIDER_RULES:
            match = rule.pattern.search(text)
            if not match:
                continue
            raw = match.group(1) if match.groups() and match.group(1) else match.group(0)
            if _is_safe_value(raw):
                continue

            severity = rule.severity
            note = ""
            # A credential in a test file is still a real credential, but the
            # chance of it being a fixture is higher, so we say so rather than
            # silently downgrading.
            if in_test:
                note = (
                    "\n\nThis is a test file. If the value is a fixture, replace it with an "
                    "obvious placeholder so scanners stop flagging it; if it is real, rotate it."
                )
            yield Finding(
                rule_id=rule.rule_id,
                title=f"{rule.title} committed to the repository",
                message=(
                    f"A value matching the {rule.title} format appears here "
                    f"(`{preview(raw)}`, group `{fingerprint(raw)}`).\n\n"
                    "Anything committed to git is permanent: deleting it in a later commit does "
                    "not invalidate it, because the old blob stays reachable. On a public "
                    "repository automated scanners typically find credentials within minutes."
                    f"{note}"
                ),
                severity=severity,
                category=Category.SECRET,
                confidence="high",
                file=file.path,
                line=lineno,
                excerpt=redact(text.strip())[:220],
                analyzer=self.name,
                suggestion=rule.remediation,
                group=fingerprint(raw),
                references=("https://owasp.org/Top10/A07_2021-Identification_and_Authentication_Failures/",),
            )
            return

        # --- 2. contextual assignment ---
        assign = _SENSITIVE_ASSIGNMENT.search(text)
        if assign:
            key = assign.group("key")
            value = assign.group("value")
            if not _is_safe_value(value) and not _looks_like_reference(value):
                entropy = shannon_entropy(value)
                strong = entropy >= 3.2 or len(value) >= 20
                yield Finding(
                    rule_id="secret.hardcoded-assignment",
                    title=f"Possible hardcoded credential in `{key}`",
                    message=(
                        f"`{key}` is assigned a literal value (`{preview(value)}`, entropy "
                        f"{entropy:.1f} bits/char).\n\n"
                        "Credentials belong in the environment or a secret manager so they can be "
                        "rotated without a code change and never enter git history."
                    ),
                    severity=Severity.HIGH if strong else Severity.MEDIUM,
                    category=Category.SECRET,
                    confidence="medium" if strong else "low",
                    file=file.path,
                    line=lineno,
                    excerpt=redact(text.strip())[:220],
                    analyzer=self.name,
                    suggestion=(
                        f'Read it from the environment, e.g. `os.environ["{key.upper()}"]`, and '
                        "document the variable in `.env.example` with a placeholder."
                    ),
                    group=fingerprint(value),
                )
                return

        # --- 3. entropy ---
        if not _CREDENTIAL_KEYWORD.search(text):
            return
        for token in _ENTROPY_TOKEN.findall(text):
            if _is_safe_value(token) or _KNOWN_DIGEST.match(token.lower()):
                continue
            entropy = shannon_entropy(token)
            if entropy < _ENTROPY_THRESHOLD:
                continue
            yield Finding(
                rule_id="secret.high-entropy-string",
                title="High-entropy string beside a credential keyword",
                message=(
                    f"`{preview(token)}` carries {entropy:.1f} bits/char of entropy and sits next "
                    "to a credential-related word. That combination is characteristic of an API "
                    "key or token in a format this scanner does not recognise."
                ),
                severity=Severity.MEDIUM,
                category=Category.SECRET,
                confidence="low",
                file=file.path,
                line=lineno,
                excerpt=redact(text.strip())[:220],
                analyzer=self.name,
                suggestion="If this is a live credential, rotate it and load it from the environment.",
                group=fingerprint(token),
            )
            return
