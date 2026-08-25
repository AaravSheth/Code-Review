"""Dependency and supply-chain checks.

Deliberately scoped to what can be determined from manifests alone, with no
network calls and without installing anything. Resolving real CVEs requires a
vulnerability database; that is a separate concern and is noted in the README as
future work rather than half-implemented here.

What this does catch is the class of supply-chain risk visible in the manifest
itself: unpinned versions, dependencies fetched over plain HTTP or straight from a
git branch, and install-time script hooks.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Final

from codesentry.analyzers.base import Analyzer, AnalyzerContext
from codesentry.models import Category, Finding, Severity, SourceFile
from codesentry.security.redaction import redact

_MANIFESTS: Final[frozenset[str]] = frozenset(
    {
        "requirements.txt", "requirements-dev.txt", "pyproject.toml", "setup.py",
        "Pipfile", "package.json", "Gemfile", "composer.json", "go.mod", "Cargo.toml",
    }
)

_INSECURE_URL: Final[re.Pattern[str]] = re.compile(r"http://[^\s\"'`,)]+")
_GIT_DEPENDENCY: Final[re.Pattern[str]] = re.compile(
    r"(?i)(?:git\+https?://|github:|git://)[^\s\"',)]+(?!#[0-9a-f]{40})"
)
_UNPINNED_PY: Final[re.Pattern[str]] = re.compile(
    r"^(?!#)\s*([A-Za-z0-9._\-]+)\s*(?:\[[^\]]*\])?\s*(?:>=|>|\*)?\s*$"
)
_WILDCARD_NPM: Final[re.Pattern[str]] = re.compile(
    r"\"([^\"]+)\"\s*:\s*\"(\*|latest|>=?[^\"]*|\^0\.0\.[^\"]*)\""
)
_INSTALL_HOOK: Final[re.Pattern[str]] = re.compile(
    r"\"(preinstall|install|postinstall|prepare)\"\s*:"
)


class DependencyAnalyzer(Analyzer):
    """Flags supply-chain risk visible in dependency manifests."""

    name = "dependency-audit"
    description = "Checks manifests for unpinned, insecure or script-executing dependencies"

    def analyze(self, ctx: AnalyzerContext) -> list[Finding]:
        findings: list[Finding] = []
        for file in ctx.text_files():
            name = file.path.rsplit("/", 1)[-1]
            if name not in _MANIFESTS:
                continue
            findings.extend(self._scan(file, name))
        return findings

    def _scan(self, file: SourceFile, name: str) -> Iterator[Finding]:
        for lineno, text in file.lines():
            if not file.can_report(lineno):
                continue
            stripped = text.strip()
            if not stripped or stripped.startswith("#"):
                continue

            if match := _INSECURE_URL.search(text):
                url = match.group(0)
                # localhost over http is a normal dev convenience.
                if not re.search(r"(?i)://(?:localhost|127\.0\.0\.1|0\.0\.0\.0)", url):
                    yield self._finding(
                        "dependency.insecure-transport",
                        "Dependency fetched over plain HTTP",
                        f"`{url[:80]}` is fetched over unencrypted HTTP, so a network attacker can "
                        "substitute the package contents in transit.",
                        Severity.HIGH, "high", file, lineno, text,
                        "Use https, or fetch from the registry with an integrity hash.",
                    )

            if match := _GIT_DEPENDENCY.search(text):
                if not re.search(r"#[0-9a-f]{40}", text):
                    yield self._finding(
                        "dependency.unpinned-git-source",
                        "Dependency installed from a git ref, not pinned to a commit",
                        f"`{match.group(0)[:80]}` resolves to whatever that branch or tag points at "
                        "when the install runs, so the code you ship can change without any change "
                        "to your repository.",
                        Severity.MEDIUM, "high", file, lineno, text,
                        "Pin to a full 40-character commit SHA, or publish to a registry.",
                    )

            if name == "package.json":
                if _INSTALL_HOOK.search(text):
                    yield self._finding(
                        "dependency.install-script-hook",
                        "Package defines an install-time script",
                        "`preinstall`/`postinstall` scripts execute automatically during "
                        "`npm install`, including in CI. This is the primary execution vector for "
                        "malicious packages.",
                        Severity.MEDIUM, "medium", file, lineno, text,
                        "Avoid install hooks. In CI use `npm ci --ignore-scripts` where feasible.",
                    )
                for dep_match in _WILDCARD_NPM.finditer(text):
                    dep, spec = dep_match.group(1), dep_match.group(2)
                    if dep in {"name", "version", "description", "license", "main", "types"}:
                        continue
                    if spec in {"*", "latest"}:
                        yield self._finding(
                            "dependency.wildcard-version",
                            f"`{dep}` has no version constraint",
                            f"`{dep}` is specified as `{spec}`, so a future release — including a "
                            "compromised one — is installed automatically with no review.",
                            Severity.MEDIUM, "high", file, lineno, text,
                            "Pin a version range you have reviewed and commit a lockfile.",
                        )

            if name.startswith("requirements") and _UNPINNED_PY.match(text):
                package = _UNPINNED_PY.match(text)
                if package and package.group(1).lower() not in {"-r", "-e"}:
                    yield self._finding(
                        "dependency.unpinned-version",
                        f"`{package.group(1)}` is not pinned to a version",
                        f"`{package.group(1)}` has no version constraint, so builds are not "
                        "reproducible and a malicious future release is pulled in silently.",
                        Severity.LOW, "high", file, lineno, text,
                        "Pin with `==` and manage upgrades deliberately, or use a lockfile.",
                    )

    def _finding(
        self, rule_id: str, title: str, message: str, severity: Severity,
        confidence: str, file: SourceFile, line: int, text: str, suggestion: str,
    ) -> Finding:
        return Finding(
            rule_id=rule_id,
            title=title,
            message=message,
            severity=severity,
            category=Category.DEPENDENCY,
            confidence=confidence,  # type: ignore[arg-type]
            file=file.path,
            line=line,
            excerpt=redact(text.strip())[:200],
            analyzer=self.name,
            suggestion=suggestion,
        )
