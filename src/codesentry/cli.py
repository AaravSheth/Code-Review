"""Command-line interface.

Ways in, one engine:

    codesentry login                          # connect to the hosted service
    codesentry remote owner/repo              # review using CodeSentinel's AI key
    codesentry scan .                         # a local directory
    codesentry scan --url github.com/o/r      # a remote public repository
    codesentry review-pr owner/repo 42        # a pull-request diff
    codesentry serve                          # the dashboard
    codesentry mcp                            # as a tool for an AI agent

`remote` exists so a user needs no AI provider key at all: the review runs on the
server with CodeSentinel's credentials. `scan` and `review-pr` run entirely on
this machine and need your own key for the LLM pass (they still work without one,
reporting pattern and secret findings only).

Exit codes are chosen so this works as a CI gate:
    0  clean, or nothing at/above --fail-on
    1  findings at or above --fail-on
    2  the scan could not run
"""

from __future__ import annotations

import json
import logging
import os
import sys
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console

from codesentry import __version__
from codesentry.config import get_settings
from codesentry.ingest.repo import (
    RepoIngestError,
    clone_repository,
    collect_commits,
    collect_files,
    local_repository,
)
from codesentry.models import ScanMode, ScanStats, Severity
from codesentry.remote import (
    DEFAULT_API,
    Credentials,
    RemoteError,
    clear_credentials,
    load_credentials,
    looks_like_jwt,
    normalise_token,
    review_remote,
    save_credentials,
    verify,
)
from codesentry.review.engine import ScanEngine, default_analyzers
from codesentry.review.renderer import (
    render_console,
    render_json,
    render_markdown,
    render_sarif,
)
from codesentry.security.url_guard import UrlRejected, validate_repo_url

app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    help="Security-first code review agent. Scans a whole repository, not just a diff.",
)
console = Console()
err_console = Console(stderr=True)


def _version_callback(value: bool) -> None:
    if value:
        console.print(f"codesentry {__version__}")
        raise typer.Exit


@app.callback()
def main(
    version: Annotated[
        bool, typer.Option("--version", callback=_version_callback, is_eager=True)
    ] = False,
) -> None:
    pass


def _read_secret_line(prompt: str) -> str:
    """Read one secret line, tolerating bracketed paste.

    `getpass` reads the terminal in canonical mode with echo off. With bracketed
    paste enabled — the default in zsh and most modern terminals — a paste
    arrives wrapped in ESC[200~ … ESC[201~, and the trailing marker can leave the
    read waiting for a newline that never comes. The result is a prompt that
    appears to ignore Enter entirely.

    So the terminal is put into raw mode and read a byte at a time: Enter ends
    the line immediately, escape sequences are discarded as they arrive, and
    nothing is echoed. Falls back to getpass, then to a plain read, on any
    platform where that is unavailable (Windows, or a non-tty).
    """
    if not sys.stdin.isatty():
        # Piped, e.g. `echo "$TOKEN" | codesentry login`.
        console.print("[dim]Reading token from stdin…[/dim]")
        return sys.stdin.readline()

    try:
        import termios
        import tty
    except ImportError:  # pragma: no cover - non-POSIX
        from getpass import getpass

        return getpass(prompt)

    fd = sys.stdin.fileno()
    try:
        saved = termios.tcgetattr(fd)
    except termios.error:  # pragma: no cover - not a real terminal
        from getpass import getpass

        return getpass(prompt)

    sys.stdout.write(prompt)
    sys.stdout.flush()

    def read_byte() -> str:
        """One byte straight from the fd.

        `sys.stdin.read(1)` goes through Python's buffered TextIOWrapper, which
        can wait for more input before returning even in raw mode — that block is
        what made Enter appear to do nothing. os.read bypasses the buffer.
        """
        data = os.read(fd, 1)
        return data.decode("utf-8", errors="ignore") if data else ""

    chars: list[str] = []
    try:
        # TCSANOW, not tty.setraw's default TCSAFLUSH: flushing would discard
        # anything already typed or pasted before the prompt was ready, after
        # which the read blocks forever waiting for input that was thrown away.
        tty.setraw(fd, termios.TCSANOW)
        while True:
            ch = read_byte()
            if ch == "":                    # stream closed
                break
            if ch in ("\r", "\n"):          # Enter: done, immediately.
                break
            if ch == "\x03":                # Ctrl-C
                raise KeyboardInterrupt
            if ch == "\x04":                # Ctrl-D
                if not chars:
                    raise EOFError
                break
            if ch in ("\x7f", "\b"):        # Backspace
                if chars:
                    chars.pop()
                continue
            if ch == "\x1b":
                # Escape sequence, including the ESC[200~ / ESC[201~ bracketed
                # paste markers. Consume to its terminator and discard.
                seq = ""
                for _ in range(16):
                    nxt = read_byte()
                    if not nxt:
                        break
                    seq += nxt
                    if nxt.isalpha() or nxt == "~":
                        break
                continue
            if ch < " ":                    # any other control byte
                continue
            chars.append(ch)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, saved)
        sys.stdout.write("\n")
        sys.stdout.flush()

    return "".join(chars)


@app.command()
def login(
    token: Annotated[
        str | None,
        typer.Option("--token", "-t", help="Access token from the dashboard (Settings → CLI)."),
    ] = None,
    token_file: Annotated[
        Path | None,
        typer.Option("--token-file", help="Read the token from a file instead of pasting it."),
    ] = None,
    api_url: Annotated[str, typer.Option("--api-url", help="CodeSentinel server URL.")] = DEFAULT_API,
) -> None:
    """Connect this machine to the hosted service. No AI key needed."""
    if not token and token_file:
        if not token_file.exists():
            err_console.print(f"[red]{token_file} does not exist.[/red]")
            raise typer.Exit(2)
        token = token_file.read_text(encoding="utf-8", errors="replace")

    if not token:
        token = os.environ.get("CODESENTRY_TOKEN") or None

    if not token:
        console.print(
            "\n[bold]Connect the CLI[/bold]\n\n"
            f"  1. Open [cyan]{api_url}/settings[/cyan]\n"
            "  2. Under [bold]Command line[/bold], click [bold]Copy CLI token[/bold]\n"
            "  3. Paste it below and press Enter\n\n"
            "[dim]Nothing will appear on screen while you paste — the token is "
            "hidden on purpose. Paste once, press Enter, and the character count "
            "will be shown to confirm it registered.[/dim]\n"
        )
        try:
            token = _read_secret_line("Token: ")
        except (KeyboardInterrupt, EOFError):
            err_console.print("\n[yellow]Cancelled.[/yellow]")
            raise typer.Exit(1) from None

        # Hidden input shows nothing while pasting, which reads as "it hung".
        # Confirm the length so the user knows the paste registered, without
        # echoing the credential itself.
        console.print(f"[dim]Received {len(normalise_token(token or ''))} characters.[/dim]")

    token = normalise_token(token or "")

    if not token:
        err_console.print("[red]No token provided.[/red]")
        raise typer.Exit(2)

    if not looks_like_jwt(token):
        err_console.print(
            "[red]That does not look like a CodeSentinel token.[/red]\n"
            "Expected three dot-separated segments, e.g. [dim]eyJhbGci….eyJzdWIi….sig[/dim]\n"
            "Copy it again with the [bold]Copy CLI token[/bold] button in Settings -> Command line."
        )
        raise typer.Exit(2)

    creds = Credentials(
        api_url=api_url.rstrip("/"), access_token=token, refresh_token=None, email=None
    )

    # Fast verification: one auth lookup, no scan, no quota cost.
    try:
        with console.status("Verifying token…"):
            info = verify(creds)
    except RemoteError as exc:
        err_console.print(f"[red]{exc}[/red]")
        raise typer.Exit(2) from None

    creds = Credentials(
        api_url=creds.api_url,
        access_token=token,
        refresh_token=None,
        email=info.get("email"),
    )
    path = save_credentials(creds)

    console.print(f"\n[green]Connected as {info.get('email')}[/green]")
    console.print(f"[dim]Credentials saved to {path}[/dim]\n")

    if not info.get("approved"):
        console.print(
            f"[yellow]Account status: {info.get('status')}.[/yellow] "
            "An administrator must approve it before scans will run."
        )
        raise typer.Exit(0)

    quota = (
        "unlimited (administrator)"
        if info.get("unlimited")
        else f"{info.get('quota_remaining')} of {info.get('quota_total')} remaining today"
    )
    console.print(f"Role   : {info.get('role')}")
    console.print(f"Quota  : {quota}")
    console.print(
        "GitHub : "
        + (
            f"connected as {info.get('github_username')}"
            if info.get("github_connected")
            else "[yellow]not connected — private repositories will not be reachable[/yellow]"
        )
    )
    console.print("\nNow run: [cyan]codesentry remote owner/repo[/cyan]")


@app.command()
def logout() -> None:
    """Remove stored credentials from this machine."""
    if clear_credentials():
        console.print("[green]Signed out.[/green]")
    else:
        console.print("[dim]No stored credentials.[/dim]")


@app.command()
def whoami(
    offline: Annotated[
        bool, typer.Option("--offline", help="Show stored values without contacting the server.")
    ] = False,
) -> None:
    """Show the connection this machine is using, and check it still works."""
    creds = load_credentials()
    if not creds:
        console.print("[dim]Not connected. Run `codesentry login`.[/dim]")
        raise typer.Exit(1)

    console.print(f"Server : [cyan]{creds.api_url}[/cyan]")
    console.print(f"Token  : [dim]{creds.masked}[/dim]")

    if offline:
        if creds.email:
            console.print(f"Account: {creds.email}")
        raise typer.Exit(0)

    try:
        with console.status("Checking…"):
            info = verify(creds)
    except RemoteError as exc:
        err_console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from None

    console.print(f"Account: {info.get('email')} ({info.get('role')})")
    console.print(f"Status : {info.get('status')}")
    console.print(
        "Quota  : "
        + (
            "unlimited (administrator)"
            if info.get("unlimited")
            else f"{info.get('quota_remaining')} of {info.get('quota_total')} remaining today"
        )
    )
    console.print(
        "GitHub : "
        + (
            f"connected as {info.get('github_username')}"
            if info.get("github_connected")
            else "not connected"
        )
    )


@app.command()
def remote(
    repository: Annotated[str, typer.Argument(help="owner/repo or a GitHub URL.")],
    pr: Annotated[int | None, typer.Option("--pr", help="Review only this pull request.")] = None,
    output_format: Annotated[
        str, typer.Option("--format", "-f", help="console | json | markdown")
    ] = "console",
    out_file: Annotated[
        Path | None, typer.Option("--out", "-o", help="Write the report to a file.")
    ] = None,
    api_url: Annotated[str | None, typer.Option("--api-url")] = None,
) -> None:
    """Review a repository using the hosted service (no AI key required)."""
    creds = load_credentials()
    if not creds:
        err_console.print(
            "[red]Not connected.[/red] Run [cyan]codesentry login[/cyan] first, "
            "or set CODESENTRY_TOKEN."
        )
        raise typer.Exit(2)

    if api_url:
        creds = Credentials(
            api_url=api_url.rstrip("/"),
            access_token=creds.access_token,
            refresh_token=creds.refresh_token,
            email=creds.email,
        )

    target = f"{repository}#{pr}" if pr else repository
    try:
        with console.status(f"Reviewing {target} on {creds.api_url}…"):
            result = review_remote(creds, repository, pr)
    except RemoteError as exc:
        err_console.print(f"[red]{exc}[/red]")
        raise typer.Exit(2) from None

    findings = result.get("findings") or []

    if output_format == "json":
        payload = json.dumps(result, indent=2)
        _emit(payload, out_file)
        return

    if output_format == "markdown":
        _emit(_remote_markdown(result), out_file)
        return

    _print_remote_console(result, findings)

    if out_file:
        _emit(_remote_markdown(result), out_file)


def _emit(text: str, out_file: Path | None) -> None:
    if out_file:
        out_file.write_text(text, encoding="utf-8")
        console.print(f"[green]Wrote {out_file}[/green]")
    else:
        console.print(text)


def _print_remote_console(result: dict[str, object], findings: list[dict[str, object]]) -> None:
    from rich.panel import Panel
    from rich.table import Table

    counts = result.get("counts") or {}
    grade = str(result.get("grade") or "?")
    colour = {"A": "green", "B": "green", "C": "yellow", "D": "orange3", "F": "red"}.get(grade, "white")

    header = Table.grid(padding=(0, 2))
    header.add_row("Repository", str(result.get("repo") or ""))
    if result.get("pr_number"):
        header.add_row("Pull request", f"#{result['pr_number']}")
    header.add_row("Grade", f"[{colour}]{grade}[/{colour}]")
    header.add_row("Risk score", f"{result.get('risk_score', 0)}/100")
    header.add_row("Files analysed", str(result.get("files_analysed", 0)))
    header.add_row("Findings", str(len(findings)))
    if result.get("ai_provider"):
        header.add_row("AI provider", str(result["ai_provider"]))
    console.print(Panel(header, title="CodeSentinel review", border_style=colour))

    if isinstance(counts, dict) and counts:
        summary = "  ".join(
            f"[{c}]{sev}: {counts.get(sev, 0)}[/{c}]"
            for sev, c in (
                ("critical", "red"),
                ("high", "orange3"),
                ("medium", "yellow"),
                ("low", "blue"),
                ("info", "dim"),
            )
            if counts.get(sev)
        )
        if summary:
            console.print(summary + "\n")

    if summary_text := result.get("ai_summary"):
        console.print(Panel(str(summary_text), title="Summary", border_style="cyan"))

    for note in result.get("notes") or []:
        console.print(f"[dim]note: {note}[/dim]")

    if not findings:
        if int(result.get("files_analysed") or 0) == 0:
            console.print(
                "\n[yellow]Nothing was analysed — no reviewable source files were found. "
                "This is not a clean result.[/yellow]"
            )
        else:
            console.print("\n[green]No findings.[/green]")
        return

    console.print()
    for f in findings:
        sev = str(f.get("severity", "info"))
        tone = {
            "critical": "red",
            "high": "orange3",
            "medium": "yellow",
            "low": "blue",
            "info": "dim",
        }.get(sev, "white")
        location = f"{f.get('file_path')}:{f.get('line_start') or '?'}"
        body = [str(f.get("description") or "")]
        if f.get("evidence"):
            body.append(f"\n[dim]{f['evidence']}[/dim]")
        if f.get("recommendation"):
            body.append(f"\n[bold]Fix:[/bold] {f['recommendation']}")
        if f.get("cwe"):
            body.append(f"\n[dim]{f['cwe']}[/dim]")
        console.print(
            Panel(
                "\n".join(body),
                title=f"[{tone}]{sev.upper()}[/{tone}]  {f.get('title')}",
                subtitle=location,
                border_style=tone,
            )
        )


def _remote_markdown(result: dict[str, object]) -> str:
    findings = result.get("findings") or []
    lines = [
        f"# CodeSentinel report — {result.get('repo')}",
        "",
        f"- Grade: **{result.get('grade')}**",
        f"- Risk score: {result.get('risk_score', 0)}/100",
        f"- Files analysed: {result.get('files_analysed', 0)}",
        f"- Findings: {len(findings)}",
    ]
    if result.get("pr_number"):
        lines.insert(1, f"\nPull request #{result['pr_number']}")
    if result.get("ai_summary"):
        lines += ["", "## Summary", "", str(result["ai_summary"])]
    lines += ["", "## Findings", ""]
    if not findings:
        lines.append("No findings.")
    for f in findings:
        lines += [
            f"### [{str(f.get('severity', '')).upper()}] {f.get('title')}",
            "",
            f"- Location: `{f.get('file_path')}:{f.get('line_start') or '?'}`",
            f"- Rule: `{f.get('rule_id')}`" + (f" · {f.get('cwe')}" if f.get("cwe") else ""),
            "",
            str(f.get("description") or ""),
        ]
        if f.get("recommendation"):
            lines += ["", f"**Fix:** {f['recommendation']}"]
        lines.append("")
    return "\n".join(lines)


@app.command()
def scan(
    path: Annotated[
        Path | None,
        typer.Argument(help="Local directory to scan. Omit when using --url."),
    ] = None,
    url: Annotated[str | None, typer.Option("--url", "-u", help="Public repository URL.")] = None,
    ref: Annotated[str | None, typer.Option("--ref", help="Branch or tag to scan.")] = None,
    output: Annotated[
        str, typer.Option("--format", "-f", help="console | json | markdown | sarif")
    ] = "console",
    out_file: Annotated[Path | None, typer.Option("--out", "-o", help="Write output to a file.")] = None,
    min_severity: Annotated[
        str, typer.Option("--min-severity", help="Ignore findings below this level.")
    ] = "low",
    fail_on: Annotated[
        str | None, typer.Option("--fail-on", help="Exit 1 if a finding at/above this level exists.")
    ] = None,
    no_static: Annotated[bool, typer.Option("--no-static", help="Skip bandit/ruff/semgrep.")] = False,
    no_history: Annotated[bool, typer.Option("--no-history", help="Skip git history scanning.")] = False,
    no_llm: Annotated[bool, typer.Option("--no-llm", help="Skip the LLM pass.")] = False,
    upload: Annotated[bool, typer.Option("--upload", help="Upload results to dashboard (requires login).")] = False,
    scan_name: Annotated[
        str | None,
        typer.Option("--name", "-n", help="Human-readable name for the scan shown on the dashboard."),
    ] = None,
    verbose: Annotated[bool, typer.Option("--verbose", "-v")] = False,
) -> None:
    """Scan a repository and report findings.
    
    By default, runs locally and outputs to console. Use --upload to send results to the dashboard.
    """
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )

    if not path and not url:
        err_console.print("[red]Provide a directory or --url.[/red]")
        raise typer.Exit(2)
    if path and url:
        err_console.print("[red]Provide either a directory or --url, not both.[/red]")
        raise typer.Exit(2)

    try:
        severity_floor = Severity(min_severity.lower())
    except ValueError:
        err_console.print(f"[red]Unknown severity {min_severity!r}.[/red]")
        raise typer.Exit(2) from None

    settings = get_settings()
    llm_config = settings.llm_config()
    if no_llm:
        from codesentry.llm.client import LlmConfig

        llm_config = LlmConfig(provider="none")

    # --- acquire ---
    try:
        if url:
            validated = validate_repo_url(url)
            with console.status(f"Cloning {validated.slug}…"):
                repo = clone_repository(validated, ref=ref)
        else:
            repo = local_repository(path)  # type: ignore[arg-type]
    except UrlRejected as exc:
        err_console.print(f"[red]{exc}[/red]")
        raise typer.Exit(2) from None
    except RepoIngestError as exc:
        err_console.print(f"[red]{exc}[/red]")
        raise typer.Exit(2) from None

    try:
        with console.status("Reading files…"):
            files = collect_files(repo)
            commits = collect_commits(repo) if not no_history else []

        stats = ScanStats(
            files_discovered=len(files),
            files_skipped_binary=repo.skipped_binary,
            files_skipped_large=repo.skipped_large,
            files_skipped_ignored=repo.skipped_ignored,
            bytes_scanned=repo.bytes_scanned,
        )

        engine = ScanEngine(
            analyzers=default_analyzers(
                include_static=not no_static, include_history=not no_history
            ),
            llm_config=llm_config,
            min_severity=severity_floor,
            time_budget_seconds=settings.scan_timeout_seconds,
            llm_max_files=settings.llm_max_files,
        )

        with console.status("Analysing…"):
            result = engine.scan(
                files,
                commits=commits,
                root=repo.root,
                mode=ScanMode.FULL_REPO,
                target=repo.target,
                stats=stats,
            )
    finally:
        repo.cleanup()

    # --- render ---
    rendered: str | None = None
    fmt = output.lower()
    if fmt == "console":
        render_console(result, console)
    elif fmt == "json":
        rendered = render_json(result)
    elif fmt == "markdown":
        rendered = render_markdown(result)
    elif fmt == "sarif":
        rendered = render_sarif(result, tool_version=__version__)
    else:
        err_console.print(f"[red]Unknown format {output!r}.[/red]")
        raise typer.Exit(2)

    if rendered is not None:
        if out_file:
            out_file.write_text(rendered, encoding="utf-8")
            console.print(f"[green]Wrote {out_file}[/green]")
        else:
            # print() not console.print(), so JSON/SARIF stays machine-parseable.
            print(rendered)  # noqa: T201

    # --- upload to dashboard ---
    if upload:
        from codesentry.remote import load_credentials

        creds = load_credentials()
        if not creds:
            err_console.print(
                "[yellow]Not authenticated. Run 'codesentry login' first to upload scans.[/yellow]"
            )
        else:
            # Prompt for a scan name if not provided via --name
            resolved_name = scan_name
            if not resolved_name:
                # path.name returns '' for '.' — use the resolved absolute path name instead
                default_name = (
                    path.resolve().name if path else None
                ) or (url or "local-scan")
                if sys.stdin.isatty():
                    console.print("\n[bold]Scan name[/bold]")
                    console.print(
                        "[dim]Give this scan a descriptive name so it's easy to find on the dashboard.[/dim]"
                    )
                    try:
                        raw = typer.prompt("Name", default=default_name)
                        resolved_name = raw.strip() or default_name
                    except (KeyboardInterrupt, EOFError):
                        err_console.print("\n[yellow]Upload cancelled.[/yellow]")
                        raise typer.Exit(0) from None
                else:
                    # Non-interactive (CI): fall back to resolved path name or URL slug
                    resolved_name = default_name
            try:
                with console.status("Uploading scan to dashboard…"):
                    import hashlib
                    import httpx

                    severity_counts = result.counts()

                    # Translate CLI Finding model fields → dashboard schema fields.
                    # CLI uses: file, line, message, suggestion, group
                    # Dashboard expects: file_path, line_start, description,
                    #                    recommendation, fingerprint, category, rule_id
                    def _finding_to_row(f: object) -> dict:  # type: ignore[type-arg]
                        from codesentry.models import Finding
                        assert isinstance(f, Finding)
                        # Build a stable fingerprint from rule + file + line.
                        raw = f"{f.rule_id}:{f.file or ''}:{f.line or 0}"
                        fingerprint = hashlib.sha256(raw.encode()).hexdigest()[:16]
                        return {
                            "severity": f.severity.value,
                            "category": f.category.value,
                            "rule_id": f.rule_id,
                            "file_path": f.file or "",
                            "line_start": f.line,
                            "line_end": f.line,
                            "title": f.title,
                            "description": f.message,
                            "recommendation": f.suggestion or "",
                            "confidence": {"high": 0.9, "medium": 0.7, "low": 0.4}.get(
                                f.confidence, 0.7
                            ),
                            "fingerprint": fingerprint,
                            "evidence": f.excerpt,
                            "source": f.analyzer,
                        }

                    from codesentry.models import Severity as S

                    payload = {
                        "repository_url": url if url else str(path),
                        "scan_name": resolved_name,
                        "ref": ref or "HEAD",
                        "result": {
                            "findings": [_finding_to_row(f) for f in result.findings],
                            "counts": {
                                "critical": severity_counts.get(S.CRITICAL, 0),
                                "high": severity_counts.get(S.HIGH, 0),
                                "medium": severity_counts.get(S.MEDIUM, 0),
                                "low": severity_counts.get(S.LOW, 0),
                                "info": severity_counts.get(S.INFO, 0),
                            },
                            "duration_ms": int(result.stats.duration_seconds * 1000),
                            "files_analysed": result.stats.files_scanned,
                            "risk_score": result.risk_score,
                            "grade": result.grade,
                            "ai_provider": "cli",
                        },
                    }

                    response = httpx.post(
                        f"{creds.api_url}/api/scans",
                        headers={
                            "Authorization": f"Bearer {creds.access_token}",
                            "Content-Type": "application/json",
                        },
                        json=payload,
                        timeout=60.0,
                    )
                    response.raise_for_status()
                    data = response.json()
                    scan_id = data.get("scan_id")
                    findings_saved = data.get("findings_saved", 0)
                    console.print(
                        f"[green]✓ Uploaded to dashboard[/green] "
                        f"({findings_saved} findings)\n"
                        f"View at: [cyan]{creds.api_url}/scans/{scan_id}[/cyan]"
                    )
            except httpx.HTTPStatusError as exc:
                body = ""
                try:
                    body = exc.response.json().get("message") or exc.response.text[:200]
                except Exception:
                    pass
                err_console.print(f"[yellow]Upload failed: {exc.response.status_code} {body}[/yellow]")
            except httpx.HTTPError as exc:
                err_console.print(f"[yellow]Upload failed: {exc}[/yellow]")
            except Exception as exc:
                err_console.print(f"[yellow]Upload error: {exc}[/yellow]")

    # --- gate ---
    if fail_on:
        try:
            threshold = Severity(fail_on.lower())
        except ValueError:
            err_console.print(f"[red]Unknown severity {fail_on!r}.[/red]")
            raise typer.Exit(2) from None
        if result.at_or_above(threshold):
            n = len(result.at_or_above(threshold))
            err_console.print(f"[red]{n} finding(s) at or above {threshold.value}.[/red]")
            raise typer.Exit(1)

    raise typer.Exit(0)


@app.command()
def ask(
    request: Annotated[list[str], typer.Argument(help="What you want, in plain English.")],
    yes: Annotated[
        bool, typer.Option("--yes", "-y", help="Skip the confirmation prompt.")
    ] = False,
    dry_run: Annotated[
        bool, typer.Option("--dry-run", help="Show the interpreted plan and stop.")
    ] = False,
    output: Annotated[
        str | None, typer.Option("--format", "-f", help="Override the detected output format.")
    ] = None,
    verbose: Annotated[bool, typer.Option("--verbose", "-v")] = False,
) -> None:
    """Run a review described in plain English.

    Examples:

        codesentry ask "check auth.py and settings.py for hardcoded secrets"
        codesentry ask "scan all python files, critical only"
        codesentry ask "review what I'm about to commit"
        codesentry ask "quick scan, skip the LLM"
        codesentry ask "explain rule inject.os-system"

    The request is parsed deterministically and the resulting plan is shown before
    anything runs, so an ambiguous sentence never silently scans the wrong thing.
    """
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )

    from codesentry.nl.executor import ExecutionError, execute
    from codesentry.nl.parser import Action, parse

    text = " ".join(request).strip()
    root = Path.cwd()
    intent = parse(text, root)

    console.print(f"[bold]Request:[/bold] {text}")
    console.print("[bold]Plan:[/bold]")
    console.print(intent.describe())
    for note in intent.notes:
        console.print(f"  [dim]note: {note}[/dim]")

    if dry_run:
        raise typer.Exit(0)

    if intent.action is Action.SERVE:
        console.print("[yellow]Start the dashboard with:[/yellow] codesentry serve")
        raise typer.Exit(0)

    if intent.is_ambiguous and not yes:
        err_console.print(
            f"[yellow]That request is ambiguous (confidence "
            f"{intent.confidence:.0%}).[/yellow]"
        )
        if not typer.confirm("Run it anyway?", default=False):
            raise typer.Exit(2)
    elif not yes and not intent.scope_is_whole_repo and len(intent.paths) > 50:
        if not typer.confirm(f"That matches {len(intent.paths)} files. Continue?", default=True):
            raise typer.Exit(2)

    try:
        with console.status("Working…"):
            execution = execute(intent, root)
    except ExecutionError as exc:
        err_console.print(f"[red]{exc}[/red]")
        raise typer.Exit(2) from None

    # Rule lookups and rule listings return a payload rather than findings.
    if execution.payload is not None:
        print(json.dumps(execution.payload, indent=2))  # noqa: T201
        raise typer.Exit(0)

    result = execution.result
    if result is None:  # pragma: no cover - defensive
        err_console.print("[red]Nothing was produced.[/red]")
        raise typer.Exit(2)

    console.print(f"[dim]Scope: {execution.scope_description}[/dim]")

    fmt = (output or intent.output_format or "console").lower()
    if fmt == "console":
        render_console(result, console)
    elif fmt == "json":
        print(render_json(result))  # noqa: T201
    elif fmt == "markdown":
        print(render_markdown(result))  # noqa: T201
    elif fmt == "sarif":
        print(render_sarif(result, tool_version=__version__))  # noqa: T201
    else:
        err_console.print(f"[red]Unknown format {fmt!r}.[/red]")
        raise typer.Exit(2)

    if intent.fail_on and result.at_or_above(intent.fail_on):
        n = len(result.at_or_above(intent.fail_on))
        err_console.print(f"[red]{n} finding(s) at or above {intent.fail_on.value}.[/red]")
        raise typer.Exit(1)

    raise typer.Exit(0)


@app.command()
def check(
    scope: Annotated[
        str, typer.Option("--scope", help="staged | unstaged | working | branch")
    ] = "staged",
    base: Annotated[
        str | None, typer.Option("--base", help="Base branch for --scope branch.")
    ] = None,
    min_severity: Annotated[str, typer.Option("--min-severity")] = "low",
    fail_on: Annotated[str | None, typer.Option("--fail-on")] = "high",
    no_static: Annotated[bool, typer.Option("--no-static")] = False,
    no_llm: Annotated[bool, typer.Option("--no-llm")] = False,
    quiet: Annotated[bool, typer.Option("--quiet", "-q", help="Only print findings.")] = False,
) -> None:
    """Review local changes before you commit them.

    Designed as a pre-commit hook. Catching a credential here means it never
    enters git history, which is the difference between deleting a line and
    rotating a production key.

        codesentry check --scope staged --fail-on high
    """
    from codesentry.vcs.diff import restrict_to_diff
    from codesentry.vcs.local_diff import LocalDiffError, collect_local_diff

    root = Path.cwd()
    try:
        severity_floor = Severity(min_severity.lower())
    except ValueError:
        err_console.print(f"[red]Unknown severity {min_severity!r}.[/red]")
        raise typer.Exit(2) from None

    try:
        diff = collect_local_diff(root, scope=scope, base=base)
    except LocalDiffError as exc:
        err_console.print(f"[red]{exc}[/red]")
        raise typer.Exit(2) from None

    if not diff.changed:
        if not quiet:
            console.print(f"[green]No changes in scope ({scope}).[/green]")
        raise typer.Exit(0)

    settings = get_settings()
    llm_config = settings.llm_config()
    if no_llm:
        from codesentry.llm.client import LlmConfig

        llm_config = LlmConfig(provider="none")

    repo = local_repository(root)
    files = restrict_to_diff(collect_files(repo), diff.changed)
    commits = collect_commits(repo)

    engine = ScanEngine(
        analyzers=default_analyzers(include_static=not no_static, include_history=True),
        llm_config=llm_config,
        min_severity=severity_floor,
        time_budget_seconds=settings.scan_timeout_seconds,
        llm_max_files=settings.llm_max_files,
    )
    result = engine.scan(
        files,
        commits=commits,
        root=root,
        mode=ScanMode.DIFF,
        target=repo.target,
        stats=ScanStats(files_discovered=len(files), bytes_scanned=repo.bytes_scanned),
    )

    if not quiet:
        console.print(f"[dim]{diff.summary()}[/dim]")

    if result.findings or not quiet:
        render_console(result, console)

    if fail_on:
        try:
            threshold = Severity(fail_on.lower())
        except ValueError:
            err_console.print(f"[red]Unknown severity {fail_on!r}.[/red]")
            raise typer.Exit(2) from None
        gated = result.at_or_above(threshold)
        if gated:
            err_console.print(
                f"[red]Commit blocked: {len(gated)} finding(s) at or above "
                f"{threshold.value}.[/red]"
            )
            err_console.print(
                "[dim]Override with: git commit --no-verify (not recommended for secrets)[/dim]"
            )
            raise typer.Exit(1)

    raise typer.Exit(0)


@app.command(name="review-pr")
def review_pr(
    repo: Annotated[str, typer.Argument(help="Repository as owner/repo.")],
    number: Annotated[int, typer.Argument(help="Pull-request number.")],
    output: Annotated[
        str, typer.Option("--format", "-f", help="console | json | markdown | sarif")
    ] = "console",
    out_file: Annotated[Path | None, typer.Option("--out", "-o", help="Write output to a file.")] = None,
    comment: Annotated[
        bool, typer.Option("--comment", help="Post the report as a PR comment. Needs GITHUB_TOKEN.")
    ] = False,
    min_severity: Annotated[str, typer.Option("--min-severity")] = "low",
    fail_on: Annotated[str | None, typer.Option("--fail-on")] = None,
    no_static: Annotated[bool, typer.Option("--no-static")] = False,
    no_llm: Annotated[bool, typer.Option("--no-llm")] = False,
    verbose: Annotated[bool, typer.Option("--verbose", "-v")] = False,
) -> None:
    """Review only the lines changed in a pull request.

    Clones the head branch, then restricts reporting to lines the diff added, so
    the report contains nothing the author did not touch. Git-history findings are
    still reported in full, because a secret in history is the author's problem
    regardless of which lines this PR changed.
    """
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )

    from codesentry.vcs.diff import parse_unified_diff, restrict_to_diff
    from codesentry.vcs.github import GitHubClient, GitHubError, PullRequestRef

    try:
        severity_floor = Severity(min_severity.lower())
    except ValueError:
        err_console.print(f"[red]Unknown severity {min_severity!r}.[/red]")
        raise typer.Exit(2) from None

    settings = get_settings()
    llm_config = settings.llm_config()
    if no_llm:
        from codesentry.llm.client import LlmConfig

        llm_config = LlmConfig(provider="none")

    try:
        ref = PullRequestRef.parse(repo, number)
        client = GitHubClient()
        with console.status(f"Fetching {ref.slug}#{ref.number}…"):
            pr = client.pull_request(ref)
            diff_text = client.pull_request_diff(ref)
    except GitHubError as exc:
        err_console.print(f"[red]{exc}[/red]")
        raise typer.Exit(2) from None

    changed = parse_unified_diff(diff_text)
    if not changed:
        console.print("[yellow]That pull request changes nothing scannable.[/yellow]")
        raise typer.Exit(0)

    head = pr.get("head") or {}
    head_ref = head.get("ref") if isinstance(head, dict) else None

    # The branch lives in the *head* repository, which for a fork PR is not the
    # base repo. Cloning the base repo at the fork's branch name always failed
    # with "Repository not found", so most real pull requests were unreviewable.
    head_repo = head.get("repo") if isinstance(head, dict) else None
    head_slug = head_repo.get("full_name") if isinstance(head_repo, dict) else None

    if isinstance(head_slug, str) and head_slug:
        clone_slug = head_slug
        clone_ref = head_ref if isinstance(head_ref, str) else None
    else:
        # Fork deleted after the PR was opened: fall back to the base repo's
        # default branch. The diff still bounds what gets reported.
        clone_slug = ref.slug
        clone_ref = None
        console.print(
            "[yellow]The head repository is unavailable (fork likely deleted); "
            "using the base repository instead.[/yellow]"
        )

    try:
        validated = validate_repo_url(f"https://github.com/{clone_slug}")
        with console.status(f"Cloning {clone_slug}…"):
            repo_in = clone_repository(validated, ref=clone_ref)
    except (UrlRejected, RepoIngestError) as exc:
        err_console.print(f"[red]{exc}[/red]")
        raise typer.Exit(2) from None

    try:
        with console.status("Reading files…"):
            files = restrict_to_diff(collect_files(repo_in), changed)
            commits = collect_commits(repo_in)

        engine = ScanEngine(
            analyzers=default_analyzers(include_static=not no_static, include_history=True),
            llm_config=llm_config,
            min_severity=severity_floor,
            time_budget_seconds=settings.scan_timeout_seconds,
            llm_max_files=settings.llm_max_files,
        )
        with console.status("Analysing diff…"):
            result = engine.scan(
                files,
                commits=commits,
                root=repo_in.root,
                mode=ScanMode.DIFF,
                target=repo_in.target,
                stats=ScanStats(
                    files_discovered=len(files),
                    files_skipped_binary=repo_in.skipped_binary,
                    bytes_scanned=repo_in.bytes_scanned,
                ),
            )
    finally:
        repo_in.cleanup()

    changed_reportable = sum(1 for c in changed if c.is_reportable)
    console.print(
        f"[dim]{changed_reportable} changed file(s), "
        f"{sum(len(c.added_lines) for c in changed)} added line(s) in scope[/dim]"
    )

    rendered: str | None = None
    fmt = output.lower()
    if fmt == "console":
        render_console(result, console)
    elif fmt == "json":
        rendered = render_json(result)
    elif fmt == "markdown":
        rendered = render_markdown(result)
    elif fmt == "sarif":
        rendered = render_sarif(result, tool_version=__version__)
    else:
        err_console.print(f"[red]Unknown format {output!r}.[/red]")
        raise typer.Exit(2)

    if rendered is not None:
        if out_file:
            out_file.write_text(rendered, encoding="utf-8")
            console.print(f"[green]Wrote {out_file}[/green]")
        else:
            print(rendered)  # noqa: T201

    if comment:
        try:
            url = client.upsert_comment(ref, render_markdown(result))
            console.print(f"[green]Comment posted: {url}[/green]")
        except GitHubError as exc:
            err_console.print(f"[red]Could not post comment: {exc}[/red]")

    if fail_on:
        try:
            threshold = Severity(fail_on.lower())
        except ValueError:
            err_console.print(f"[red]Unknown severity {fail_on!r}.[/red]")
            raise typer.Exit(2) from None
        if result.at_or_above(threshold):
            n = len(result.at_or_above(threshold))
            err_console.print(f"[red]{n} finding(s) at or above {threshold.value}.[/red]")
            raise typer.Exit(1)

    raise typer.Exit(0)


@app.command()
def serve(
    host: Annotated[str, typer.Option("--host")] = "127.0.0.1",
    port: Annotated[int, typer.Option("--port", "-p")] = 8000,
    reload: Annotated[bool, typer.Option("--reload")] = False,
) -> None:
    """Run the web dashboard."""
    try:
        import uvicorn
    except ImportError:
        err_console.print("[red]Install web extras: pip install 'codesentry[web]'[/red]")
        raise typer.Exit(2) from None

    if host not in {"127.0.0.1", "localhost", "::1"}:
        err_console.print(
            f"[yellow]Warning: binding to {host} exposes the dashboard on the network, "
            "and it has no authentication. Anyone who can reach it can make this host "
            "clone arbitrary repositories. Put it behind an authenticating proxy.[/yellow]"
        )

    console.print(f"[green]Dashboard on http://{host}:{port}[/green]")
    uvicorn.run("codesentry.web.app:app", host=host, port=port, reload=reload, log_level="info")


@app.command()
def mcp() -> None:
    """Run as an MCP server so an AI coding agent can call it as a tool."""
    try:
        from codesentry.mcp_server import run
    except ImportError:
        err_console.print("[red]Install MCP extras: pip install 'codesentry[mcp]'[/red]")
        raise typer.Exit(2) from None
    run()


_PRE_COMMIT_HOOK = """#!/bin/sh
# CodeSentry pre-commit hook. Reviews staged changes before they are recorded.
#
# Catching a credential here means it never enters git history, which is the
# difference between deleting a line and rotating a production key.
#
# Bypass (use sparingly, never for secrets):  git commit --no-verify
exec codesentry check --scope staged --fail-on {fail_on} --quiet
"""

_PRE_PUSH_HOOK = """#!/bin/sh
# CodeSentry pre-push hook. Reviews everything the branch adds before it leaves
# your machine.
#
# This is the last point at which a secret is still private. After a push to a
# public remote, assume the credential is compromised and rotate it — deleting
# the commit does not help, because forks and clones keep the object.
#
# Bypass:  git push --no-verify
exec codesentry check --scope branch --fail-on {fail_on} --quiet
"""


@app.command(name="install-hooks")
def install_hooks(
    fail_on: Annotated[
        str, typer.Option("--fail-on", help="Severity that blocks the commit/push.")
    ] = "high",
    pre_commit: Annotated[bool, typer.Option("--pre-commit/--no-pre-commit")] = True,
    pre_push: Annotated[bool, typer.Option("--pre-push/--no-pre-push")] = True,
    force: Annotated[bool, typer.Option("--force", help="Overwrite existing hooks.")] = False,
) -> None:
    """Install git hooks so every commit and push is reviewed automatically.

    Two hooks, because they catch different things:

      pre-commit — the staged diff. Fastest feedback, stops the secret entering
                   history at all.
      pre-push   — everything the branch adds, plus full git-history scanning.
                   Catches a secret committed earlier in the branch that
                   pre-commit was bypassed for.
    """
    root = Path.cwd()
    try:
        severity_floor = Severity(fail_on.lower())
    except ValueError:
        err_console.print(f"[red]Unknown severity {fail_on!r}.[/red]")
        raise typer.Exit(2) from None

    git_dir = root / ".git"
    if not git_dir.exists():
        err_console.print(f"[red]{root} is not a git repository.[/red]")
        raise typer.Exit(2)

    # Respect core.hooksPath: writing to .git/hooks would silently do nothing
    # for anyone using husky, lefthook or a shared hooks directory.
    hooks_dir = git_dir / "hooks"
    try:
        from codesentry.security.sandbox import run_tool

        result = run_tool(["git", "config", "--get", "core.hooksPath"], cwd=root, timeout=10)
        configured = (result.stdout or "").strip()
        if result.returncode == 0 and configured:
            hooks_dir = (root / configured).resolve()
            console.print(f"[dim]core.hooksPath is set; using {hooks_dir}[/dim]")
    except Exception:  # noqa: BLE001 - fall back to the default location
        pass

    hooks_dir.mkdir(parents=True, exist_ok=True)

    wanted: list[tuple[str, str]] = []
    if pre_commit:
        wanted.append(("pre-commit", _PRE_COMMIT_HOOK.format(fail_on=severity_floor.value)))
    if pre_push:
        wanted.append(("pre-push", _PRE_PUSH_HOOK.format(fail_on=severity_floor.value)))

    if not wanted:
        err_console.print("[yellow]Nothing to install.[/yellow]")
        raise typer.Exit(0)

    installed: list[str] = []
    for name, body in wanted:
        target = hooks_dir / name
        if target.exists() and not force:
            existing = target.read_text(encoding="utf-8", errors="replace")
            if "codesentry" in existing:
                console.print(f"[dim]{name}: already installed[/dim]")
                continue
            err_console.print(
                f"[yellow]{name} already exists and is not ours. "
                f"Re-run with --force to replace it, or add this line yourself:[/yellow]\n"
                f"  codesentry check --scope "
                f"{'staged' if name == 'pre-commit' else 'branch'} "
                f"--fail-on {severity_floor.value} --quiet"
            )
            continue

        target.write_text(body, encoding="utf-8")
        target.chmod(0o755)
        installed.append(name)

    if installed:
        console.print(f"[green]Installed: {', '.join(installed)}[/green]")
    console.print(
        f"\nEvery commit and push is now reviewed, blocking at "
        f"[cyan]{severity_floor.value}[/cyan] or above."
    )
    console.print("[dim]Remove with: codesentry uninstall-hooks[/dim]")
    raise typer.Exit(0)


@app.command(name="uninstall-hooks")
def uninstall_hooks() -> None:
    """Remove the CodeSentry git hooks."""
    root = Path.cwd()
    hooks_dir = root / ".git" / "hooks"
    removed: list[str] = []
    for name in ("pre-commit", "pre-push"):
        target = hooks_dir / name
        if not target.exists():
            continue
        # Only remove hooks we wrote. Deleting someone else's is not ours to do.
        if "codesentry" in target.read_text(encoding="utf-8", errors="replace"):
            target.unlink()
            removed.append(name)
    if removed:
        console.print(f"[green]Removed: {', '.join(removed)}[/green]")
    else:
        console.print("[dim]No CodeSentry hooks were installed.[/dim]")
    raise typer.Exit(0)


@app.command(name="llm-check")
def llm_check(
    prompt_test: Annotated[
        bool, typer.Option("--live/--no-live", help="Actually call each provider.")
    ] = True,
) -> None:
    """Show which LLM providers are configured, and call each one to prove it works.

    Worth running once after setting keys. A retired model id or a bad key otherwise
    shows up only as a quietly skipped LLM pass, which looks identical to "the LLM
    found nothing".
    """
    from rich.table import Table

    from codesentry.llm.client import DEFAULT_MODELS, LlmConfig, _transport_for

    settings = get_settings()
    chain = settings.llm_chain()

    if not chain:
        err_console.print("[yellow]No LLM provider is configured.[/yellow]")
        console.print(
            "\nThe scanner works fully without one — the deterministic analysers\n"
            "(secrets, PII, patterns, git history) do not need an LLM.\n"
        )
        console.print("To enable the optional LLM pass, set two free-tier keys:\n")
        console.print("  [cyan]GEMINI_API_KEY[/cyan]  from https://aistudio.google.com/apikey")
        console.print("  [cyan]GROQ_API_KEY[/cyan]    from https://console.groq.com/keys")
        console.print("\nPut them in a [cyan].env[/cyan] file. See .env.example.")
        raise typer.Exit(0)

    table = Table(title="LLM provider chain", show_lines=False)
    table.add_column("order", style="dim", no_wrap=True)
    table.add_column("provider", style="cyan")
    table.add_column("model")
    table.add_column("key")
    table.add_column("status")

    ok_count = 0
    for index, config in enumerate(chain, start=1):
        key_hint = "—"
        if config.api_key:
            key_hint = f"…{config.api_key[-4:]}" if len(config.api_key) > 4 else "set"

        status = "[dim]not tested[/dim]"
        if prompt_test:
            try:
                transport = _transport_for(config.provider)
                probe = LlmConfig(
                    provider=config.provider,
                    api_key=config.api_key,
                    model=config.model,
                    # Generous enough that a reasoning model has room for the
                    # answer after thinking. A tiny budget makes a healthy
                    # provider look broken.
                    max_output_tokens=512,
                )
                reply = transport.complete(
                    'You are a JSON API. Reply with exactly {"ok":true} and nothing else.',
                    "Reply now.",
                    probe,
                )
                if reply and reply.strip():
                    status = "[green]working[/green]"
                    ok_count += 1
                else:
                    status = "[yellow]empty reply[/yellow]"
            except Exception as exc:  # noqa: BLE001 - report, never crash
                detail = redact_text(str(exc))
                status = f"[red]{type(exc).__name__}[/red] {detail}"

        table.add_row(str(index), config.provider, config.resolved_model(), key_hint, status)

    console.print(table)

    if prompt_test:
        if ok_count:
            console.print(
                f"[green]{ok_count} of {len(chain)} provider(s) working.[/green] "
                "The chain tries them in order and uses the first that answers."
            )
        else:
            err_console.print(
                "[red]No provider answered.[/red] Common causes: a wrong key, or a "
                "model id the provider has retired."
            )
            console.print(
                "\nOverride a model without changing code, e.g.:\n"
                "  [cyan]GROQ_MODEL=openai/gpt-oss-120b[/cyan]\n"
                "  [cyan]GEMINI_MODEL=gemini-2.5-flash[/cyan]\n"
            )
            console.print(f"Built-in defaults: {DEFAULT_MODELS}")
            raise typer.Exit(1)

    raise typer.Exit(0)


def redact_text(message: str) -> str:
    """Trim and redact a provider error before printing it."""
    from codesentry.security.redaction import redact

    return redact(message).replace("\n", " ")[:160]


@app.command()
def rules() -> None:
    """List every detection rule."""
    from rich.table import Table

    from codesentry.analyzers.insecure_patterns import RULES

    table = Table(title="Insecure-pattern rules", show_lines=False)
    table.add_column("rule id", style="cyan", no_wrap=True)
    table.add_column("severity")
    table.add_column("conf")
    table.add_column("languages", style="dim")
    for rule in sorted(RULES, key=lambda r: (-rule_rank(r), r.rule_id)):
        langs = ", ".join(sorted(rule.languages)) if rule.languages else "all"
        table.add_row(rule.rule_id, rule.severity.value, rule.confidence, langs)
    console.print(table)

    from codesentry.analyzers.secrets import PROVIDER_RULES

    table2 = Table(title="Credential rules")
    table2.add_column("rule id", style="cyan", no_wrap=True)
    table2.add_column("severity")
    for rule in PROVIDER_RULES:
        table2.add_row(rule.rule_id, rule.severity.value)
    console.print(table2)


def rule_rank(rule: object) -> int:
    severity = getattr(rule, "severity", None)
    return severity.rank if severity is not None else 0


def _command_names() -> frozenset[str]:
    """Every registered subcommand name, read from Typer itself.

    This was previously a hand-written set, which silently went stale: adding
    `login` without updating the list made `codesentry login --token X` parse as
    plain English and get routed to `ask`. Deriving it from the registry means a
    new command can never be misrouted again.
    """
    names: set[str] = set()
    for command in app.registered_commands:
        if command.name:
            names.add(command.name)
        elif command.callback is not None:
            # Typer converts function_name to command-name.
            names.add(command.callback.__name__.replace("_", "-"))
    return frozenset(names)


#: Every real subcommand. Used to decide whether argv is a command or a sentence.
_COMMANDS = _command_names()


def _looks_like_a_sentence(argv: list[str]) -> bool:
    """True when argv is plain English rather than a subcommand.

    Lets `codesentry "check auth.py for secrets"` work without typing `ask`.
    Conservative on purpose: anything starting with a known command or an option
    flag is left alone, so this can never shadow a real command or swallow a typo
    that Typer would otherwise report helpfully.
    """
    if not argv:
        return False
    first = argv[0]
    if first in _COMMANDS or first.startswith("-"):
        return False
    # A single bare token is far more likely a mistyped command than a request,
    # and Typer's "no such command" error is more useful than a guess.
    if len(argv) == 1 and " " not in first:
        return False
    return True


def main_entrypoint() -> int:
    """Console-script entry point with the natural-language shorthand."""
    argv = sys.argv[1:]
    if _looks_like_a_sentence(argv):
        sys.argv = [sys.argv[0], "ask", *argv]
    return app()  # type: ignore[no-any-return]


if __name__ == "__main__":
    sys.exit(main_entrypoint())
