"""Git history analyser: commit messages and author metadata.

Most scanners read the working tree and stop there. That misses two real problems.

**1. Commit messages leak.** A commit message is permanent, world-readable on a
public repository, and shown by default in the GitHub UI. Writing

    "fix: remove the API key that was hardcoded in config.py — still in history,
     needs rotating"

hands a reader a map: which secret, that it is still recoverable, and which file
to look in. The author is writing for their teammate and forgetting the audience
is everyone. Nothing in the diff is wrong; the *prose* is the vulnerability.

**2. Credentials appear in messages directly.** People paste tokens into commit
bodies when describing what they changed.

Both are invisible to a diff-based reviewer, because the message is not part of
the tree. Hence a dedicated analyser.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Final

from codesentry.analyzers.base import Analyzer, AnalyzerContext
from codesentry.analyzers.secrets import PROVIDER_RULES
from codesentry.models import Category, CommitInfo, Finding, Severity
from codesentry.security.redaction import redact


@dataclass(frozen=True)
class DisclosurePattern:
    rule_id: str
    title: str
    pattern: re.Pattern[str]
    severity: Severity
    explanation: str


# Phrases that indicate the message is describing a live weakness. Each requires
# two signals to fire (see `_disclosure_findings`), which keeps ordinary
# security-hygiene commits like "bump deps to fix CVE" from tripping it.
_LEAK_VERBS: Final[re.Pattern[str]] = re.compile(
    r"(?i)\b(leak(?:ed|s|ing)?|expos(?:e|ed|ing|ure)|hardcod(?:e|ed|ing)"
    r"|committed|plaintext|plain text|world.?readable|publicly readable"
    r"|unauthenticated|unauthorised|unauthorized|bypass(?:ed|able)?"
    r"|escalat(?:e|ed|ion)|vulnerab(?:le|ility)|exploit(?:able)?"
    r"|injection|misconfigur(?:ed|ation))\b"
)

_SENSITIVE_NOUNS: Final[re.Pattern[str]] = re.compile(
    r"(?i)\b(password|passwd|secret|token|credential"
    # "key" only when qualified, so "primary key" / "dict key" do not fire but
    # "AWS key", "access key" and "signing key" do. An unqualified bare "key" is
    # far too common in ordinary commit prose to be a useful signal.
    r"|(?:api|access|private|public|secret|signing|encryption|master|deploy|ssh|gpg"
    r"|aws|gcp|azure|stripe|openai|anthropic|service|app|account|licen[cs]e)"
    r"[ _-]?keys?"
    r"|service[ _-]?role|anon key|app password|rls|row level security"
    r"|public bucket|admin|auth|session|pii|customer data|personal data)\b"
)

# No trailing \b on this one. Several alternatives end in a deliberate stem
# ("rotat" covers rotate/rotated/rotating/rotation), and a trailing \b would
# require a word boundary immediately after the stem — which never holds mid-word,
# so "needs rotating" silently failed to match.
_STILL_EXPLOITABLE: Final[re.Pattern[str]] = re.compile(
    r"(?i)\b(?:"
    r"still\s+(?:in|present|live|works?|valid|active|exposed|there|committed)"
    r"|remains?\s+in\s+(?:git\s+)?history"
    r"|in\s+(?:the\s+)?git\s+history"
    r"|not\s+(?:yet\s+)?rotated"
    r"|(?:needs?|need\s+to|requires?)\s+rotat"
    r"|(?:must|should)\s+be\s+rotated"
    r"|rotate\s+(?:the\s+|this\s+|these\s+)?(?:key|token|secret|credential|password)"
    r"|has\s+not\s+been\s+revoked|not\s+revoked"
    r"|does\s+not\s+invalidate"
    r"|todo|fixme"
    r")"
)

_DISCLOSURE_PATTERNS: Final[tuple[DisclosurePattern, ...]] = (
    DisclosurePattern(
        "history.message-describes-live-weakness",
        "Commit message states the weakness is still exploitable",
        _STILL_EXPLOITABLE,
        Severity.HIGH,
        "The message says the problem is not yet fixed or the credential not yet "
        "rotated. On a public repository that is an open invitation, and it tells a "
        "reader exactly which commit to inspect for the value.",
    ),
    DisclosurePattern(
        "history.message-references-cve-or-exploit",
        "Commit message references an exploit or attack path",
        re.compile(r"(?i)\b(proof of concept|poc\b|exploit chain|attack (?:path|vector)|0-?day|rce\b|ssrf\b|xss\b|csrf\b|sqli\b)"),
        Severity.MEDIUM,
        "Naming the attack technique in a public message helps an attacker "
        "reproduce it against unpatched deployments of this code.",
    ),
)


class GitHistoryAnalyzer(Analyzer):
    """Scans commit messages for credential values and security disclosures."""

    name = "git-history"

    def analyze(self, ctx: AnalyzerContext) -> list[Finding]:
        commits = ctx.commits
        if not commits:
            return []

        findings: list[Finding] = []
        seen: set[tuple[str, str | None, int | None]] = set()

        for finding in self._scan_commits(commits):
            if finding.dedupe_key in seen:
                continue
            seen.add(finding.dedupe_key)
            findings.append(finding)

        findings.extend(self._author_findings(commits))
        return findings

    def _scan_commits(self, commits: Sequence[CommitInfo]) -> Iterator[Finding]:
        for commit in commits:
            message = commit.message
            if not message.strip():
                continue
            yield from self._secret_in_message(commit, message)
            yield from self._disclosure_findings(commit, message)

    def _secret_in_message(self, commit: CommitInfo, message: str) -> Iterator[Finding]:
        """A literal credential pasted into a commit message."""
        for rule in PROVIDER_RULES:
            if not rule.pattern.search(message):
                continue
            yield Finding(
                rule_id="history.secret-in-commit-message",
                title=f"Credential in commit message ({rule.title.lower()})",
                message=(
                    f"Commit `{commit.short_sha}` has a value matching the "
                    f"{rule.title.lower()} format in its message.\n\n"
                    "A commit message cannot be edited without rewriting history, and it is "
                    "displayed publicly. Treat this credential as compromised."
                ),
                severity=Severity.CRITICAL,
                category=Category.SECRET,
                confidence="high",
                file=f"git commit {commit.short_sha}",
                excerpt=redact(commit.subject)[:200],
                analyzer=self.name,
                suggestion=(
                    f"{rule.remediation} Rewriting the message does not invalidate the value — "
                    "rotate it at the provider first."
                ),
            )
            return

    def _disclosure_findings(self, commit: CommitInfo, message: str) -> Iterator[Finding]:
        has_verb = bool(_LEAK_VERBS.search(message))
        has_noun = bool(_SENSITIVE_NOUNS.search(message))

        # Require a weakness verb AND a sensitive noun before flagging. One alone
        # is far too common in normal engineering prose.
        if has_verb and has_noun:
            yield Finding(
                rule_id="history.message-discloses-weakness",
                title="Commit message describes a security weakness in detail",
                message=(
                    f"Commit `{commit.short_sha}` describes a security problem and names the "
                    "kind of secret or control involved.\n\n"
                    "On a public repository `git log` is readable by anyone, so this doubles as "
                    "a disclosure notice: it tells a reader what was weak, which files to read, "
                    "and roughly when it changed. Write the fix in the code and keep the "
                    "forensic detail in a private tracker."
                ),
                severity=Severity.MEDIUM,
                category=Category.DISCLOSURE,
                confidence="low",
                file=f"git commit {commit.short_sha}",
                excerpt=redact(commit.subject)[:200],
                analyzer=self.name,
                suggestion=(
                    "Prefer a neutral subject such as 'refactor: tighten storage access' or "
                    "'chore: update configuration docs'. Say what changed, not what was broken."
                ),
            )

        for pattern in _DISCLOSURE_PATTERNS:
            if not pattern.pattern.search(message):
                continue
            # The "still exploitable" pattern is only meaningful alongside a
            # sensitive noun; otherwise every "TODO" commit fires.
            if pattern.rule_id == "history.message-describes-live-weakness" and not has_noun:
                continue
            yield Finding(
                rule_id=pattern.rule_id,
                title=pattern.title,
                message=(
                    f"Commit `{commit.short_sha}`: {pattern.explanation}"
                ),
                severity=pattern.severity,
                category=Category.DISCLOSURE,
                confidence="low",
                file=f"git commit {commit.short_sha}",
                excerpt=redact(commit.subject)[:200],
                analyzer=self.name,
                suggestion=(
                    "Reword the message to describe the change neutrally. Note that rewording "
                    "requires a history rewrite and force-push, and does not remove any "
                    "credential already committed — rotate that separately."
                ),
            )

    def _author_findings(self, commits: Sequence[CommitInfo]) -> list[Finding]:
        """Commits authored with a placeholder or localhost email.

        Low severity, but a genuine hygiene signal: it usually means an unconfigured
        machine or a CI bot committing as a real person.
        """
        suspicious: dict[str, str] = {}
        for commit in commits:
            email = commit.author_email.strip().lower()
            if not email:
                continue
            if email.endswith((".local", "localhost", ".localdomain")) or email in {
                "you@example.com", "user@example.com", "root@localhost",
            }:
                suspicious.setdefault(email, commit.short_sha)

        return [
            Finding(
                rule_id="history.placeholder-author-email",
                title="Commits authored with a placeholder email address",
                message=(
                    f"At least one commit (`{sha}`) was authored as `{email}`. That address is a "
                    "default from an unconfigured git installation, so commit attribution for "
                    "this repository is unreliable."
                ),
                severity=Severity.LOW,
                category=Category.MAINTAINABILITY,
                confidence="high",
                file=f"git commit {sha}",
                analyzer=self.name,
                suggestion="Set `git config user.email` on the machine that produced these commits.",
            )
            for email, sha in sorted(suspicious.items())
        ]
