"""Core domain models.

One vocabulary shared by every layer: ingestion produces `SourceFile`s, analysers
turn those into `Finding`s, and the engine collects them into a `ScanResult` that
the dashboard, the CLI and the SARIF exporter all render from.

Two scan modes are supported by the *same* analysers:

  FULL_REPO  — every eligible file is scanned end to end. This is the default for
               the hosted dashboard: you give it a repository, it reads everything
               including documentation, SQL, test fixtures and config.
  DIFF       — only lines added by a pull request are reported on, so CI comments
               stay actionable.

`SourceFile.reportable_lines` is what makes that work: analysers always walk the
whole file, then ask whether a given line is in scope before emitting a finding.
"""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field, computed_field, field_validator


class Severity(str, Enum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"

    @property
    def rank(self) -> int:
        return _SEVERITY_RANK[self]


_SEVERITY_RANK: dict[Severity, int] = {
    Severity.INFO: 0,
    Severity.LOW: 1,
    Severity.MEDIUM: 2,
    Severity.HIGH: 3,
    Severity.CRITICAL: 4,
}

SEVERITY_ORDER: tuple[Severity, ...] = (
    Severity.CRITICAL,
    Severity.HIGH,
    Severity.MEDIUM,
    Severity.LOW,
    Severity.INFO,
)


class Category(str, Enum):
    SECRET = "secret"
    SECURITY = "security"
    PRIVACY = "privacy"          # personal data committed to the repo
    DISCLOSURE = "disclosure"    # commit messages / docs revealing internals
    DEPENDENCY = "dependency"
    BUG = "bug"
    STYLE = "style"
    MAINTAINABILITY = "maintainability"


Confidence = Literal["high", "medium", "low"]


class ScanMode(str, Enum):
    FULL_REPO = "full_repo"
    DIFF = "diff"


class Finding(BaseModel):
    """One reviewable issue."""

    model_config = {"frozen": True}

    rule_id: str
    title: str
    message: str
    severity: Severity
    category: Category
    confidence: Confidence = "medium"

    file: str | None = None
    line: int | None = None
    #: The offending line with secrets already redacted. Safe to render publicly.
    excerpt: str | None = None

    analyzer: str = "unknown"
    suggestion: str | None = None
    references: tuple[str, ...] = ()
    #: Non-reversible id grouping repeats of the same underlying secret.
    group: str | None = None

    @field_validator("line")
    @classmethod
    def _line_positive(cls, v: int | None) -> int | None:
        if v is not None and v < 1:
            raise ValueError("line must be >= 1")
        return v

    @property
    def dedupe_key(self) -> tuple[str, str | None, int | None]:
        return (self.rule_id, self.file, self.line)

    def location(self) -> str:
        if self.file and self.line:
            return f"{self.file}:{self.line}"
        return self.file or "(repository)"


class FileKind(str, Enum):
    SOURCE = "source"
    CONFIG = "config"
    DOCS = "docs"
    DATA = "data"
    TEST = "test"
    LOCKFILE = "lockfile"
    BINARY = "binary"


class SourceFile(BaseModel):
    """A single file to scan.

    Holds full text so analysers can reason about multi-line constructs. Binary and
    oversized files carry empty content and are flagged instead of read.
    """

    model_config = {"frozen": True}

    path: str
    content: str = ""
    kind: FileKind = FileKind.SOURCE
    size_bytes: int = 0
    is_binary: bool = False
    truncated: bool = False
    #: None => every line is reportable (full-repo scan).
    #: A set => only these line numbers may be reported (diff scan).
    reportable_lines: frozenset[int] | None = None

    def lines(self) -> list[tuple[int, str]]:
        """1-indexed (lineno, text) pairs."""
        return list(enumerate(self.content.splitlines(), start=1))

    def can_report(self, line: int | None) -> bool:
        if self.reportable_lines is None:
            return True
        if line is None:
            return True
        return line in self.reportable_lines

    @property
    def language(self) -> str:
        name = self.path.rsplit("/", 1)[-1].lower()
        if name in _LANGUAGE_BY_FILENAME:
            return _LANGUAGE_BY_FILENAME[name]
        suffix = name.rsplit(".", 1)[-1] if "." in name else ""
        return _LANGUAGE_BY_SUFFIX.get(suffix, "unknown")

    @property
    def is_test(self) -> bool:
        low = self.path.lower()
        return (
            self.kind is FileKind.TEST
            or "/test" in low
            or low.startswith("test")
            or "/tests/" in low
            or "__tests__" in low
            or "/spec/" in low
            or ".test." in low
            or ".spec." in low
            or low.endswith("_test.py")
            or low.startswith("test_")
        )


_LANGUAGE_BY_SUFFIX: dict[str, str] = {
    "py": "python", "pyi": "python",
    "ts": "typescript", "tsx": "typescript", "mts": "typescript", "cts": "typescript",
    "js": "javascript", "jsx": "javascript", "mjs": "javascript", "cjs": "javascript",
    "sql": "sql",
    "sh": "shell", "bash": "shell", "zsh": "shell",
    "yml": "yaml", "yaml": "yaml",
    "json": "json", "jsonc": "json",
    "toml": "toml", "ini": "ini", "cfg": "ini", "conf": "ini",
    "env": "dotenv",
    "md": "markdown", "mdx": "markdown", "rst": "markdown", "txt": "text",
    "html": "html", "htm": "html", "vue": "vue", "svelte": "svelte",
    "css": "css", "scss": "css",
    "go": "go", "rs": "rust", "java": "java", "kt": "kotlin",
    "rb": "ruby", "php": "php", "cs": "csharp", "swift": "swift",
    "c": "c", "h": "c", "cpp": "cpp", "hpp": "cpp",
    "tf": "terraform", "tfvars": "terraform",
    "dockerfile": "dockerfile",
    "csv": "csv", "tsv": "csv", "xml": "xml",
    "properties": "properties",
}

_LANGUAGE_BY_FILENAME: dict[str, str] = {
    "dockerfile": "dockerfile",
    "makefile": "makefile",
    ".env": "dotenv",
    ".env.local": "dotenv",
    ".env.production": "dotenv",
    ".gitignore": "text",
    "requirements.txt": "requirements",
}


class CommitInfo(BaseModel):
    """A commit, used for scanning messages and author metadata."""

    model_config = {"frozen": True}

    sha: str
    author_name: str = ""
    author_email: str = ""
    date: str = ""
    subject: str = ""
    body: str = ""

    @property
    def message(self) -> str:
        return f"{self.subject}\n{self.body}".strip()

    @property
    def short_sha(self) -> str:
        return self.sha[:8]


class RepoTarget(BaseModel):
    """What is being scanned, and where it came from."""

    model_config = {"frozen": True}

    url: str | None = None
    owner: str | None = None
    name: str | None = None
    ref: str | None = None
    default_branch: str | None = None
    commit_count: int = 0
    is_public: bool | None = None

    @property
    def slug(self) -> str:
        if self.owner and self.name:
            return f"{self.owner}/{self.name}"
        return self.name or self.url or "(local)"


class ScanStats(BaseModel):
    files_discovered: int = 0
    files_scanned: int = 0
    files_skipped_binary: int = 0
    files_skipped_large: int = 0
    files_skipped_ignored: int = 0
    bytes_scanned: int = 0
    commits_scanned: int = 0
    duration_seconds: float = 0.0


class ScanResult(BaseModel):
    """Everything produced for one scan."""

    target: RepoTarget | None = None
    mode: ScanMode = ScanMode.FULL_REPO
    findings: tuple[Finding, ...] = ()
    stats: ScanStats = Field(default_factory=ScanStats)
    analyzers_run: tuple[str, ...] = ()
    analyzers_skipped: dict[str, str] = Field(default_factory=dict)
    llm_used: bool = False
    errors: tuple[str, ...] = ()

    def counts(self) -> dict[Severity, int]:
        out: dict[Severity, int] = dict.fromkeys(Severity, 0)
        for f in self.findings:
            out[f.severity] += 1
        return out

    def by_category(self) -> dict[Category, int]:
        out: dict[Category, int] = dict.fromkeys(Category, 0)
        for f in self.findings:
            out[f.category] += 1
        return out

    def at_or_above(self, minimum: Severity) -> tuple[Finding, ...]:
        return tuple(f for f in self.findings if f.severity.rank >= minimum.rank)

    @property
    def worst_severity(self) -> Severity | None:
        if not self.findings:
            return None
        return max((f.severity for f in self.findings), key=lambda s: s.rank)

    # `computed_field`, not a plain property: these must survive model_dump() or
    # every JSON consumer (the dashboard included) sees them as undefined.
    @computed_field  # type: ignore[prop-decorator]
    @property
    def risk_score(self) -> int:
        """0-100. Weighted so a single critical dominates a pile of style nits."""
        weights = {
            Severity.CRITICAL: 40,
            Severity.HIGH: 15,
            Severity.MEDIUM: 5,
            Severity.LOW: 1,
            Severity.INFO: 0,
        }
        total = sum(weights[f.severity] for f in self.findings)
        return min(100, total)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def grade(self) -> str:
        score = self.risk_score
        if score == 0:
            return "A"
        if score < 10:
            return "B"
        if score < 25:
            return "C"
        if score < 50:
            return "D"
        return "F"
