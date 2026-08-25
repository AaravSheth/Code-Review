"""Shared fixtures.

Note the `_settings` cache reset: `get_settings()` memoises a module-level
singleton, so a test that changes the environment must clear it or it silently
reads another test's configuration.
"""

from __future__ import annotations

import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest

from codesentry.models import FileKind, SourceFile


@pytest.fixture(autouse=True)
def _reset_settings_cache() -> Iterator[None]:
    import codesentry.config as config

    config._settings = None
    yield
    config._settings = None


def make_file(path: str, content: str, **kwargs: object) -> SourceFile:
    """Build a SourceFile without touching disk."""
    return SourceFile(
        path=path,
        content=content,
        kind=kwargs.pop("kind", FileKind.SOURCE),  # type: ignore[arg-type]
        size_bytes=len(content.encode()),
        **kwargs,  # type: ignore[arg-type]
    )


@pytest.fixture
def git_repo(tmp_path: Path) -> Path:
    """A real git repository with a secret added and then removed.

    This is the scenario the project exists for: HEAD is clean, but the
    credential is still reachable in history.
    """
    root = tmp_path / "repo"
    root.mkdir()

    def git(*args: str) -> None:
        subprocess.run(
            ["git", *args],
            cwd=root,
            check=True,
            capture_output=True,
            env={
                "GIT_AUTHOR_NAME": "Test",
                "GIT_AUTHOR_EMAIL": "test@example.com",
                "GIT_COMMITTER_NAME": "Test",
                "GIT_COMMITTER_EMAIL": "test@example.com",
                "PATH": "/usr/bin:/bin:/usr/local/bin",
                "HOME": str(tmp_path),
            },
        )

    git("init", "-q", "-b", "main")
    (root / "config.py").write_text(
        'AWS_SECRET_ACCESS_KEY = "AKIAIOSFODNN7EXAMPLE"\n', encoding="utf-8"
    )
    git("add", "-A")
    git("commit", "-q", "-m", "add config")

    (root / "config.py").write_text(
        "import os\n\nAWS_SECRET_ACCESS_KEY = os.environ['AWS_SECRET_ACCESS_KEY']\n",
        encoding="utf-8",
    )
    git("add", "-A")
    git("commit", "-q", "-m", "remove the hardcoded AWS key from config.py - still needs rotating")
    return root
