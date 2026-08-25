"""Regression tests for four bugs that silently disabled the headline feature.

All four were silent: no crash, no error, just zero findings. A scanner whose
main selling point returns "clean" on a repository with a live credential in
history is worse than no scanner, so each bug gets a test that fails loudly if
it comes back.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from codesentry.analyzers.base import AnalyzerContext
from codesentry.analyzers.git_blobs import GitHistoryBlobScanner
from codesentry.analyzers.git_history import (
    _SENSITIVE_NOUNS,
    _STILL_EXPLOITABLE,
    GitHistoryAnalyzer,
)
from codesentry.ingest.repo import collect_commits, collect_files, local_repository
from codesentry.models import CommitInfo


class TestBlobScannerFindsSecretsRemovedFromHead:
    """Bug 1: `git rev-list --objects --all --no-object-names`.

    `--objects` appends the path after each blob sha; `--no-object-names`
    suppresses exactly those paths. The flag succeeds on git >= 2.24, so the
    fallback to the classic form never ran, every candidate had an empty path, and
    the analyser returned zero findings on every modern git installation.

    Bug 2: `if path in current_paths: continue`.

    That skipped any file still present at HEAD — which is the documented, and by
    far the most common, scenario: the file still exists, the credential was
    edited out of it. Deduplication has to key on the secret VALUE, not the path.
    """

    def test_secret_edited_out_of_a_surviving_file_is_found(self, git_repo: Path) -> None:
        repo = local_repository(git_repo)
        files = collect_files(repo)
        ctx = AnalyzerContext(files=tuple(files), root=git_repo)

        # Precondition: config.py still exists at HEAD and is clean.
        config = next(f for f in files if f.path == "config.py")
        assert "AKIAIOSFODNN7EXAMPLE" not in config.content

        findings = GitHistoryBlobScanner().analyze(ctx)
        assert findings, "the credential in the historical blob was not found"
        assert any("aws" in f.rule_id.lower() for f in findings)

    def test_finding_reports_the_blob_and_path(self, git_repo: Path) -> None:
        repo = local_repository(git_repo)
        ctx = AnalyzerContext(files=tuple(collect_files(repo)), root=git_repo)
        [finding, *_] = GitHistoryBlobScanner().analyze(ctx)
        assert finding.file and "config.py" in finding.file
        assert " @ " in finding.file, "location must name the blob it came from"

    def test_secret_is_redacted_in_output(self, git_repo: Path) -> None:
        repo = local_repository(git_repo)
        ctx = AnalyzerContext(files=tuple(collect_files(repo)), root=git_repo)
        for finding in GitHistoryBlobScanner().analyze(ctx):
            assert "AKIAIOSFODNN7EXAMPLE" not in (finding.excerpt or "")
            assert "AKIAIOSFODNN7EXAMPLE" not in finding.message

    def test_secret_still_at_head_is_not_double_reported(self, tmp_path: Path) -> None:
        """A secret present at HEAD belongs to the working-tree scan, not here."""
        root = tmp_path / "r"
        root.mkdir()
        env = {
            "GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@t.test",
            "GIT_COMMITTER_NAME": "T", "GIT_COMMITTER_EMAIL": "t@t.test",
            "PATH": "/usr/bin:/bin:/usr/local/bin", "HOME": str(tmp_path),
        }
        (root / "cfg.py").write_text('K = "AKIAIOSFODNN7EXAMPLE"\n', encoding="utf-8")
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=root, check=True,
                       capture_output=True, env=env)
        subprocess.run(["git", "add", "-A"], cwd=root, check=True, capture_output=True, env=env)
        subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=root, check=True,
                       capture_output=True, env=env)

        repo = local_repository(root)
        ctx = AnalyzerContext(files=tuple(collect_files(repo)), root=root)
        assert GitHistoryBlobScanner().analyze(ctx) == []

    def test_rev_list_argv_requests_object_names(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Pin the fix at the call site: capture the real argv passed to git.

        Asserted on the argv rather than by grepping the source, so the docstring
        that explains the bug does not itself trip the test.
        """
        seen: list[list[str]] = []
        real = GitHistoryBlobScanner._read_blob

        import codesentry.analyzers.git_blobs as module

        original_run = module.run_tool

        def spy(argv, **kwargs):  # type: ignore[no-untyped-def]
            seen.append(list(argv))
            return original_run(argv, **kwargs)

        monkeypatch.setattr(module, "run_tool", spy)
        GitHistoryBlobScanner()._read_blob = real  # type: ignore[method-assign]

        list(GitHistoryBlobScanner()._candidate_blobs(Path(".")))

        rev_list = [argv for argv in seen if "rev-list" in argv]
        assert rev_list, "rev-list was never invoked"
        for argv in rev_list:
            assert "--objects" in argv, "paths come from --objects"
            assert "--no-object-names" not in argv, (
                "--no-object-names suppresses the paths this analyser needs"
            )


class TestCommitMessageRegexes:
    """Bug 3: a trailing `\\b` after a stem alternative.

    `_STILL_EXPLOITABLE` ended with `...|todo|fixme)\\b`, and one alternative was
    the deliberate stem `needs? rotat`. A word boundary can never hold between
    "rotat" and "ing", so "still needs rotating" — the exact phrasing in the
    project's own README example — never matched.

    Bug 4: `_SENSITIVE_NOUNS` only matched `api key` / `private key`, so the very
    common "AWS key", "access key" and "secret key" phrasings were missed. Since a
    disclosure finding requires a verb AND a noun, missing the noun suppressed the
    whole finding.
    """

    @pytest.mark.parametrize(
        "phrase",
        [
            "still needs rotating",
            "needs rotation",
            "need to rotate",
            "not yet rotated",
            "must be rotated",
            "should be rotated",
            "the key is still live",
            "remains in git history",
            "still in the git history",
            "has not been revoked",
            "rotate the token",
            "TODO",
            "FIXME",
        ],
    )
    def test_still_exploitable_phrasings_match(self, phrase: str) -> None:
        assert _STILL_EXPLOITABLE.search(phrase), f"missed: {phrase!r}"

    @pytest.mark.parametrize(
        "phrase",
        ["AWS key", "access key", "secret key", "signing key", "ssh key",
         "api key", "api-key", "private key", "stripe key", "deploy keys",
         "password", "token", "credential", "service role", "anon key"],
    )
    def test_sensitive_nouns_match(self, phrase: str) -> None:
        assert _SENSITIVE_NOUNS.search(phrase), f"missed: {phrase!r}"

    @pytest.mark.parametrize(
        "phrase",
        ["primary key", "foreign key", "dictionary key", "sort key", "the keyboard"],
    )
    def test_unqualified_key_words_do_not_match(self, phrase: str) -> None:
        """An unqualified "key" is too common in normal prose to be a signal."""
        assert not _SENSITIVE_NOUNS.search(phrase), f"false positive: {phrase!r}"

    def test_readme_example_message_is_flagged(self) -> None:
        """The exact example the README promises to catch."""
        commit = CommitInfo(
            sha="a" * 40,
            subject="fix: remove the API key that was hardcoded in config.py",
            body="still in history, needs rotating",
        )
        findings = GitHistoryAnalyzer().analyze(AnalyzerContext(commits=(commit,)))
        rule_ids = {f.rule_id for f in findings}
        assert "history.message-discloses-weakness" in rule_ids
        assert "history.message-describes-live-weakness" in rule_ids

    @pytest.mark.parametrize(
        "subject",
        [
            "remove the hardcoded AWS key from config.py - still needs rotating",
            "fix: secret was committed in plaintext, needs rotation",
            "chore: rotate leaked access key",
        ],
    )
    def test_leaky_messages_are_flagged(self, subject: str) -> None:
        commit = CommitInfo(sha="b" * 40, subject=subject)
        assert GitHistoryAnalyzer().analyze(AnalyzerContext(commits=(commit,)))

    @pytest.mark.parametrize(
        "subject",
        [
            "feat: add pagination to the users endpoint",
            "refactor: extract the parser into its own module",
            "docs: describe the primary key layout",
            "chore: bump dependencies",
        ],
    )
    def test_ordinary_messages_are_not_flagged(self, subject: str) -> None:
        commit = CommitInfo(sha="c" * 40, subject=subject)
        findings = GitHistoryAnalyzer().analyze(AnalyzerContext(commits=(commit,)))
        assert not [f for f in findings if "message" in f.rule_id], subject


class TestCommitMessageSecrets:
    def test_credential_pasted_into_a_message_is_critical(self) -> None:
        from codesentry.models import Severity

        commit = CommitInfo(
            sha="d" * 40,
            subject="wip",
            body="used AKIAIOSFODNN7EXAMPLE to test the upload",
        )
        findings = GitHistoryAnalyzer().analyze(AnalyzerContext(commits=(commit,)))
        secret = [f for f in findings if f.rule_id == "history.secret-in-commit-message"]
        assert secret
        assert secret[0].severity is Severity.CRITICAL
        assert "AKIAIOSFODNN7EXAMPLE" not in secret[0].message

    def test_end_to_end_scan_surfaces_history_findings(self, git_repo: Path) -> None:
        """The full engine path, as the CLI runs it."""
        from codesentry.review.engine import ScanEngine, default_analyzers

        repo = local_repository(git_repo)
        result = ScanEngine(
            analyzers=default_analyzers(include_static=False, include_history=True)
        ).scan(collect_files(repo), commits=collect_commits(repo), root=git_repo)

        analyzers = {f.analyzer for f in result.findings}
        assert "git-history-secrets" in analyzers, f"ran={result.analyzers_run}"
        assert "git-history" in analyzers
        assert result.grade in {"D", "F"}, "a live credential in history must grade badly"
