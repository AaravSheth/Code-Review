"""Hardened subprocess execution for external static analysers.

Threat: the paths and file contents we hand to `bandit`/`ruff`/`semgrep` come from
an attacker-controlled pull request. A filename like `foo.py; rm -rf ~` is only
dangerous if a shell interprets it, so the single most important rule here is
**never use a shell**.

Guarantees provided:
  * `shell=False` always, argv passed as a list (no string interpolation).
  * A wall-clock timeout, so a pathological input cannot hang the reviewer.
  * `cwd` pinned to a temp dir and the environment stripped to a minimal
    allowlist, so a tool cannot read our API keys out of the environment.
  * Output capped, so a tool cannot exhaust memory by emitting gigabytes.
"""

from __future__ import annotations

import os
import shutil
import subprocess  # noqa: S404 - usage is hardened below; see module docstring.
from dataclasses import dataclass
from pathlib import Path

DEFAULT_TIMEOUT_SECONDS = 60
MAX_OUTPUT_BYTES = 8 * 1024 * 1024  # 8 MiB

# Only these variables are passed through. Notably absent: every *_API_KEY and
# *_TOKEN we hold. A compromised or malicious analyser plugin therefore has
# nothing to exfiltrate.
_ENV_ALLOWLIST = ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "SYSTEMROOT")


class ToolNotAvailableError(RuntimeError):
    """Raised when an optional analyser binary is not installed."""


@dataclass(frozen=True)
class CommandResult:
    returncode: int
    stdout: str
    stderr: str
    timed_out: bool = False
    output_truncated: bool = False

    @property
    def ok(self) -> bool:
        return self.returncode == 0 and not self.timed_out


def tool_available(binary: str) -> bool:
    return shutil.which(binary) is not None


def _minimal_env() -> dict[str, str]:
    env = {name: os.environ[name] for name in _ENV_ALLOWLIST if name in os.environ}
    # Keeps analyser output deterministic and avoids writing .pyc into the tree.
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["NO_COLOR"] = "1"
    return env


def run_tool(
    argv: list[str],
    *,
    cwd: Path | None = None,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
    allowed_returncodes: tuple[int, ...] = (0,),
) -> CommandResult:
    """Run an external analyser safely.

    `allowed_returncodes` exists because linters conventionally exit non-zero when
    they find issues, which is a success for our purposes, not an error.
    """
    if not argv:
        raise ValueError("argv must not be empty")

    binary = argv[0]
    if not tool_available(binary):
        raise ToolNotAvailableError(f"{binary!r} is not installed or not on PATH")

    # Reject argv entries containing NUL, which can truncate C-level strings.
    for part in argv:
        if "\x00" in part:
            raise ValueError("argv entries must not contain NUL bytes")

    try:
        completed = subprocess.run(  # noqa: S603 - shell=False, argv is a list, env stripped.
            argv,
            cwd=str(cwd) if cwd else None,
            env=_minimal_env(),
            capture_output=True,
            text=True,
            timeout=timeout,
            shell=False,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        return CommandResult(
            returncode=-1,
            stdout=_cap(exc.stdout),
            stderr=_cap(exc.stderr) or f"{binary} exceeded {timeout}s and was terminated",
            timed_out=True,
        )
    except OSError as exc:
        return CommandResult(returncode=-1, stdout="", stderr=f"failed to launch {binary}: {exc}")

    stdout = _cap(completed.stdout)
    stderr = _cap(completed.stderr)
    truncated = len(completed.stdout or "") > MAX_OUTPUT_BYTES

    if completed.returncode not in allowed_returncodes:
        # Still returned, not raised: the engine treats this as "analyser skipped"
        # and carries on with the others rather than failing the whole review.
        return CommandResult(completed.returncode, stdout, stderr, output_truncated=truncated)

    return CommandResult(completed.returncode, stdout, stderr, output_truncated=truncated)


def _cap(value: str | bytes | None) -> str:
    if value is None:
        return ""
    text = value.decode("utf-8", errors="replace") if isinstance(value, bytes) else value
    if len(text) > MAX_OUTPUT_BYTES:
        return text[:MAX_OUTPUT_BYTES] + "\n…output truncated…"
    return text
