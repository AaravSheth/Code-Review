"""Git history blob scanner.

Scanning only the working tree gives a false sense of safety. Consider the normal
sequence of events after someone notices a committed credential:

    commit A   adds DEPLOYMENT_GUIDE.md containing a live password
    commit B   "remove credentials from docs"   <- looks fixed
    HEAD       the file is clean

A working-tree scanner reports zero findings at HEAD. But git is append-only: the
blob from commit A is still in the object database and still fetchable by anyone
who clones the repository. The credential is fully exposed and the scan says the
repository is clean — the worst possible outcome for a security tool.

So this analyser walks the objects reachable from history and scans blobs that no
longer exist at HEAD. It reuses the same detectors as the working-tree scan, so
coverage is identical; only the source of the bytes differs.

Cost control: `git rev-list --objects` on a large repository returns a lot. We
bound the number of blobs inspected and skip anything already scanned at HEAD,
since duplicating those findings adds noise without adding information.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Final

from codesentry.analyzers.base import Analyzer, AnalyzerContext
from codesentry.analyzers.secrets import PROVIDER_RULES, _is_safe_value
from codesentry.models import Category, Finding, Severity
from codesentry.security.redaction import fingerprint, preview, redact
from codesentry.security.sandbox import run_tool

MAX_BLOBS = 1200
MAX_BLOB_BYTES = 512 * 1024

# Only inspect paths where credentials realistically appear. Scanning every
# historical blob of a big repo is too slow for an interactive service.
_INTERESTING_PATH: Final[re.Pattern[str]] = re.compile(
    r"(?i)\.(?:md|markdown|txt|rst|env|ya?ml|toml|ini|cfg|conf|json|sql|sh|bash|"
    r"py|ts|tsx|js|jsx|properties|tf|tfvars|dockerfile|pem|key)$|"
    r"(?:^|/)(?:\.env|dockerfile|makefile|procfile)(?:\.|$)"
)

_SKIP_PATH: Final[re.Pattern[str]] = re.compile(
    r"(?i)(?:^|/)(?:node_modules|vendor|dist|build|\.min\.)|"
    r"(?:package-lock\.json|yarn\.lock|pnpm-lock\.yaml|poetry\.lock|go\.sum)$"
)


class GitHistoryBlobScanner(Analyzer):
    """Finds credentials that survive in git history but not at HEAD."""

    name = "git-history-secrets"
    description = "Scans deleted/older file versions in git history for credentials"

    def is_available(self) -> tuple[bool, str]:
        from codesentry.security.sandbox import tool_available

        if not tool_available("git"):
            return False, "git is not installed"
        return True, ""

    def analyze(self, ctx: AnalyzerContext) -> list[Finding]:
        root = ctx.root
        if root is None or not (root / ".git").exists():
            return []

        # Deduplicate against the working tree by VALUE, not by path.
        #
        # Filtering on "is this path still at HEAD?" would skip the single most
        # important case, and the one this module's docstring describes: the file
        # still exists, the credential was edited out of it. That is what happens
        # every time someone notices a committed secret and removes it. Keying on
        # the value instead means a still-live secret is reported and a genuinely
        # duplicated one is not.
        head_contents = tuple(f.content for f in ctx.files if f.content)
        findings: list[Finding] = []
        seen_groups: set[tuple[str, str]] = set()

        for blob_sha, path in self._candidate_blobs(root):
            content = self._read_blob(root, blob_sha)
            if content is None:
                continue

            for finding, raw in self._scan_blob(path, blob_sha, content):
                # Present at HEAD => the working-tree scan already reports it.
                if any(raw in text for text in head_contents):
                    continue
                key = (finding.rule_id, finding.group or "")
                if key in seen_groups:
                    continue
                seen_groups.add(key)
                findings.append(finding)

        return findings

    def _candidate_blobs(self, root) -> Iterator[tuple[str, str]]:  # type: ignore[no-untyped-def]
        """Yield (blob_sha, path) pairs from history, newest first.

        `--objects` is what appends the path after each blob sha, and the path is
        required both to filter by extension and to report a useful location. Do
        NOT add `--no-object-names` here: it suppresses exactly those paths, which
        silently reduces this analyser to zero findings on git >= 2.24.
        """
        result = run_tool(["git", "rev-list", "--objects", "--all"], cwd=root, timeout=45)
        if result.returncode != 0:
            return

        count = 0
        for raw in result.stdout.splitlines():
            line = raw.strip()
            if not line:
                continue
            parts = line.split(" ", 1)
            sha = parts[0]
            path = parts[1] if len(parts) > 1 else ""
            if not path or len(sha) < 7:
                continue
            if _SKIP_PATH.search(path) or not _INTERESTING_PATH.search(path):
                continue
            count += 1
            if count > MAX_BLOBS:
                return
            yield sha, path

    def _read_blob(self, root, sha: str) -> str | None:  # type: ignore[no-untyped-def]
        result = run_tool(["git", "cat-file", "-p", sha], cwd=root, timeout=15)
        if result.returncode != 0 or not result.stdout:
            return None
        if len(result.stdout) > MAX_BLOB_BYTES:
            return result.stdout[:MAX_BLOB_BYTES]
        return result.stdout

    def _scan_blob(self, path: str, sha: str, content: str) -> Iterator[tuple[Finding, str]]:
        """Yield (finding, matched_value). The caller needs the raw value to
        decide whether the secret still exists at HEAD."""
        for rule in PROVIDER_RULES:
            match = rule.pattern.search(content)
            if not match:
                continue
            raw = match.group(1) if match.groups() and match.group(1) else match.group(0)
            if _is_safe_value(raw):
                continue

            line_no = content[: match.start()].count("\n") + 1
            excerpt = content.splitlines()[line_no - 1] if line_no <= len(content.splitlines()) else ""

            yield Finding(
                rule_id=f"history.{rule.rule_id.removeprefix('secret.')}",
                title=f"{rule.title} still recoverable from git history",
                message=(
                    f"This credential is absent from the current checkout, but the historical "
                    f"version of `{path}` (blob `{sha[:8]}`) still contains it "
                    f"(`{preview(raw)}`, group `{fingerprint(raw)}`).\n\n"
                    "This is the most commonly missed exposure. Deleting a secret in a follow-up "
                    "commit makes it disappear from the current checkout while leaving the old blob "
                    "fully readable to anyone who clones the repository. A scanner that only reads "
                    "the working tree would call this repository clean.\n\n"
                    "Rotating the credential is what actually resolves it — rewriting history alone "
                    "does not, because clones and forks already made retain the object."
                ),
                severity=Severity.CRITICAL if rule.severity is Severity.CRITICAL else Severity.HIGH,
                category=Category.SECRET,
                confidence="high",
                file=f"{path} @ {sha[:8]}",
                line=line_no,
                excerpt=redact(excerpt.strip())[:200],
                analyzer=self.name,
                suggestion=(
                    f"{rule.remediation} After rotating, consider rewriting history with "
                    "`git filter-repo` and making the repository private if it is not already."
                ),
                group=fingerprint(raw),
            ), raw
            return
