"""Repository acquisition and file-tree walking.

Design constraints, because this runs on a public service against a stranger's
repository:

  * We CLONE but never BUILD and never EXECUTE. No `npm install`, no
    `pip install -r`, no running the project's own tooling. Executing code from
    an arbitrary repository would be a trivial remote-code-execution hole, and it
    is the single most common way scanning services get compromised.
  * Every dimension is capped: total bytes, file count, individual file size, and
    wall-clock time. Otherwise a repository full of huge blobs is a
    denial-of-service.
  * `--depth` is bounded so history scanning stays cheap, and submodules are
    never initialised (a submodule URL is attacker-controlled and would bypass
    the URL guard entirely).
  * Symlinks are read as links, never followed outside the clone root, which
    prevents a repo from pointing at `/etc/passwd`.
"""

from __future__ import annotations

import shutil
import tempfile
import time
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from codesentry.models import CommitInfo, FileKind, RepoTarget, SourceFile
from codesentry.security.sandbox import ToolNotAvailableError, run_tool, tool_available
from codesentry.security.url_guard import ValidatedRepoUrl

# --- Resource limits ---------------------------------------------------------------
MAX_TOTAL_BYTES = 120 * 1024 * 1024      # 120 MiB of text
MAX_FILE_BYTES = 1024 * 1024             # 1 MiB per file
MAX_FILES = 6000
CLONE_TIMEOUT_SECONDS = 120
HISTORY_DEPTH = 300                      # commits fetched for message scanning

# Directories never worth scanning: vendored code and build output.
SKIP_DIRS = frozenset(
    {
        ".git", "node_modules", "vendor", "dist", "build", "out", "target",
        "__pycache__", ".venv", "venv", "env", ".mypy_cache", ".pytest_cache",
        ".ruff_cache", ".next", ".nuxt", ".svelte-kit", ".turbo", ".cache",
        "coverage", "htmlcov", ".tox", ".gradle", "Pods", ".terraform",
        ".idea", ".vscode", "site-packages", "bower_components", ".serverless",
    }
)

# Extensions that are binary or generated; reading them wastes budget.
SKIP_SUFFIXES = frozenset(
    {
        ".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico", ".svg",
        ".mp3", ".mp4", ".mov", ".avi", ".webm", ".wav", ".ogg", ".flac",
        ".zip", ".gz", ".tar", ".bz2", ".xz", ".7z", ".rar", ".jar", ".war",
        ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".odt",
        ".woff", ".woff2", ".ttf", ".otf", ".eot",
        ".so", ".dylib", ".dll", ".exe", ".bin", ".o", ".a", ".class", ".pyc",
        ".wasm", ".pack", ".idx", ".db", ".sqlite", ".sqlite3", ".mo",
        ".map", ".min.js", ".min.css",
    }
)

LOCKFILE_NAMES = frozenset(
    {
        "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock",
        "Pipfile.lock", "Gemfile.lock", "composer.lock", "Cargo.lock",
        "go.sum", "bun.lockb",
    }
)

DOC_SUFFIXES = frozenset({".md", ".mdx", ".rst", ".txt", ".adoc"})
CONFIG_SUFFIXES = frozenset({".yml", ".yaml", ".toml", ".ini", ".cfg", ".conf", ".env", ".properties"})
DATA_SUFFIXES = frozenset({".json", ".csv", ".tsv", ".xml", ".sql", ".ndjson"})


class RepoIngestError(RuntimeError):
    """Raised when a repository cannot be fetched. Message is user-safe."""


@dataclass
class IngestedRepo:
    """A cloned repository plus the files and commits we extracted from it."""

    root: Path
    target: RepoTarget
    files: list[SourceFile] = field(default_factory=list)
    commits: list[CommitInfo] = field(default_factory=list)
    skipped_binary: int = 0
    skipped_large: int = 0
    skipped_ignored: int = 0
    bytes_scanned: int = 0
    hit_file_cap: bool = False
    _tempdir: str | None = None

    def cleanup(self) -> None:
        """Delete the clone. Always call this — clones are attacker-supplied data."""
        if self._tempdir:
            shutil.rmtree(self._tempdir, ignore_errors=True)
            self._tempdir = None

    def __enter__(self) -> IngestedRepo:
        return self

    def __exit__(self, *exc: object) -> None:
        self.cleanup()


def _classify(path: Path, rel: str) -> FileKind:
    name = path.name
    suffix = path.suffix.lower()
    low = rel.lower()

    if name in LOCKFILE_NAMES:
        return FileKind.LOCKFILE
    if any(
        marker in low
        for marker in ("/test", "test_", "_test.", ".test.", ".spec.", "/spec/", "__tests__", "/fixtures/")
    ):
        return FileKind.TEST
    if suffix in DOC_SUFFIXES:
        return FileKind.DOCS
    if suffix in CONFIG_SUFFIXES or name.startswith(".env"):
        return FileKind.CONFIG
    if suffix in DATA_SUFFIXES:
        return FileKind.DATA
    return FileKind.SOURCE


def _looks_binary(chunk: bytes) -> bool:
    if b"\x00" in chunk:
        return True
    # Heuristic: a high proportion of non-text bytes means binary.
    text_chars = bytes(range(0x20, 0x7F)) + b"\n\r\t\f\b"
    non_text = sum(1 for b in chunk if b not in text_chars)
    return len(chunk) > 0 and non_text / len(chunk) > 0.30


def clone_repository(validated: ValidatedRepoUrl, *, ref: str | None = None) -> IngestedRepo:
    """Shallow-clone a validated repository URL into a temp dir."""
    if not tool_available("git"):
        raise RepoIngestError("git is not available on the server.")

    tempdir = tempfile.mkdtemp(prefix="codesentry-")
    dest = Path(tempdir) / "repo"

    argv = [
        "git",
        "-c", "core.symlinks=false",       # do not materialise symlinks at all
        "-c", "protocol.ext.allow=never",  # block the ext:: transport (RCE vector)
        "-c", "protocol.file.allow=never",
        "-c", "credential.helper=",        # never consult a credential helper
        "clone",
        "--depth", str(HISTORY_DEPTH),
        "--no-tags",
        "--single-branch",
        "--no-recurse-submodules",         # submodule URLs bypass our URL guard
        "--quiet",
    ]
    if ref:
        argv += ["--branch", ref]
    argv += [validated.clone_url, str(dest)]

    try:
        result = run_tool(argv, timeout=CLONE_TIMEOUT_SECONDS, allowed_returncodes=(0,))
    except ToolNotAvailableError as exc:
        shutil.rmtree(tempdir, ignore_errors=True)
        raise RepoIngestError(str(exc)) from exc

    if result.timed_out:
        shutil.rmtree(tempdir, ignore_errors=True)
        raise RepoIngestError("The repository took too long to download. It may be very large.")
    if result.returncode != 0 or not dest.exists():
        shutil.rmtree(tempdir, ignore_errors=True)
        detail = (result.stderr or "").strip().splitlines()
        hint = detail[-1] if detail else "clone failed"
        # Avoid echoing the whole git error, which can contain internal paths.
        if "not found" in hint.lower() or "repository" in hint.lower():
            raise RepoIngestError("Repository not found, or it is private.")
        raise RepoIngestError("Could not download the repository.")

    target = RepoTarget(
        url=f"https://{validated.host}/{validated.slug}",
        owner=validated.owner,
        name=validated.repo,
        ref=ref,
        is_public=True,
    )

    return IngestedRepo(root=dest, target=target, _tempdir=tempdir)


def local_repository(path: Path) -> IngestedRepo:
    """Wrap an existing local directory (used by the CLI and by tests)."""
    resolved = path.resolve()
    if not resolved.is_dir():
        raise RepoIngestError(f"{path} is not a directory")
    return IngestedRepo(
        root=resolved,
        target=RepoTarget(name=resolved.name),
        _tempdir=None,  # never delete a user's own directory
    )


def collect_files(repo: IngestedRepo) -> list[SourceFile]:
    """Walk the tree and read every eligible file, respecting all caps."""
    files: list[SourceFile] = []
    total_bytes = 0
    root = repo.root

    for path in _walk(root):
        if len(files) >= MAX_FILES:
            repo.hit_file_cap = True
            break

        rel = path.relative_to(root).as_posix()
        suffix = path.suffix.lower()

        # Cheap extension filter before touching the disk.
        if suffix in SKIP_SUFFIXES or rel.endswith((".min.js", ".min.css")):
            repo.skipped_binary += 1
            continue

        try:
            stat = path.stat()
        except OSError:
            repo.skipped_ignored += 1
            continue

        if stat.st_size > MAX_FILE_BYTES:
            repo.skipped_large += 1
            files.append(
                SourceFile(
                    path=rel,
                    content="",
                    kind=_classify(path, rel),
                    size_bytes=stat.st_size,
                    truncated=True,
                )
            )
            continue

        if total_bytes + stat.st_size > MAX_TOTAL_BYTES:
            repo.hit_file_cap = True
            break

        try:
            raw = path.read_bytes()
        except OSError:
            repo.skipped_ignored += 1
            continue

        if _looks_binary(raw[:8192]):
            repo.skipped_binary += 1
            files.append(
                SourceFile(
                    path=rel, content="", kind=FileKind.BINARY,
                    size_bytes=stat.st_size, is_binary=True,
                )
            )
            continue

        text = raw.decode("utf-8", errors="replace")
        total_bytes += stat.st_size
        files.append(
            SourceFile(
                path=rel,
                content=text,
                kind=_classify(path, rel),
                size_bytes=stat.st_size,
            )
        )

    repo.bytes_scanned = total_bytes
    repo.files = files
    return files


def _walk(root: Path) -> Iterator[Path]:
    """Depth-first walk that prunes skip-dirs and never follows symlinks out."""
    stack = [root]
    while stack:
        current = stack.pop()
        try:
            entries = list(current.iterdir())
        except OSError:
            continue
        for entry in entries:
            try:
                # Never follow a symlink: a repo can point one at /etc or at a
                # directory outside the clone.
                if entry.is_symlink():
                    continue
                if entry.is_dir():
                    if entry.name in SKIP_DIRS:
                        continue
                    stack.append(entry)
                elif entry.is_file():
                    yield entry
            except OSError:
                continue


_COMMIT_SEP = "\x1e"
_FIELD_SEP = "\x1f"


def collect_commits(repo: IngestedRepo, limit: int = HISTORY_DEPTH) -> list[CommitInfo]:
    """Read commit metadata for message scanning.

    Uses control characters as delimiters so a commit message containing pipes,
    newlines or quotes cannot corrupt the parse — a real concern, since commit
    messages are attacker-controlled.
    """
    if not (repo.root / ".git").exists():
        return []

    fmt = _FIELD_SEP.join(["%H", "%an", "%ae", "%aI", "%s", "%b"]) + _COMMIT_SEP
    result = run_tool(
        ["git", "log", f"--max-count={limit}", f"--pretty=format:{fmt}"],
        cwd=repo.root,
        timeout=45,
        allowed_returncodes=(0,),
    )
    if result.returncode != 0:
        return []

    commits: list[CommitInfo] = []
    for block in result.stdout.split(_COMMIT_SEP):
        chunk = block.strip("\n")
        if not chunk.strip():
            continue
        parts = chunk.split(_FIELD_SEP)
        if len(parts) < 5:
            continue
        commits.append(
            CommitInfo(
                sha=parts[0].strip(),
                author_name=parts[1],
                author_email=parts[2],
                date=parts[3],
                subject=parts[4],
                body=parts[5] if len(parts) > 5 else "",
            )
        )

    repo.commits = commits
    if repo.target:
        repo.target = repo.target.model_copy(update={"commit_count": len(commits)})
    return commits


def files_from_paths(root: Path, paths: Sequence[Path], repo: IngestedRepo | None = None) -> list[SourceFile]:
    """Read an explicit list of files, applying the same caps as a full walk.

    Used by the natural-language front-end when a request names particular files
    ("check auth.py and settings.py"). Paths outside `root` are dropped rather
    than read, so a crafted request cannot pull in `/etc/passwd`.
    """
    root = root.resolve()
    files: list[SourceFile] = []
    total_bytes = 0
    seen: set[str] = set()

    for raw in paths:
        if len(files) >= MAX_FILES:
            if repo is not None:
                repo.hit_file_cap = True
            break

        path = raw if raw.is_absolute() else (root / raw)
        try:
            resolved = path.resolve()
        except OSError:
            continue

        # Containment check: never read outside the project root.
        try:
            rel = resolved.relative_to(root).as_posix()
        except ValueError:
            continue

        if rel in seen or not resolved.is_file() or resolved.is_symlink():
            continue
        seen.add(rel)

        try:
            stat = resolved.stat()
        except OSError:
            continue

        if stat.st_size > MAX_FILE_BYTES:
            if repo is not None:
                repo.skipped_large += 1
            files.append(
                SourceFile(
                    path=rel, content="", kind=_classify(resolved, rel),
                    size_bytes=stat.st_size, truncated=True,
                )
            )
            continue

        if total_bytes + stat.st_size > MAX_TOTAL_BYTES:
            if repo is not None:
                repo.hit_file_cap = True
            break

        try:
            data = resolved.read_bytes()
        except OSError:
            continue

        if _looks_binary(data[:8192]):
            if repo is not None:
                repo.skipped_binary += 1
            files.append(
                SourceFile(
                    path=rel, content="", kind=FileKind.BINARY,
                    size_bytes=stat.st_size, is_binary=True,
                )
            )
            continue

        total_bytes += stat.st_size
        files.append(
            SourceFile(
                path=rel,
                content=data.decode("utf-8", errors="replace"),
                kind=_classify(resolved, rel),
                size_bytes=stat.st_size,
            )
        )

    if repo is not None:
        repo.bytes_scanned = total_bytes
        repo.files = files
    return files
