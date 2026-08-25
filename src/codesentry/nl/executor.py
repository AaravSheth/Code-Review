"""Execute a parsed `Intent` against the existing engine.

Kept separate from the parser so parsing stays pure and testable, and separate
from the CLI so the same executor can serve the dashboard's NL box and the MCP
`ask` tool. Nothing here does its own analysis; it only translates an Intent into
the same calls the `scan` command already makes.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from codesentry.config import get_settings
from codesentry.ingest.repo import (
    RepoIngestError,
    clone_repository,
    collect_commits,
    collect_files,
    files_from_paths,
    local_repository,
)
from codesentry.llm.client import LlmConfig
from codesentry.models import ScanMode, ScanResult, ScanStats, Severity
from codesentry.nl.parser import Action, Intent
from codesentry.review.engine import ScanEngine, default_analyzers
from codesentry.security.url_guard import UrlRejected, validate_repo_url

logger = logging.getLogger(__name__)


class ExecutionError(RuntimeError):
    """Raised when an intent cannot be carried out. Message is user-safe."""


@dataclass
class Execution:
    """The outcome of running an intent."""

    intent: Intent
    result: ScanResult | None = None
    #: For EXPLAIN_RULE / LIST_RULES, which produce text rather than findings.
    payload: dict[str, object] | None = None
    scope_description: str = ""


def _llm_config(intent: Intent) -> LlmConfig:
    settings = get_settings()
    if intent.include_llm is False:
        return LlmConfig(provider="none")
    return settings.llm_config()


def _engine(intent: Intent) -> ScanEngine:
    settings = get_settings()
    return ScanEngine(
        analyzers=default_analyzers(
            include_static=intent.include_static is not False,
            include_history=intent.include_history is not False,
        ),
        llm_config=_llm_config(intent),
        min_severity=intent.min_severity or Severity.LOW,
        time_budget_seconds=settings.scan_timeout_seconds,
        llm_max_files=settings.llm_max_files,
        categories=intent.categories or None,
    )


def execute(intent: Intent, root: Path | None = None) -> Execution:
    """Carry out `intent`. Raises `ExecutionError` on user-fixable problems."""
    root = (root or Path.cwd()).resolve()

    if intent.action is Action.LIST_RULES:
        return Execution(intent=intent, payload=_list_rules())

    if intent.action is Action.EXPLAIN_RULE:
        from codesentry.mcp_server import explain_rule_payload

        if not intent.rule_id:
            raise ExecutionError(
                "No rule id found in that request. Try: explain rule inject.os-system"
            )
        return Execution(intent=intent, payload=explain_rule_payload(intent.rule_id))

    if intent.action is Action.SERVE:
        raise ExecutionError("Start the dashboard with: codesentry serve")

    if intent.action is Action.REVIEW_PR:
        raise ExecutionError(
            "Pull-request review runs through its own command: "
            f"codesentry review-pr {intent.pr_slug or 'owner/repo'} {intent.pr_number or 'N'}"
        )

    if intent.action is Action.SCAN_URL:
        return _scan_url(intent)

    if intent.action is Action.SCAN_STAGED:
        return _scan_staged(intent, root)

    return _scan_paths(intent, root)


def _list_rules() -> dict[str, object]:
    from codesentry.analyzers.insecure_patterns import RULES
    from codesentry.analyzers.secrets import PROVIDER_RULES

    return {
        "insecure_patterns": [
            {
                "rule_id": r.rule_id,
                "title": r.title,
                "severity": r.severity.value,
                "category": r.category.value,
            }
            for r in RULES
        ],
        "credentials": [
            {"rule_id": r.rule_id, "title": r.title, "severity": r.severity.value}
            for r in PROVIDER_RULES
        ],
        "total": len(RULES) + len(PROVIDER_RULES),
    }


def _scan_url(intent: Intent) -> Execution:
    try:
        validated = validate_repo_url(intent.url or "")
    except UrlRejected as exc:
        raise ExecutionError(str(exc)) from None

    repo = None
    try:
        repo = clone_repository(validated)
        files = collect_files(repo)
        commits = collect_commits(repo) if intent.include_history is not False else []
        result = _engine(intent).scan(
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
    except RepoIngestError as exc:
        raise ExecutionError(str(exc)) from None
    finally:
        if repo is not None:
            repo.cleanup()

    return Execution(intent=intent, result=result, scope_description=validated.slug)


def _scan_staged(intent: Intent, root: Path) -> Execution:
    from codesentry.vcs.diff import restrict_to_diff
    from codesentry.vcs.local_diff import LocalDiffError, collect_local_diff

    try:
        diff = collect_local_diff(root, scope="staged")
        if not diff.changed:
            diff = collect_local_diff(root, scope="working")
    except LocalDiffError as exc:
        raise ExecutionError(str(exc)) from None

    if not diff.changed:
        raise ExecutionError("Nothing is staged or modified, so there is nothing to review.")

    repo = local_repository(root)
    files = restrict_to_diff(collect_files(repo), diff.changed)
    commits = collect_commits(repo) if intent.include_history is not False else []

    result = _engine(intent).scan(
        files,
        commits=commits,
        root=root,
        mode=ScanMode.DIFF,
        target=repo.target,
        stats=ScanStats(files_discovered=len(files), bytes_scanned=repo.bytes_scanned),
    )
    return Execution(intent=intent, result=result, scope_description=diff.summary())


def _scan_paths(intent: Intent, root: Path) -> Execution:
    repo = local_repository(root)

    if intent.scope_is_whole_repo:
        files = collect_files(repo)
        scope = "whole repository"
    else:
        if not intent.paths:
            raise ExecutionError(
                "No files matched that request."
                + (
                    " Unresolved: " + ", ".join(intent.unresolved)
                    if intent.unresolved
                    else ""
                )
            )
        files = files_from_paths(root, intent.paths, repo)
        if not files:
            raise ExecutionError("None of the named paths could be read as text files.")
        scope = f"{len(files)} file(s)"

    commits = collect_commits(repo) if intent.include_history is not False else []

    result = _engine(intent).scan(
        files,
        commits=commits,
        root=root,
        mode=ScanMode.FULL_REPO,
        target=repo.target,
        stats=ScanStats(
            files_discovered=len(files),
            files_skipped_binary=repo.skipped_binary,
            files_skipped_large=repo.skipped_large,
            bytes_scanned=repo.bytes_scanned,
        ),
    )
    return Execution(intent=intent, result=result, scope_description=scope)
