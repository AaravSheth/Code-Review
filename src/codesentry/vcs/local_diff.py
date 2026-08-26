"""Diffs from the local git repository.

Powers the pre-commit path: "review what I'm about to commit". This is the highest
-value moment to run a scanner, because a secret caught here never enters history
at all, and so never needs rotating.

Three scopes:

  * `staged`    — `git diff --cached`. Exactly what `git commit` would record.
  * `unstaged`  — `git diff`. Work in progress.
  * `branch`    — `git diff <base>...HEAD`. Everything this branch adds, which is
                  what a reviewer of the eventual pull request will see.

`...` (three dots) is deliberate for the branch scope: it diffs against the merge
base rather than the current tip of the base branch, so commits that landed on
main after this branch started are not misattributed to the author.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from codesentry.security.sandbox import ToolNotAvailableError, run_tool
from codesentry.vcs.diff import ChangedFile, parse_unified_diff

DIFF_TIMEOUT = 60


class LocalDiffError(RuntimeError):
    """Raised when a local diff cannot be produced. Message is user-safe."""


@dataclass(frozen=True)
class LocalDiff:
    changed: list[ChangedFile]
    scope: str
    base: str | None = None

    @property
    def added_line_count(self) -> int:
        return sum(len(c.added_lines) for c in self.changed)

    @property
    def reportable_files(self) -> list[ChangedFile]:
        return [c for c in self.changed if c.is_reportable]

    def summary(self) -> str:
        return (
            f"{len(self.reportable_files)} changed file(s), "
            f"{self.added_line_count} added line(s) [{self.scope}]"
        )


def is_git_repo(root: Path) -> bool:
    return (root / ".git").exists()


def _git(root: Path, *args: str) -> str:
    try:
        result = run_tool(["git", *args], cwd=root, timeout=DIFF_TIMEOUT)
    except ToolNotAvailableError as exc:
        raise LocalDiffError("git is not installed.") from exc
    if result.timed_out:
        raise LocalDiffError("git took too long to produce the diff.")
    if result.returncode != 0:
        detail = (result.stderr or "").strip().splitlines()
        raise LocalDiffError(detail[-1] if detail else "git failed.")
    return result.stdout


def collect_local_diff(root: Path, scope: str = "staged", base: str | None = None) -> LocalDiff:
    """Produce a `LocalDiff` for the requested scope."""
    root = root.resolve()
    if not is_git_repo(root):
        raise LocalDiffError(f"{root} is not a git repository.")

    # `-U0` would be cheaper but removes the context lines analysers use to
    # understand a construct, so keep the default context.
    common = ["--no-color", "--no-ext-diff", "--find-renames"]

    if scope == "staged":
        text = _git(root, "diff", "--cached", *common)
    elif scope == "unstaged":
        text = _git(root, "diff", *common)
    elif scope == "working":
        text = _git(root, "diff", "HEAD", *common)
    elif scope == "branch":
        resolved_base = base or _default_base(root)
        text = _git(root, "diff", *common, f"{resolved_base}...HEAD")
        return LocalDiff(parse_unified_diff(text), scope="branch", base=resolved_base)
    else:
        raise LocalDiffError(
            f"Unknown diff scope {scope!r}. Use staged, unstaged, working or branch."
        )

    return LocalDiff(parse_unified_diff(text), scope=scope)


def _default_base(root: Path) -> str:
    """Best guess at the branch this work will merge into."""
    for candidate in ("origin/HEAD", "origin/main", "origin/master", "main", "master"):
        try:
            _git(root, "rev-parse", "--verify", "--quiet", candidate)
        except LocalDiffError:
            continue
        if candidate == "origin/HEAD":
            # Resolve the symbolic ref to a real branch name.
            try:
                full = _git(root, "symbolic-ref", "--short", "origin/HEAD").strip()
                if full:
                    return full
            except LocalDiffError:
                continue
        return candidate
    raise LocalDiffError(
        "Could not determine a base branch. Pass one explicitly, e.g. --base main."
    )


def current_branch(root: Path) -> str | None:
    try:
        name = _git(root, "rev-parse", "--abbrev-ref", "HEAD").strip()
    except LocalDiffError:
        return None
    return name or None


def origin_slug(root: Path) -> str | None:
    """Read `owner/repo` from the origin remote, for inferring a PR target.

    Handles both SSH (`git@github.com:o/r.git`) and HTTPS remote formats. Returns
    None rather than raising, since a missing remote is normal.
    """
    try:
        url = _git(root, "remote", "get-url", "origin").strip()
    except LocalDiffError:
        return None
    if not url:
        return None

    if url.startswith("git@") and ":" in url:
        path = url.split(":", 1)[1]
    elif "://" in url:
        path = url.split("://", 1)[1].split("/", 1)[-1]
    else:
        path = url

    path = path.removesuffix(".git").strip("/")
    parts = [p for p in path.split("/") if p]
    if len(parts) >= 2:
        return f"{parts[-2]}/{parts[-1]}"
    return None
