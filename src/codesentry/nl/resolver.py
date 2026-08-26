"""Resolve the file references in a natural-language request to real paths.

This is the part that makes NL input trustworthy. A phrase like "check auth.py
and the config" has to become an explicit, verified list of paths *before*
anything runs, so the plan can be shown back to the user. Guessing silently is
what makes NL interfaces feel unreliable; resolving explicitly and reporting what
could not be resolved is what makes them usable.

Resolution strategies, in order of confidence:

  1. An exact path that exists on disk.
  2. A glob (`src/**/*.py`, `*.env`).
  3. A bare filename matched against the tree (`auth.py` -> `src/api/auth.py`).
  4. A language name ("all python files") expanded to that language's suffixes.
  5. A stem match ("the config") against filenames.

Anything left over is returned as unresolved rather than quietly dropped.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

#: Language words a user is likely to type, mapped to file suffixes.
LANGUAGE_SUFFIXES: dict[str, tuple[str, ...]] = {
    "python": (".py", ".pyi"),
    "py": (".py", ".pyi"),
    "javascript": (".js", ".jsx", ".mjs", ".cjs"),
    "js": (".js", ".jsx", ".mjs", ".cjs"),
    "typescript": (".ts", ".tsx", ".mts", ".cts"),
    "ts": (".ts", ".tsx", ".mts", ".cts"),
    "go": (".go",),
    "golang": (".go",),
    "rust": (".rs",),
    "java": (".java",),
    "kotlin": (".kt",),
    "ruby": (".rb",),
    "php": (".php",),
    "shell": (".sh", ".bash", ".zsh"),
    "bash": (".sh", ".bash"),
    "sql": (".sql",),
    "yaml": (".yml", ".yaml"),
    "json": (".json",),
    "toml": (".toml",),
    "terraform": (".tf", ".tfvars"),
    "dockerfile": (".dockerfile",),
    "markdown": (".md", ".mdx"),
    "docs": (".md", ".mdx", ".rst", ".txt"),
    "config": (".yml", ".yaml", ".toml", ".ini", ".cfg", ".conf", ".env"),
    "env": (".env",),
}

#: Words that look like paths but are English. Prevents "check the code" from
#: resolving "code" to a directory.
_STOPWORDS = frozenset(
    {
        # verbs / requests
        "check", "scan", "review", "audit", "look", "see", "find", "run", "give",
        "show", "tell", "make", "sure", "verify", "inspect", "analyse", "analyze",
        "skip", "exclude", "include", "ignore", "use", "using", "without", "with",
        "post", "leave", "add", "write", "read", "explain", "list", "start",
        # determiners / filler
        "all", "every", "these", "this", "those", "that", "the", "a", "an",
        "and", "or", "for", "in", "on", "at", "of", "to", "from", "by", "as",
        "my", "our", "its", "it", "me", "you", "i", "we", "am", "is", "are",
        "was", "were", "be", "been", "do", "does", "did", "don't", "not", "no",
        "please", "just", "only", "also", "then", "than", "but", "if", "so",
        "what", "which", "when", "where", "why", "how", "about", "into", "out",
        "up", "down", "over", "under", "again", "any", "some", "more", "most",
        # nouns that describe the request rather than a target
        "files", "file", "folder", "folders", "directory", "directories",
        "repo", "repository", "repos", "code", "codebase", "project", "module",
        "modules", "everything", "anything", "thing", "things", "stuff",
        "two", "three", "four", "both", "each", "other", "others",
        "issues", "issue", "problems", "problem", "bugs", "bug", "errors",
        "security", "vulnerabilities", "vulnerability", "secrets", "secret",
        "credentials", "credential", "passwords", "password", "tokens", "token",
        "keys", "key", "pii", "privacy", "changes", "change", "diff", "diffs",
        "staged", "unstaged", "commit", "commits", "committed", "push", "pushed",
        "branch", "history", "message", "messages", "hardcoded", "hardcode",
        "quick", "quickly", "fast", "deep", "thorough", "full", "complete",
        "critical", "high", "medium", "low", "info", "severity", "serious",
        "minor", "major", "report", "output", "format", "json", "sarif",
        "markdown", "console", "terminal", "comment", "comments", "llm", "ai",
        "model", "static", "tools", "tool", "lint", "linting", "findings",
        "finding", "everything", "fail", "block", "gate", "before", "after",
        "new", "old", "latest", "current", "whole", "entire", "rest",
    }
)

_SKIP_DIRS = frozenset(
    {
        ".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build",
        ".mypy_cache", ".pytest_cache", ".ruff_cache", "site-packages", ".tox",
        "target", "out", "coverage", "htmlcov", ".next", ".idea", ".vscode",
    }
)

MAX_RESOLVED = 500

#: A token that plausibly names a file or directory.
_PATH_TOKEN = re.compile(r"^[\w./\-*@\[\]{}]+$")


@dataclass
class Resolution:
    """What the resolver made of the request."""

    paths: list[Path] = field(default_factory=list)
    #: Phrases that looked like targets but matched nothing.
    unresolved: list[str] = field(default_factory=list)
    #: How each path was found, for showing the plan back to the user.
    reasons: dict[str, str] = field(default_factory=dict)
    #: True when the request named no target at all, so the caller should
    #: default to the whole repository.
    used_default: bool = False

    def add(self, path: Path, reason: str, root: Path) -> None:
        if path in self.paths or len(self.paths) >= MAX_RESOLVED:
            return
        self.paths.append(path)
        try:
            key = path.relative_to(root).as_posix()
        except ValueError:
            key = str(path)
        self.reasons.setdefault(key, reason)


def _walk(root: Path) -> list[Path]:
    """Every file under root, pruning uninteresting directories."""
    out: list[Path] = []
    stack = [root]
    while stack:
        current = stack.pop()
        try:
            entries = list(current.iterdir())
        except OSError:
            continue
        for entry in entries:
            try:
                if entry.is_symlink():
                    continue
                if entry.is_dir():
                    if entry.name not in _SKIP_DIRS:
                        stack.append(entry)
                elif entry.is_file():
                    out.append(entry)
            except OSError:
                continue
    return out


def _inside(path: Path, root: Path) -> bool:
    """Guard against a request escaping the project root via `../`."""
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError:
        return False
    return True


def _looks_like_path(token: str) -> bool:
    """A token containing a separator, extension or glob char is a real target.

    This distinction drives the whole resolver: a path-like token that matches
    nothing is an error worth reporting, whereas a bare English word that matches
    nothing is just prose and must be dropped silently. Conflating the two is what
    produces "could not resolve: the, and, please".
    """
    return any(ch in token for ch in "/.*?[")


def resolve_targets(text: str, root: Path, *, tokens: list[str] | None = None) -> Resolution:
    """Find the files and directories a request refers to."""
    root = root.resolve()
    result = Resolution()

    candidates = tokens if tokens is not None else _candidate_tokens(text)
    tree: list[Path] | None = None

    # Language words are matched against the prose only, with path-like tokens
    # removed first. Otherwise "config.py" contains the word "config" and would
    # expand to every .yaml/.toml/.ini file in the project.
    prose = text
    for token in candidates:
        if _looks_like_path(token):
            prose = prose.replace(token, " ")
    lowered = prose.lower()

    for token in candidates:
        # 1. An exact path.
        direct = (root / token) if not Path(token).is_absolute() else Path(token)
        if direct.exists() and _inside(direct, root):
            if direct.is_dir():
                if tree is None:
                    tree = _walk(root)
                for path in tree:
                    if _inside(path, direct):
                        result.add(path, f"inside directory {token}", root)
            else:
                result.add(direct, f"named directly: {token}", root)
            continue

        # 2. A glob.
        if any(ch in token for ch in "*?["):
            matched = [p for p in root.glob(token) if p.is_file() and _inside(p, root)]
            if matched:
                for path in matched:
                    result.add(path, f"matched glob {token}", root)
                continue
            result.unresolved.append(token)
            continue

        # 3. A bare filename somewhere in the tree.
        if tree is None:
            tree = _walk(root)
        name_hits = [p for p in tree if p.name == token]
        if name_hits:
            for path in name_hits:
                result.add(path, f"filename match for {token}", root)
            continue

        # 4. A stem match, e.g. "config" -> config.py, config.yaml.
        stem_hits = [p for p in tree if p.stem == token]
        if stem_hits:
            for path in stem_hits:
                result.add(path, f"stem match for {token}", root)
            continue

        # Only a path-like token that matched nothing is worth reporting. A bare
        # word is ordinary prose the parser has no use for.
        if _looks_like_path(token):
            result.unresolved.append(token)

    # 5. Language words, additive rather than exclusive: "scan all python files"
    #    names a set even though no path appears in the request.
    #
    #    Requires a qualifier ("all python", "python files") rather than the bare
    #    language name. Without that, "check the env var handling" would expand to
    #    every .env file, and "review the json parser" to every .json file.
    for word, suffixes in LANGUAGE_SUFFIXES.items():
        escaped = re.escape(word)
        qualified = (
            rf"\b(?:all|every|any|each|the)\s+(?:the\s+)?{escaped}\b"
            rf"|\b{escaped}\s+(?:files?|code|sources?|scripts?|modules?)\b"
        )
        if not re.search(qualified, lowered, re.IGNORECASE):
            continue
        if tree is None:
            tree = _walk(root)
        bare_names = {s.lstrip(".") for s in suffixes}
        for path in tree:
            if path.suffix.lower() in suffixes or path.name.lower() in bare_names:
                result.add(path, f"{word} file", root)

    if not result.paths and not result.unresolved:
        result.used_default = True

    return result


def _candidate_tokens(text: str) -> list[str]:
    """Pull out the words that could name a file, dropping English filler."""
    tokens: list[str] = []

    # Quoted spans are treated as literal paths, which is the escape hatch for a
    # filename containing spaces or a word that is also a stopword.
    for quoted in re.findall(r"[\"'`]([^\"'`]+)[\"'`]", text):
        tokens.append(quoted.strip())

    stripped = re.sub(r"[\"'`][^\"'`]+[\"'`]", " ", text)
    for raw in re.split(r"[\s,;]+", stripped):
        token = raw.strip().strip(".,;:!?()")
        if not token:
            continue
        low = token.lower()
        if low in _STOPWORDS:
            continue
        if not _PATH_TOKEN.match(token):
            continue
        # Language names are handled separately, by the qualified-phrase pass.
        if not _looks_like_path(token) and low in LANGUAGE_SUFFIXES:
            continue
        tokens.append(token)

    seen: set[str] = set()
    return [t for t in tokens if not (t in seen or seen.add(t))]
