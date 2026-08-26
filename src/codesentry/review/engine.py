"""Scan orchestration.

Responsibilities:
  * Assemble the analyser set and run each one in isolation, so one crashing
    analyser degrades the report instead of destroying it.
  * Deduplicate: several analysers legitimately flag the same line, and a
    reviewer should see it once.
  * Rank so the most consequential finding is first.
  * Enforce the wall-clock budget, because this runs behind an HTTP request.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Collection, Sequence
from pathlib import Path

from codesentry.analyzers.base import Analyzer, AnalyzerContext
from codesentry.analyzers.dependencies import DependencyAnalyzer
from codesentry.analyzers.git_blobs import GitHistoryBlobScanner
from codesentry.analyzers.git_history import GitHistoryAnalyzer
from codesentry.analyzers.insecure_patterns import InsecurePatternAnalyzer
from codesentry.analyzers.pii import PiiAnalyzer
from codesentry.analyzers.secrets import SecretScanner
from codesentry.analyzers.static_tools import BanditAnalyzer, RuffAnalyzer, SemgrepAnalyzer
from codesentry.llm.client import LlmConfig, LlmReviewer
from codesentry.models import (
    Category,
    CommitInfo,
    Finding,
    RepoTarget,
    ScanMode,
    ScanResult,
    ScanStats,
    Severity,
    SourceFile,
)

logger = logging.getLogger(__name__)


def default_analyzers(*, include_static: bool = True, include_history: bool = True) -> list[Analyzer]:
    """The analyser set, ordered cheapest-first so a timeout still yields the
    highest-value results."""
    analyzers: list[Analyzer] = [
        SecretScanner(),
        InsecurePatternAnalyzer(),
        PiiAnalyzer(),
        DependencyAnalyzer(),
    ]
    if include_history:
        analyzers += [GitHistoryAnalyzer(), GitHistoryBlobScanner()]
    if include_static:
        analyzers += [RuffAnalyzer(), BanditAnalyzer(), SemgrepAnalyzer()]
    return analyzers


class ScanEngine:
    def __init__(
        self,
        analyzers: Sequence[Analyzer] | None = None,
        *,
        llm_config: LlmConfig | Sequence[LlmConfig] | None = None,
        min_severity: Severity = Severity.INFO,
        time_budget_seconds: int = 300,
        llm_max_files: int = 12,
        categories: Collection[Category] | None = None,
    ) -> None:
        self.analyzers = list(analyzers) if analyzers is not None else default_analyzers()
        self.llm = LlmReviewer(llm_config if llm_config is not None else LlmConfig())
        self.min_severity = min_severity
        self.time_budget_seconds = time_budget_seconds
        self.llm_max_files = llm_max_files
        #: When set, only these categories are reported. Used by the
        #: natural-language front-end for requests like "just check for secrets".
        #: Filtering happens at report time, not analyse time, so a focused
        #: request still cannot miss something an analyser already found — it is
        #: a view, not a reduction in coverage.
        self.categories = frozenset(categories) if categories else None

    def scan(
        self,
        files: Sequence[SourceFile],
        *,
        commits: Sequence[CommitInfo] = (),
        root: Path | None = None,
        mode: ScanMode = ScanMode.FULL_REPO,
        target: RepoTarget | None = None,
        stats: ScanStats | None = None,
    ) -> ScanResult:
        started = time.monotonic()
        ctx = AnalyzerContext(
            files=tuple(files), commits=tuple(commits), mode=mode, root=root
        )

        all_findings: list[Finding] = []
        ran: list[str] = []
        skipped: dict[str, str] = {}
        errors: list[str] = []

        for analyzer in self.analyzers:
            elapsed = time.monotonic() - started
            if elapsed > self.time_budget_seconds:
                skipped[analyzer.name] = "skipped: time budget exhausted"
                continue

            available, reason = analyzer.is_available()
            if not available:
                skipped[analyzer.name] = reason
                continue

            try:
                found = analyzer.analyze(ctx)
            except Exception as exc:  # noqa: BLE001 - isolate analyser failures
                logger.exception("analyzer %s failed", analyzer.name)
                errors.append(f"{analyzer.name}: {type(exc).__name__}")
                skipped[analyzer.name] = f"failed: {type(exc).__name__}"
                continue

            ran.append(analyzer.name)
            all_findings.extend(found)

        # --- optional LLM pass ---
        llm_used = False
        if self.llm.enabled and (time.monotonic() - started) < self.time_budget_seconds:
            candidates = self._llm_candidates(ctx)
            if candidates:
                llm_findings, injection_signals = self.llm.review(candidates)
                # used_provider is None when every provider in the chain failed,
                # so this reports what actually happened rather than what was asked.
                if self.llm.used_provider:
                    llm_used = True
                    ran.append(f"llm-reviewer({self.llm.used_provider})")
                else:
                    skipped["llm-reviewer"] = (
                        "all providers failed: " + "; ".join(self.llm.attempts)
                        if self.llm.attempts
                        else "no provider answered"
                    )
                all_findings.extend(llm_findings)
                all_findings.extend(self._injection_findings(injection_signals))
        else:
            # Even without an LLM we still report injection attempts found in content.
            _, signals = self._scan_for_injection(ctx)
            all_findings.extend(self._injection_findings(signals))

        findings = self._finalise(all_findings)

        final_stats = stats or ScanStats()
        final_stats = final_stats.model_copy(
            update={
                "duration_seconds": round(time.monotonic() - started, 2),
                "commits_scanned": len(ctx.commits),
                "files_scanned": len(ctx.text_files()),
            }
        )

        return ScanResult(
            target=target,
            mode=mode,
            findings=findings,
            stats=final_stats,
            analyzers_run=tuple(ran),
            analyzers_skipped=skipped,
            llm_used=llm_used,
            errors=tuple(errors),
        )

    # ------------------------------------------------------------------ helpers

    def _llm_candidates(self, ctx: AnalyzerContext) -> list[SourceFile]:
        """Pick the files most worth spending tokens on.

        Prefers real source over docs and lockfiles, biggest first, since a large
        source file has more room for the logic bugs an LLM is good at spotting.
        """
        source = [
            f for f in ctx.text_files()
            if f.kind.value in {"source", "config"} and len(f.content) > 40
        ]
        source.sort(key=lambda f: len(f.content), reverse=True)
        return source[: self.llm_max_files]

    def _scan_for_injection(self, ctx: AnalyzerContext) -> tuple[None, list[str]]:
        from codesentry.llm.sanitizer import detect_injection

        signals: list[str] = []
        for file in ctx.text_files():
            for name in detect_injection(file.content):
                signals.append(f"{file.path}:{name}")
        return None, signals

    def _injection_findings(self, signals: Sequence[str]) -> list[Finding]:
        """Report content that tries to manipulate an automated reviewer.

        Worth flagging in its own right: a repository containing text aimed at an
        LLM reviewer is either deliberately hostile or has been tampered with.
        """
        by_file: dict[str, list[str]] = {}
        for signal in signals:
            path, _, name = signal.rpartition(":")
            by_file.setdefault(path or "(unknown)", []).append(name)

        findings: list[Finding] = []
        for path, names in by_file.items():
            unique = sorted(set(names))
            findings.append(
                Finding(
                    rule_id="llm.prompt-injection-attempt",
                    title="Content appears crafted to manipulate an AI reviewer",
                    message=(
                        f"`{path}` contains text matching known prompt-injection patterns "
                        f"({', '.join(unique)}).\n\n"
                        "This is indirect prompt injection (OWASP LLM01): instructions hidden in "
                        "data that an AI tool will ingest, intended to make it approve code or "
                        "suppress findings. The scanner neutralised the text before any model saw "
                        "it, and the deterministic analysers are unaffected because they cannot be "
                        "argued with.\n\n"
                        "Treat the presence of such text as a strong signal in itself."
                    ),
                    severity=Severity.HIGH,
                    category=Category.SECURITY,
                    confidence="medium",
                    file=path,
                    analyzer="injection-detector",
                    suggestion=(
                        "Inspect this content manually. If the repository is not yours, do not "
                        "trust automated approval of it."
                    ),
                    references=("https://genai.owasp.org/llmrisk/llm01-prompt-injection/",),
                )
            )
        return findings

    def _finalise(self, findings: Sequence[Finding]) -> tuple[Finding, ...]:
        """Deduplicate, filter by severity and category, and rank."""
        best: dict[tuple[str, str | None, int | None], Finding] = {}
        for finding in findings:
            if finding.severity.rank < self.min_severity.rank:
                continue
            if self.categories is not None and finding.category not in self.categories:
                continue
            key = finding.dedupe_key
            existing = best.get(key)
            # Keep the more severe duplicate; break ties on confidence.
            if existing is None or _priority(finding) > _priority(existing):
                best[key] = finding

        ordered = sorted(best.values(), key=_sort_key)
        return tuple(ordered)


_CONFIDENCE_RANK = {"high": 2, "medium": 1, "low": 0}


def _priority(finding: Finding) -> tuple[int, int]:
    return (finding.severity.rank, _CONFIDENCE_RANK.get(finding.confidence, 0))


def _sort_key(finding: Finding) -> tuple[int, int, str, int]:
    # Severity desc, confidence desc, then stable by path/line.
    return (
        -finding.severity.rank,
        -_CONFIDENCE_RANK.get(finding.confidence, 0),
        finding.file or "",
        finding.line or 0,
    )
