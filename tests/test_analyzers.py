"""Analyser behaviour, including the regression that had the whole CLI down."""

from __future__ import annotations

import re

import pytest

from codesentry.analyzers.base import AnalyzerContext
from codesentry.analyzers.insecure_patterns import RULES, InsecurePatternAnalyzer
from codesentry.analyzers.pii import PiiAnalyzer
from codesentry.analyzers.secrets import PROVIDER_RULES, SecretScanner
from codesentry.models import Category, ScanMode, Severity
from tests.conftest import make_file


class TestRegexIntegrity:
    """Every rule pattern must compile under Python's `re`.

    The project shipped with `\\k<quote>` in the sensitive-assignment pattern —
    valid in .NET and PCRE, invalid in Python. Because the pattern is compiled at
    import time, `import codesentry.cli` raised and *every* command was dead. A
    test that merely imported the package would have caught it, so this is that
    test, made explicit.
    """

    def test_all_pattern_rules_compile(self) -> None:
        for rule in RULES:
            assert isinstance(rule.pattern, re.Pattern), rule.rule_id

    def test_all_secret_rules_compile(self) -> None:
        for rule in PROVIDER_RULES:
            assert isinstance(rule.pattern, re.Pattern), rule.rule_id

    def test_sensitive_assignment_backreference_works(self) -> None:
        """The fixed backreference must still require matching quote characters."""
        from codesentry.analyzers.secrets import _SENSITIVE_ASSIGNMENT

        assert _SENSITIVE_ASSIGNMENT.search('api_key = "sk-live-abcdef123456"')
        # Mismatched quotes must not match, which is what the backreference buys.
        assert not _SENSITIVE_ASSIGNMENT.search("api_key = \"unterminated123456'")

    def test_rule_ids_are_unique(self) -> None:
        ids = [r.rule_id for r in RULES] + [r.rule_id for r in PROVIDER_RULES]
        assert len(ids) == len(set(ids))


class TestSecretScanner:
    def test_finds_aws_key_by_pattern(self) -> None:
        ctx = AnalyzerContext(
            files=(make_file("app.py", 'KEY = "AKIAIOSFODNN7EXAMPLE"\n'),)
        )
        findings = SecretScanner().analyze(ctx)
        assert any(f.category is Category.SECRET for f in findings)

    def test_finds_secret_in_markdown(self) -> None:
        """Docs are scanned as aggressively as code — a stated design goal."""
        ctx = AnalyzerContext(
            files=(
                make_file(
                    "docs/deploy.md",
                    "Set the key:\n\n    AKIAIOSFODNN7EXAMPLE\n",
                ),
            )
        )
        assert SecretScanner().analyze(ctx)

    def test_ignores_obvious_placeholders(self) -> None:
        ctx = AnalyzerContext(
            files=(
                make_file(
                    "settings.py",
                    'password = "changeme"\napi_key = "your-api-key-here"\n',
                ),
            )
        )
        assert SecretScanner().analyze(ctx) == []

    def test_excerpt_is_redacted(self) -> None:
        """A finding's excerpt is rendered publicly, so it must not carry the secret."""
        secret = "AKIAIOSFODNN7EXAMPLE"
        ctx = AnalyzerContext(files=(make_file("app.py", f'KEY = "{secret}"\n'),))
        for finding in SecretScanner().analyze(ctx):
            if finding.excerpt:
                assert secret not in finding.excerpt

    def test_respects_diff_scope(self) -> None:
        """In DIFF mode a hit outside the changed lines must not be reported."""
        content = 'x = 1\nKEY = "AKIAIOSFODNN7EXAMPLE"\n'
        ctx = AnalyzerContext(
            files=(make_file("app.py", content, reportable_lines=frozenset({1})),),
            mode=ScanMode.DIFF,
        )
        assert SecretScanner().analyze(ctx) == []


class TestInsecurePatterns:
    def test_flags_shell_true(self) -> None:
        ctx = AnalyzerContext(
            files=(
                make_file(
                    "run.py",
                    "import subprocess\nsubprocess.run(cmd, shell=True)\n",
                ),
            )
        )
        findings = InsecurePatternAnalyzer().analyze(ctx)
        assert any("shell" in f.rule_id for f in findings)

    def test_every_rule_has_remediation(self) -> None:
        """A finding without a fix is a complaint, not a review."""
        for rule in RULES:
            assert rule.suggestion.strip(), rule.rule_id
            assert rule.message.strip(), rule.rule_id


class TestPii:
    def test_luhn_valid_card_is_flagged(self) -> None:
        ctx = AnalyzerContext(
            files=(make_file("fixtures.py", 'card = "4111111111111111"\n'),)
        )
        findings = PiiAnalyzer().analyze(ctx)
        assert any(f.category is Category.PRIVACY for f in findings)

    def test_luhn_invalid_card_is_not_flagged(self) -> None:
        ctx = AnalyzerContext(
            files=(make_file("fixtures.py", 'card = "4111111111111112"\n'),)
        )
        assert not any(
            "card" in f.rule_id for f in PiiAnalyzer().analyze(ctx)
        )

    def test_example_domains_ignored(self) -> None:
        ctx = AnalyzerContext(
            files=(make_file("t.py", 'e = "someone@example.com"\n'),)
        )
        assert not any("email" in f.rule_id for f in PiiAnalyzer().analyze(ctx))


class TestAnalyzerIsolation:
    def test_analyzers_never_raise_on_hostile_input(self) -> None:
        """Every analyser must tolerate junk; the engine relies on it."""
        from codesentry.review.engine import default_analyzers

        nasty = AnalyzerContext(
            files=(
                make_file("weird.py", "\x00\x01\ufeff\u202e" + "A" * 5000),
                make_file("empty.py", ""),
                make_file("unicode.py", "🔥" * 1000),
                make_file("", ""),
            )
        )
        for analyzer in default_analyzers(include_static=False, include_history=False):
            analyzer.analyze(nasty)  # must not raise


@pytest.mark.parametrize(
    ("worse", "better"),
    [(Severity.CRITICAL, Severity.HIGH), (Severity.HIGH, Severity.MEDIUM), (Severity.LOW, Severity.INFO)],
)
def test_severity_ordering(worse: Severity, better: Severity) -> None:
    assert worse.rank > better.rank
