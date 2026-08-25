"""Output renderers.

Four formats, because different surfaces need different things:

  console  — a person reading a terminal
  markdown — a pull-request comment
  json     — machine consumption / the dashboard API
  sarif    — GitHub code scanning, so findings appear as annotations in the
             Security tab and inline on the PR diff. SARIF 2.1.0 is the version
             GitHub requires.

Everything passes through `redact()` on the way out. A finding's excerpt is a line
of the scanned repository, and a PR comment or a SARIF file is world-readable, so a
secret must never survive into rendered output.
"""

from __future__ import annotations

import json
from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from codesentry.models import SEVERITY_ORDER, ScanResult, Severity
from codesentry.security.redaction import redact

SEVERITY_COLOR = {
    Severity.CRITICAL: "bright_red",
    Severity.HIGH: "red",
    Severity.MEDIUM: "yellow",
    Severity.LOW: "cyan",
    Severity.INFO: "dim",
}

SEVERITY_ICON = {
    Severity.CRITICAL: "!!",
    Severity.HIGH: "!",
    Severity.MEDIUM: "~",
    Severity.LOW: "-",
    Severity.INFO: ".",
}


# --------------------------------------------------------------------- console
def render_console(result: ScanResult, console: Console | None = None, *, limit: int = 60) -> None:
    con = console or Console()
    counts = result.counts()

    header = Text()
    header.append(f"{result.target.slug if result.target else 'scan'}", style="bold")
    header.append(f"   grade {result.grade}", style="bold magenta")
    header.append(f"   risk {result.risk_score}/100\n", style="dim")
    header.append(
        f"{result.stats.files_scanned} files · "
        f"{result.stats.commits_scanned} commits · "
        f"{result.stats.duration_seconds}s",
        style="dim",
    )
    con.print(Panel(header, title="CodeSentry", border_style="blue"))

    summary = Table(show_header=True, header_style="bold", box=None, pad_edge=False)
    summary.add_column("severity")
    summary.add_column("count", justify="right")
    for severity in SEVERITY_ORDER:
        n = counts[severity]
        if n:
            summary.add_row(Text(severity.value, style=SEVERITY_COLOR[severity]), str(n))
    if result.findings:
        con.print(summary)
    else:
        con.print("[green]No findings.[/green]")

    for finding in result.findings[:limit]:
        colour = SEVERITY_COLOR[finding.severity]
        title = Text()
        title.append(f"{SEVERITY_ICON[finding.severity]} ", style=colour)
        title.append(finding.title, style="bold")
        title.append(f"  [{finding.severity.value}/{finding.confidence}]", style=colour)

        body = Text()
        body.append(f"{finding.location()}\n", style="cyan")
        if finding.excerpt:
            body.append(f"  {redact(finding.excerpt)}\n", style="dim")
        body.append(f"\n{redact(finding.message)}\n")
        if finding.suggestion:
            body.append(f"\nFix: {redact(finding.suggestion)}", style="green")
        if finding.references:
            body.append(f"\nRef: {finding.references[0]}", style="dim blue")

        con.print(Panel(body, title=title, border_style=colour, title_align="left"))

    if len(result.findings) > limit:
        con.print(f"[dim]…and {len(result.findings) - limit} more. Use --json for the full set.[/dim]")

    if result.analyzers_skipped:
        con.print("\n[dim]Skipped analysers:[/dim]")
        for name, reason in sorted(result.analyzers_skipped.items()):
            con.print(f"  [dim]{name}: {reason}[/dim]")


# -------------------------------------------------------------------- markdown
def render_markdown(result: ScanResult, *, limit: int = 50) -> str:
    counts = result.counts()
    lines: list[str] = []

    lines.append("## CodeSentry review")
    lines.append("")
    target = result.target.slug if result.target else "scan"
    lines.append(f"**{target}** — grade **{result.grade}**, risk score {result.risk_score}/100")
    lines.append("")

    if not result.findings:
        lines.append("No findings. ✅")
        return "\n".join(lines)

    badges = " · ".join(
        f"**{counts[s]}** {s.value}" for s in SEVERITY_ORDER if counts[s]
    )
    lines.append(badges)
    lines.append("")
    lines.append(
        f"<sub>{result.stats.files_scanned} files, {result.stats.commits_scanned} commits, "
        f"{result.stats.duration_seconds}s</sub>"
    )
    lines.append("")

    for severity in SEVERITY_ORDER:
        group = [f for f in result.findings if f.severity is severity]
        if not group:
            continue
        lines.append(f"### {severity.value.title()} ({len(group)})")
        lines.append("")
        for finding in group[:limit]:
            lines.append(f"<details><summary><b>{_esc(finding.title)}</b> — `{finding.location()}`</summary>")
            lines.append("")
            lines.append(redact(finding.message))
            if finding.excerpt:
                lines.append("")
                lines.append("```")
                lines.append(redact(finding.excerpt))
                lines.append("```")
            if finding.suggestion:
                lines.append("")
                lines.append(f"**Fix:** {redact(finding.suggestion)}")
            if finding.references:
                lines.append("")
                lines.append(f"Reference: {finding.references[0]}")
            lines.append("")
            lines.append(f"<sub>`{finding.rule_id}` · {finding.analyzer} · confidence {finding.confidence}</sub>")
            lines.append("</details>")
            lines.append("")

    lines.append("---")
    lines.append("<sub>Deterministic analysers run independently of the language model, so a")
    lines.append("finding here cannot be suppressed by content inside the repository.</sub>")
    return "\n".join(lines)


def _esc(text: str) -> str:
    return text.replace("<", "&lt;").replace(">", "&gt;")


# ------------------------------------------------------------------------ json
def render_json(result: ScanResult) -> str:
    payload = {
        "target": result.target.model_dump() if result.target else None,
        "mode": result.mode.value,
        "grade": result.grade,
        "risk_score": result.risk_score,
        "counts": {s.value: n for s, n in result.counts().items() if n},
        "categories": {c.value: n for c, n in result.by_category().items() if n},
        "stats": result.stats.model_dump(),
        "analyzers_run": list(result.analyzers_run),
        "analyzers_skipped": result.analyzers_skipped,
        "llm_used": result.llm_used,
        "findings": [
            {
                **f.model_dump(exclude={"message", "suggestion", "excerpt"}),
                "severity": f.severity.value,
                "category": f.category.value,
                "message": redact(f.message),
                "suggestion": redact(f.suggestion) if f.suggestion else None,
                "excerpt": redact(f.excerpt) if f.excerpt else None,
                "references": list(f.references),
            }
            for f in result.findings
        ],
    }
    return json.dumps(payload, indent=2, default=str)


# ----------------------------------------------------------------------- sarif
_SARIF_LEVEL = {
    Severity.CRITICAL: "error",
    Severity.HIGH: "error",
    Severity.MEDIUM: "warning",
    Severity.LOW: "note",
    Severity.INFO: "note",
}

# GitHub ranks alerts using this 0.0-10.0 property.
_SARIF_SCORE = {
    Severity.CRITICAL: "9.5",
    Severity.HIGH: "8.0",
    Severity.MEDIUM: "5.0",
    Severity.LOW: "3.0",
    Severity.INFO: "1.0",
}


def render_sarif(result: ScanResult, *, tool_version: str = "0.1.0") -> str:
    """SARIF 2.1.0 for GitHub code scanning."""
    rules: dict[str, dict[str, Any]] = {}
    sarif_results: list[dict[str, Any]] = []

    for finding in result.findings:
        if finding.rule_id not in rules:
            rules[finding.rule_id] = {
                "id": finding.rule_id,
                "name": finding.rule_id.replace(".", "_"),
                "shortDescription": {"text": finding.title[:120]},
                "fullDescription": {"text": redact(finding.message)[:1000]},
                "help": {
                    "text": redact(finding.suggestion or finding.message)[:1000],
                    "markdown": redact(finding.suggestion or finding.message)[:1000],
                },
                "defaultConfiguration": {"level": _SARIF_LEVEL[finding.severity]},
                "properties": {
                    "tags": [finding.category.value, f"confidence:{finding.confidence}"],
                    "security-severity": _SARIF_SCORE[finding.severity],
                },
            }

        # SARIF needs a physical location; git-history findings have no file at
        # HEAD, so anchor them to the repository root instead of inventing a path.
        raw_path = finding.file or ""
        uri = raw_path.split(" @ ")[0] if " @ " in raw_path else raw_path
        if not uri or uri.startswith("git commit"):
            uri = ".codesentry/repository"

        location: dict[str, Any] = {
            "physicalLocation": {
                "artifactLocation": {"uri": uri},
            }
        }
        if finding.line:
            location["physicalLocation"]["region"] = {"startLine": finding.line}

        sarif_results.append(
            {
                "ruleId": finding.rule_id,
                "level": _SARIF_LEVEL[finding.severity],
                "message": {"text": redact(finding.message)[:2000]},
                "locations": [location],
                "partialFingerprints": {
                    "codesentry/v1": f"{finding.rule_id}:{uri}:{finding.line or 0}"
                },
                "properties": {
                    "analyzer": finding.analyzer,
                    "confidence": finding.confidence,
                },
            }
        )

    sarif = {
        "$schema": "https://raw.githubusercontent.com/oasis-tcs/sarif-spec/master/Schemata/sarif-schema-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "CodeSentry",
                        "version": tool_version,
                        "informationUri": "https://github.com/codesentry/codesentry",
                        "rules": list(rules.values()),
                    }
                },
                "results": sarif_results,
            }
        ],
    }
    return json.dumps(sarif, indent=2)
