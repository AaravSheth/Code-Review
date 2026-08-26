"""MCP server, so an AI coding agent can call the scanner as a tool.

Exposes three tools over stdio:

  * `scan_directory`        — scan a local path
  * `scan_repository_url`   — scan a public repository URL
  * `explain_rule`          — describe one rule, with no scan

Design notes specific to being an agent tool rather than a CLI:

  * Output is JSON-serialisable and *compact*. An agent pays for every token, so
    findings are trimmed to the fields needed to act, and capped in number. A
    3000-finding dump would blow the agent's context and make the tool useless.
  * `scan_directory` is allowed here, unlike over HTTP, because an MCP server runs
    locally under the user's own account with their own privileges. It is not a
    remote attack surface. Paths are still resolved and checked to be directories.
  * The LLM pass is OFF by default for these tools. The caller is already a
    capable model; paying a second model to re-read the same code is waste. The
    deterministic analysers are what the agent cannot do itself.
  * Errors are returned as structured payloads, not raised. An exception across
    the MCP boundary is far less useful to an agent than `{"error": "..."}`.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from codesentry import __version__
from codesentry.config import get_settings
from codesentry.ingest.repo import (
    RepoIngestError,
    clone_repository,
    collect_commits,
    collect_files,
    local_repository,
)
from codesentry.llm.client import LlmConfig
from codesentry.models import Finding, ScanMode, ScanResult, ScanStats, Severity
from codesentry.review.engine import ScanEngine, default_analyzers
from codesentry.security.url_guard import UrlRejected, validate_repo_url

logger = logging.getLogger(__name__)

#: Cap findings returned to an agent. Ordered worst-first, so a truncated list
#: still contains everything that matters.
MAX_FINDINGS_RETURNED = 60


def _finding_payload(finding: Finding) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "rule_id": finding.rule_id,
        "title": finding.title,
        "severity": finding.severity.value,
        "category": finding.category.value,
        "confidence": finding.confidence,
        "location": finding.location(),
        "analyzer": finding.analyzer,
    }
    if finding.excerpt:
        payload["excerpt"] = finding.excerpt
    if finding.suggestion:
        payload["suggestion"] = finding.suggestion
    if finding.message:
        payload["message"] = finding.message[:600]
    return payload


def _result_payload(result: ScanResult) -> dict[str, Any]:
    findings = result.findings[:MAX_FINDINGS_RETURNED]
    return {
        "target": result.target.slug if result.target else "(local)",
        "grade": result.grade,
        "risk_score": result.risk_score,
        "worst_severity": result.worst_severity.value if result.worst_severity else None,
        "counts": {s.value: n for s, n in result.counts().items() if n},
        "finding_count": len(result.findings),
        "findings_returned": len(findings),
        "truncated": len(findings) < len(result.findings),
        "findings": [_finding_payload(f) for f in findings],
        "stats": {
            "files_scanned": result.stats.files_scanned,
            "commits_scanned": result.stats.commits_scanned,
            "duration_seconds": result.stats.duration_seconds,
        },
        "analyzers_run": list(result.analyzers_run),
        "analyzers_skipped": result.analyzers_skipped,
    }


def _severity(name: str) -> Severity:
    try:
        return Severity(name.lower())
    except ValueError:
        return Severity.LOW


def _scan(
    *,
    url: str | None,
    path: str | None,
    ref: str | None,
    min_severity: str,
    include_static: bool,
    include_history: bool,
    include_llm: bool,
) -> dict[str, Any]:
    settings = get_settings()
    llm_config = settings.llm_config() if include_llm else LlmConfig(provider="none")

    repo = None
    try:
        if url:
            repo = clone_repository(validate_repo_url(url), ref=ref)
        else:
            target = Path(path or ".").expanduser().resolve()
            if not target.is_dir():
                return {"error": f"Not a directory: {target}"}
            repo = local_repository(target)

        files = collect_files(repo)
        commits = collect_commits(repo) if include_history else []

        engine = ScanEngine(
            analyzers=default_analyzers(
                include_static=include_static, include_history=include_history
            ),
            llm_config=llm_config,
            min_severity=_severity(min_severity),
            time_budget_seconds=settings.scan_timeout_seconds,
            llm_max_files=settings.llm_max_files,
        )
        result = engine.scan(
            files,
            commits=commits,
            root=repo.root,
            mode=ScanMode.FULL_REPO,
            target=repo.target,
            stats=ScanStats(
                files_discovered=len(files),
                files_skipped_binary=repo.skipped_binary,
                files_skipped_large=repo.skipped_large,
                bytes_scanned=repo.bytes_scanned,
            ),
        )
        return _result_payload(result)
    except UrlRejected as exc:
        return {"error": f"URL rejected: {exc}"}
    except RepoIngestError as exc:
        return {"error": f"Could not read repository: {exc}"}
    except Exception as exc:  # noqa: BLE001 - never break the MCP transport
        logger.exception("mcp scan failed")
        return {"error": f"Scan failed: {type(exc).__name__}"}
    finally:
        if repo is not None:
            repo.cleanup()


def explain_rule_payload(rule_id: str) -> dict[str, Any]:
    """Look a rule up across every rule table."""
    from codesentry.analyzers.insecure_patterns import RULES
    from codesentry.analyzers.secrets import PROVIDER_RULES

    wanted = rule_id.strip()
    for rule in RULES:
        if rule.rule_id == wanted:
            return {
                "rule_id": rule.rule_id,
                "title": rule.title,
                "severity": rule.severity.value,
                "category": rule.category.value,
                "confidence": rule.confidence,
                "explanation": rule.message,
                "remediation": rule.suggestion,
                "cwe": rule.cwe,
                "references": list(rule.references),
                "languages": sorted(rule.languages) if rule.languages else ["all"],
                "kind": "insecure-pattern",
            }
    for secret_rule in PROVIDER_RULES:
        if secret_rule.rule_id == wanted:
            return {
                "rule_id": secret_rule.rule_id,
                "title": secret_rule.title,
                "severity": secret_rule.severity.value,
                "remediation": secret_rule.remediation,
                "kind": "credential",
            }

    known = sorted([r.rule_id for r in RULES] + [r.rule_id for r in PROVIDER_RULES])
    close = [r for r in known if wanted and wanted.split(".")[0] in r][:12]
    return {
        "error": f"Unknown rule {rule_id!r}.",
        "did_you_mean": close or known[:12],
        "rule_count": len(known),
    }


def build_server() -> Any:
    """Construct the FastMCP server with tools registered."""
    try:
        from mcp.server.fastmcp import FastMCP
    except ImportError as exc:  # pragma: no cover
        raise ImportError(
            "The MCP extra is not installed. Run: pip install 'codesentry[mcp]'"
        ) from exc

    server = FastMCP(
        "codesentry",
        instructions=(
            f"CodeSentry {__version__} — security-first code review. Scans whole "
            "repositories including git history, commit messages, docs and test "
            "fixtures, not just the current diff. Use scan_directory before "
            "committing, scan_repository_url to audit a third-party project, and "
            "explain_rule to understand a finding. Never executes scanned code."
        ),
    )

    @server.tool()
    def scan_directory(
        path: str = ".",
        min_severity: str = "low",
        include_static: bool = True,
        include_history: bool = True,
        include_llm: bool = False,
    ) -> dict[str, Any]:
        """Scan a local directory for security issues, secrets and PII.

        Scans every file plus git history, not just uncommitted changes. Use this
        before committing, before opening a pull request, or when asked to audit
        a project.

        Args:
            path: Directory to scan. Defaults to the current directory.
            min_severity: One of critical, high, medium, low, info.
            include_static: Also run ruff, bandit and semgrep if installed.
            include_history: Also scan git commit messages and historical blobs.
            include_llm: Also run CodeSentry's own LLM pass. Usually unnecessary.
        """
        return _scan(
            url=None,
            path=path,
            ref=None,
            min_severity=min_severity,
            include_static=include_static,
            include_history=include_history,
            include_llm=include_llm,
        )

    @server.tool()
    def scan_repository_url(
        url: str,
        ref: str | None = None,
        min_severity: str = "low",
        include_static: bool = True,
        include_history: bool = True,
        include_llm: bool = False,
    ) -> dict[str, Any]:
        """Scan a public repository by URL, without cloning it yourself.

        Accepts `owner/repo` or a full https URL on github, gitlab, bitbucket,
        codeberg or sr.ht. The repository is cloned to a temp directory, read,
        and deleted. Nothing in it is ever executed.

        Args:
            url: Repository URL or owner/repo shorthand.
            ref: Branch or tag. Defaults to the repository's default branch.
            min_severity: One of critical, high, medium, low, info.
            include_static: Also run ruff, bandit and semgrep if installed.
            include_history: Also scan git commit messages and historical blobs.
            include_llm: Also run CodeSentry's own LLM pass. Usually unnecessary.
        """
        return _scan(
            url=url,
            path=None,
            ref=ref,
            min_severity=min_severity,
            include_static=include_static,
            include_history=include_history,
            include_llm=include_llm,
        )

    @server.tool()
    def explain_rule(rule_id: str) -> dict[str, Any]:
        """Explain one detection rule: why it matters and how to fix it.

        Call this after a scan when you need the reasoning behind a finding, or
        to decide whether a low-confidence finding is a real problem.

        Args:
            rule_id: A rule id from a finding, e.g. `injection.sql-fstring`.
        """
        return explain_rule_payload(rule_id)

    return server


def run() -> None:
    """Entry point for `codesentry mcp`. Serves over stdio."""
    # stdio is the MCP transport, so logs MUST go to stderr. A stray print to
    # stdout corrupts the protocol framing and the client disconnects.
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    build_server().run()


if __name__ == "__main__":
    run()
