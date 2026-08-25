"""Redaction of sensitive values.

Two hard rules in this project:

1. A secret found in a diff must never be transmitted to a third-party LLM.
   Sending it would turn "you leaked a credential into git" into "you leaked a
   credential into git *and* into an external API's logs".
2. A secret must never be written to our own logs or to a PR comment. PR
   comments are world-readable on public repositories.

`redact()` is therefore applied at three chokepoints: before prompt assembly,
before logging, and before rendering review output.
"""

from __future__ import annotations

import re
from typing import Final

# Ordered most-specific first so a provider-specific pattern wins over the
# generic assignment pattern.
_REDACTION_PATTERNS: Final[tuple[tuple[str, re.Pattern[str]], ...]] = (
    ("AWS_ACCESS_KEY_ID", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("GITHUB_TOKEN", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{16,}\b")),
    ("SLACK_TOKEN", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("GOOGLE_API_KEY", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
    ("GROQ_API_KEY", re.compile(r"\bgsk_[A-Za-z0-9]{20,}\b")),
    ("OPENAI_API_KEY", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_\-]{20,}\b")),
    ("ANTHROPIC_API_KEY", re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{20,}\b")),
    ("STRIPE_KEY", re.compile(r"\b(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{20,}\b")),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\b")),
    # Supabase/JWT-ish tokens sometimes appear without the third segment.
    ("JWT_LIKE", re.compile(r"\beyJ[A-Za-z0-9_\-]{30,}\b")),
    ("PRIVATE_KEY_BLOCK", re.compile(r"-----BEGIN[A-Z ]*PRIVATE KEY-----[\s\S]*?-----END[A-Z ]*PRIVATE KEY-----")),
    # Google/Gmail app passwords are printed as four groups of four letters.
    ("APP_PASSWORD", re.compile(r"\b[a-z]{4}[ -][a-z]{4}[ -][a-z]{4}[ -][a-z]{4}\b")),
    ("CONNECTION_URI", re.compile(r"\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis|amqp)://[^\s\"'<>]*:[^\s\"'<>@]+@[^\s\"'<>]+")),
    ("BASIC_AUTH_HEADER", re.compile(r"(?i)\b(?:authorization\s*[:=]\s*)[\"']?(?:bearer|basic)\s+[A-Za-z0-9._\-+/=]{12,}")),
)

# Generic `SECRET = "value"` assignments. Captures the key so the placeholder can
# name it, which keeps the redacted output useful to a reviewer.
_ASSIGNMENT_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"""(?ix)
    \b(
        [A-Za-z0-9_.\-]*
        (?: password | passwd | secret | token | api[_-]?key | apikey
          | access[_-]?key | private[_-]?key | credential | auth )
        [A-Za-z0-9_.\-]*
    )
    \s* [:=] \s*
    (?P<quote>["'])?
    (?P<value>[^\s"',;)}\]]{6,})
    (?(quote)["'])
    """
)

# Values that are obviously not real secrets. Redacting these would add noise and
# would hide genuinely useful context from the reviewer.
_PLACEHOLDER_VALUES: Final[frozenset[str]] = frozenset(
    {
        "changeme", "placeholder", "example", "your-secret", "yoursecret",
        "xxx", "xxxx", "todo", "none", "null", "undefined", "test", "dummy",
        "redacted", "secret", "password", "abc123", "foo", "bar", "sample",
        "process.env", "os.environ", "true", "false",
    }
)

REDACTED_MARK: Final[str] = "***REDACTED***"


def _is_placeholder(value: str) -> bool:
    low = value.strip().strip("\"'").lower()
    if low in _PLACEHOLDER_VALUES:
        return True
    # Template/interpolation syntax is never a literal secret.
    if any(tok in low for tok in ("${", "{{", "<", "os.getenv", "process.env", "os.environ")):
        return True
    # Angle-bracket or dashed placeholders: <gmail-app-password>
    return bool(re.fullmatch(r"[a-z0-9\-_]*(key|token|secret|password)[a-z0-9\-_]*", low)) and "-" in low


def redact(text: str) -> str:
    """Return `text` with any credential-shaped substring replaced.

    Designed to over-redact rather than under-redact: a false positive costs a
    reviewer a little context, a false negative leaks a live credential.
    """
    if not text:
        return text

    out = text
    for label, pattern in _REDACTION_PATTERNS:
        out = pattern.sub(f"***REDACTED:{label}***", out)

    def _sub_assignment(match: re.Match[str]) -> str:
        key = match.group(1)
        value = match.group("value")
        if _is_placeholder(value):
            return match.group(0)
        quote = match.group("quote") or ""
        return f"{key}={quote}***REDACTED:{key.upper()}***{quote}"

    return _ASSIGNMENT_PATTERN.sub(_sub_assignment, out)


def redact_mapping(data: dict[str, object]) -> dict[str, object]:
    """Redact string values in a flat mapping (used for structured logging)."""
    return {
        k: redact(v) if isinstance(v, str) else v
        for k, v in data.items()
    }


def fingerprint(secret: str) -> str:
    """A short, non-reversible label for a secret.

    Lets us say "the same credential appears in 3 files" in a report without ever
    printing the credential. Truncated SHA-256 is one-way; 12 hex chars is ample
    for grouping within a single pull request.
    """
    import hashlib

    return hashlib.sha256(secret.encode("utf-8")).hexdigest()[:12]


def preview(secret: str, keep: int = 4) -> str:
    """`'ghp_abcd1234wxyz'` -> `'ghp_…wxyz'`. Enough to identify, not to use."""
    stripped = secret.strip().strip("\"'")
    if len(stripped) <= keep:
        return "*" * len(stripped)
    return f"{stripped[:keep]}…{'*' * 6}"
