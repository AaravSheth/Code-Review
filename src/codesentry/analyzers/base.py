"""The analyser contract.

Every analyser receives the same `AnalyzerContext` and returns `Finding`s. That
uniformity lets the engine run them independently, isolate a crash in one, and
merge results without special-casing.

The context carries the whole repository, so the same analyser works for a full
repository scan and for a pull-request diff. `SourceFile.can_report()` decides
whether a hit on a given line is in scope, which is the only place the two modes
differ.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path

from codesentry.models import CommitInfo, Finding, ScanMode, SourceFile


@dataclass(frozen=True)
class AnalyzerContext:
    """Read-only input handed to every analyser."""

    files: tuple[SourceFile, ...] = ()
    commits: tuple[CommitInfo, ...] = ()
    mode: ScanMode = ScanMode.FULL_REPO
    #: Filesystem root of the clone. Data only — nothing here is ever executed.
    root: Path | None = None
    metadata: dict[str, str] = field(default_factory=dict)

    def text_files(self) -> tuple[SourceFile, ...]:
        return tuple(f for f in self.files if not f.is_binary and f.content)

    def files_for_language(self, *languages: str) -> tuple[SourceFile, ...]:
        wanted = {lang.lower() for lang in languages}
        return tuple(f for f in self.text_files() if f.language in wanted)

    @property
    def total_lines(self) -> int:
        return sum(f.content.count("\n") + 1 for f in self.files if f.content)


class Analyzer(ABC):
    """Base class for all analysers."""

    #: Stable identifier shown in reports and in skip messages.
    name: str = "unnamed"

    #: Human-readable one-liner for the dashboard.
    description: str = ""

    def is_available(self) -> tuple[bool, str]:
        """Return (available, reason_if_unavailable).

        Overridden by analysers that shell out to an optional binary, so a missing
        tool degrades to "skipped" rather than failing the whole scan.
        """
        return True, ""

    @abstractmethod
    def analyze(self, ctx: AnalyzerContext) -> list[Finding]:
        """Inspect the context and return findings. Must not raise on bad input."""
        raise NotImplementedError
