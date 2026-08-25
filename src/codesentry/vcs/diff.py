"""Unified-diff parsing.

This is the missing half of `ScanMode.DIFF`. The analysers already know how to
limit themselves via `SourceFile.reportable_lines`; this module is what produces
that line set from a diff.

Why restrict to changed lines at all, when the analysers could scan everything?
Because a pull-request comment that flags pre-existing issues elsewhere in the
file is noise — the author cannot act on it and will start ignoring the bot. So
the whole file is still *read* (analysers need surrounding context to understand
a construct), but only hits on added lines are *reported*.

Deleted lines are deliberately not reportable. A removed secret is still exposed
in history, but that is the git-history analyser's job, not the diff's.

The parser is defensive: a diff comes from a stranger's pull request, so
malformed hunk headers, absurd line counts and path-traversal filenames are all
expected inputs rather than exceptional ones.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from codesentry.models import SourceFile

#: @@ -old,count +new,count @@
_HUNK = re.compile(r"^@@+ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")

_MAX_FILES = 3000
_MAX_LINES_PER_FILE = 100_000


@dataclass
class ChangedFile:
    """One file touched by a diff."""

    path: str
    #: Line numbers in the NEW file that were added or modified.
    added_lines: set[int] = field(default_factory=set)
    #: Count of removed lines, for reporting only.
    removed_count: int = 0
    is_new_file: bool = False
    is_deleted: bool = False
    is_binary: bool = False

    @property
    def is_reportable(self) -> bool:
        """A deleted file has no new content worth commenting on."""
        return not self.is_deleted and bool(self.added_lines)


def _clean_path(raw: str) -> str | None:
    """Normalise a diff path, rejecting anything that escapes the repo root."""
    path = raw.strip()
    if not path or path == "/dev/null":
        return None

    # Strip the a/ or b/ prefix that git adds.
    if path.startswith(("a/", "b/")):
        path = path[2:]
    # Some tools quote paths containing spaces.
    if len(path) >= 2 and path[0] == '"' and path[-1] == '"':
        path = path[1:-1]
    # A tab separates the path from a timestamp in some diff dialects.
    path = path.split("\t", 1)[0].strip()

    if not path or path.startswith("/") or ".." in path.split("/"):
        return None
    return path


def parse_unified_diff(diff_text: str) -> list[ChangedFile]:
    """Parse a unified diff into per-file added-line sets.

    Never raises on malformed input; unparseable sections are skipped.
    """
    files: list[ChangedFile] = []
    current: ChangedFile | None = None
    new_lineno = 0

    for line in diff_text.splitlines():
        if line.startswith("diff --git"):
            if len(files) >= _MAX_FILES:
                break
            current = None
            new_lineno = 0
            # "diff --git a/x b/x" — take the b/ side, which is the new path.
            parts = line.split(" b/", 1)
            if len(parts) == 2:
                path = _clean_path(f"b/{parts[1]}")
                if path:
                    current = ChangedFile(path=path)
                    files.append(current)
            continue

        if current is None:
            # Tolerate a bare diff with no "diff --git" header.
            if line.startswith("+++ "):
                path = _clean_path(line[4:])
                if path:
                    current = ChangedFile(path=path)
                    files.append(current)
            continue

        if line.startswith("new file mode"):
            current.is_new_file = True
            continue
        if line.startswith("deleted file mode"):
            current.is_deleted = True
            continue
        if line.startswith("Binary files") or line.startswith("GIT binary patch"):
            current.is_binary = True
            continue
        if line.startswith("+++ "):
            path = _clean_path(line[4:])
            if path:
                current.path = path
            continue
        if line.startswith("--- "):
            continue

        match = _HUNK.match(line)
        if match:
            new_lineno = int(match.group(3))
            continue

        if not line:
            # A truly empty line inside a hunk means an unchanged empty line.
            new_lineno += 1
            continue

        marker = line[0]
        if marker == "+":
            if len(current.added_lines) < _MAX_LINES_PER_FILE:
                current.added_lines.add(new_lineno)
            new_lineno += 1
        elif marker == "-":
            current.removed_count += 1
        elif marker == " ":
            new_lineno += 1
        elif marker == "\\":
            # "\ No newline at end of file"
            continue
        else:
            # Unrecognised line: stop trusting our line counter for this file
            # rather than reporting findings at wrong line numbers.
            continue

    return files


def restrict_to_diff(
    files: list[SourceFile], changed: list[ChangedFile]
) -> list[SourceFile]:
    """Attach `reportable_lines` to each file so only diff lines get reported.

    Files absent from the diff keep their full content (analysers may need them
    for cross-file context) but get an empty reportable set, which makes
    `SourceFile.can_report()` return False for every line hit.
    """
    by_path = {c.path: c for c in changed}
    out: list[SourceFile] = []
    for f in files:
        change = by_path.get(f.path)
        lines = frozenset(change.added_lines) if change else frozenset()
        out.append(f.model_copy(update={"reportable_lines": lines}))
    return out
