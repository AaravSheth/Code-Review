"""Wrappers around established static analysers.

Rationale: do not reimplement what mature tools already do well. Bandit knows the
Python security rules, Ruff knows the correctness lints, Semgrep carries a large
community rule registry. Our own analysers cover what they miss — cross-language
secrets, personal data, git history, and the LLM's reasoning about logic.

Every wrapper degrades gracefully. A missing binary is reported as "skipped" with
a reason rather than failing the scan, so a minimal install still produces a
useful report. Each tool runs through `sandbox.run_tool`, so it gets no shell, a
stripped environment with no API keys, and a hard timeout.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from codesentry.analyzers.base import Analyzer, AnalyzerContext
from codesentry.models import Category, Confidence, Finding, Severity, SourceFile
from codesentry.security.redaction import redact
from codesentry.security.sandbox import run_tool, tool_available


def _materialise(files: tuple[SourceFile, ...], suffixes: tuple[str, ...]) -> tuple[Path, dict[str, str]]:
    """Write the selected files into a temp dir for a tool to read.

    Returns (tempdir, mapping of on-disk relative path -> original repo path).
    Nothing written here is ever executed.
    """
    tmp = Path(tempfile.mkdtemp(prefix="codesentry-tool-"))
    mapping: dict[str, str] = {}
    for file in files:
        if not file.content or not file.path.endswith(suffixes):
            continue
        # Flatten to avoid path traversal from a malicious repo path.
        safe = file.path.replace("/", "__").replace("\\", "__").lstrip(".")
        target = tmp / safe
        try:
            target.write_text(file.content, encoding="utf-8")
            mapping[safe] = file.path
        except OSError:
            continue
    return tmp, mapping


class BanditAnalyzer(Analyzer):
    """Python security linting."""

    name = "bandit"
    description = "Python security linter (CWE-mapped)"

    _SEVERITY = {"HIGH": Severity.HIGH, "MEDIUM": Severity.MEDIUM, "LOW": Severity.LOW}
    _CONFIDENCE: dict[str, Confidence] = {"HIGH": "high", "MEDIUM": "medium", "LOW": "low"}

    def is_available(self) -> tuple[bool, str]:
        if not tool_available("bandit"):
            return False, "bandit is not installed (pip install 'codesentry[static]')"
        return True, ""

    def analyze(self, ctx: AnalyzerContext) -> list[Finding]:
        py_files = tuple(f for f in ctx.text_files() if f.path.endswith((".py", ".pyi")))
        if not py_files:
            return []

        tmp, mapping = _materialise(py_files, (".py", ".pyi"))
        try:
            result = run_tool(
                ["bandit", "-r", str(tmp), "-f", "json", "-q"],
                timeout=90,
                allowed_returncodes=(0, 1),  # 1 == issues found
            )
            if not result.stdout.strip():
                return []
            try:
                payload = json.loads(result.stdout)
            except json.JSONDecodeError:
                return []
            return self._convert(payload, mapping, ctx)
        finally:
            _cleanup(tmp)

    def _convert(
        self, payload: dict[str, Any], mapping: dict[str, str], ctx: AnalyzerContext
    ) -> list[Finding]:
        findings: list[Finding] = []
        by_path = {f.path: f for f in ctx.files}

        for item in payload.get("results", []):
            on_disk = Path(str(item.get("filename", ""))).name
            original = mapping.get(on_disk)
            if not original:
                continue
            line = item.get("line_number")
            line = line if isinstance(line, int) and line > 0 else None

            source = by_path.get(original)
            if source is not None and not source.can_report(line):
                continue

            test_id = str(item.get("test_id", "")).lower() or "unknown"
            findings.append(
                Finding(
                    rule_id=f"bandit.{test_id}",
                    title=str(item.get("test_name") or "Bandit finding")[:160],
                    message=redact(str(item.get("issue_text") or ""))[:1200],
                    severity=self._SEVERITY.get(str(item.get("issue_severity", "")).upper(), Severity.LOW),
                    category=Category.SECURITY,
                    confidence=self._CONFIDENCE.get(str(item.get("issue_confidence", "")).upper(), "medium"),
                    file=original,
                    line=line,
                    excerpt=redact(str(item.get("code") or "").strip())[:220] or None,
                    analyzer=self.name,
                    references=tuple(
                        u for u in [item.get("more_info")] if isinstance(u, str) and u.startswith("http")
                    ),
                )
            )
        return findings


class RuffAnalyzer(Analyzer):
    """Python correctness and bug-prone-pattern lints."""

    name = "ruff"
    description = "Python linter for likely bugs and dead code"

    # Only rule families that indicate real defects; formatting is excluded on
    # purpose, because style noise trains reviewers to ignore the report.
    _SELECT = "F,E9,B,S,RET,SIM,C4,UP,ARG,PIE"

    _SEVERITY_BY_PREFIX = {
        "F": Severity.MEDIUM, "E9": Severity.HIGH, "B": Severity.MEDIUM,
        "S": Severity.HIGH, "RET": Severity.LOW, "SIM": Severity.LOW,
        "C4": Severity.LOW, "UP": Severity.LOW, "ARG": Severity.LOW, "PIE": Severity.LOW,
    }

    def is_available(self) -> tuple[bool, str]:
        if not tool_available("ruff"):
            return False, "ruff is not installed (pip install 'codesentry[static]')"
        return True, ""

    def analyze(self, ctx: AnalyzerContext) -> list[Finding]:
        py_files = tuple(f for f in ctx.text_files() if f.path.endswith((".py", ".pyi")))
        if not py_files:
            return []

        tmp, mapping = _materialise(py_files, (".py", ".pyi"))
        try:
            result = run_tool(
                [
                    "ruff", "check", str(tmp),
                    "--output-format", "json",
                    "--select", self._SELECT,
                    "--no-cache", "--isolated", "--quiet",
                ],
                timeout=90,
                allowed_returncodes=(0, 1),
            )
            if not result.stdout.strip():
                return []
            try:
                items = json.loads(result.stdout)
            except json.JSONDecodeError:
                return []
            if not isinstance(items, list):
                return []
            return self._convert(items, mapping, ctx)
        finally:
            _cleanup(tmp)

    def _convert(
        self, items: list[dict[str, Any]], mapping: dict[str, str], ctx: AnalyzerContext
    ) -> list[Finding]:
        findings: list[Finding] = []
        by_path = {f.path: f for f in ctx.files}

        for item in items:
            on_disk = Path(str(item.get("filename", ""))).name
            original = mapping.get(on_disk)
            if not original:
                continue
            location = item.get("location") or {}
            line = location.get("row")
            line = line if isinstance(line, int) and line > 0 else None

            source = by_path.get(original)
            if source is not None and not source.can_report(line):
                continue

            code = str(item.get("code") or "").strip() or "unknown"
            prefix = next((p for p in self._SEVERITY_BY_PREFIX if code.startswith(p)), None)
            severity = self._SEVERITY_BY_PREFIX.get(prefix or "", Severity.LOW)
            category = Category.SECURITY if code.startswith("S") else Category.BUG

            findings.append(
                Finding(
                    rule_id=f"ruff.{code.lower()}",
                    title=f"{code}: {str(item.get('message') or '')[:120]}",
                    message=redact(str(item.get("message") or ""))[:800],
                    severity=severity,
                    category=category,
                    confidence="high",
                    file=original,
                    line=line,
                    analyzer=self.name,
                    suggestion=(item.get("fix") or {}).get("message") if isinstance(item.get("fix"), dict) else None,
                    references=(str(item["url"]),) if isinstance(item.get("url"), str) else (),
                )
            )
        return findings


class SemgrepAnalyzer(Analyzer):
    """Multi-language rule engine using the community registry."""

    name = "semgrep"
    description = "Multi-language static analysis (community rules)"

    _SEVERITY = {"ERROR": Severity.HIGH, "WARNING": Severity.MEDIUM, "INFO": Severity.LOW}

    def is_available(self) -> tuple[bool, str]:
        if not tool_available("semgrep"):
            return False, "semgrep is not installed (optional; pip install semgrep)"
        return True, ""

    def analyze(self, ctx: AnalyzerContext) -> list[Finding]:
        files = tuple(
            f for f in ctx.text_files()
            if f.path.endswith((".py", ".js", ".jsx", ".ts", ".tsx", ".go", ".rb", ".java", ".php"))
        )
        if not files:
            return []

        tmp, mapping = _materialise(
            files, (".py", ".js", ".jsx", ".ts", ".tsx", ".go", ".rb", ".java", ".php")
        )
        try:
            result = run_tool(
                [
                    "semgrep", "scan",
                    "--config", "p/security-audit",
                    "--json", "--quiet", "--no-git-ignore",
                    "--metrics", "off",       # do not phone home about a user's code
                    "--timeout", "30",
                    str(tmp),
                ],
                timeout=180,
                allowed_returncodes=(0, 1),
            )
            if not result.stdout.strip():
                return []
            try:
                payload = json.loads(result.stdout)
            except json.JSONDecodeError:
                return []
            return self._convert(payload, mapping, ctx)
        finally:
            _cleanup(tmp)

    def _convert(
        self, payload: dict[str, Any], mapping: dict[str, str], ctx: AnalyzerContext
    ) -> list[Finding]:
        findings: list[Finding] = []
        by_path = {f.path: f for f in ctx.files}

        for item in payload.get("results", []):
            on_disk = Path(str(item.get("path", ""))).name
            original = mapping.get(on_disk)
            if not original:
                continue
            line = (item.get("start") or {}).get("line")
            line = line if isinstance(line, int) and line > 0 else None

            source = by_path.get(original)
            if source is not None and not source.can_report(line):
                continue

            extra = item.get("extra") or {}
            metadata = extra.get("metadata") or {}
            check_id = str(item.get("check_id") or "semgrep").split(".")[-1][:60]

            refs: tuple[str, ...] = ()
            ref = metadata.get("references")
            if isinstance(ref, list):
                refs = tuple(str(r) for r in ref[:3] if isinstance(r, str))

            findings.append(
                Finding(
                    rule_id=f"semgrep.{check_id.lower()}",
                    title=str(metadata.get("shortDescription") or check_id)[:160],
                    message=redact(str(extra.get("message") or ""))[:1200],
                    severity=self._SEVERITY.get(str(extra.get("severity", "")).upper(), Severity.MEDIUM),
                    category=Category.SECURITY,
                    confidence="medium",
                    file=original,
                    line=line,
                    excerpt=redact(str(extra.get("lines") or "").strip())[:220] or None,
                    analyzer=self.name,
                    references=refs,
                )
            )
        return findings


def _cleanup(path: Path) -> None:
    import shutil

    shutil.rmtree(path, ignore_errors=True)
