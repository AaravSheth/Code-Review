"""Engine orchestration, renderers, CLI wiring and the git-history guarantee."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from codesentry.analyzers.base import Analyzer, AnalyzerContext
from codesentry.cli import app
from codesentry.models import Category, Finding, ScanResult, Severity
from codesentry.review.engine import ScanEngine, default_analyzers
from codesentry.review.renderer import render_json, render_markdown, render_sarif
from tests.conftest import make_file

runner = CliRunner()


def finding(rule_id: str = "t.rule", severity: Severity = Severity.HIGH, **kw: object) -> Finding:
    return Finding(
        rule_id=rule_id,
        title=kw.pop("title", "Test finding"),  # type: ignore[arg-type]
        message="Something is wrong.",
        severity=severity,
        category=kw.pop("category", Category.SECURITY),  # type: ignore[arg-type]
        **kw,  # type: ignore[arg-type]
    )


class _Boom(Analyzer):
    name = "exploding-analyzer"

    def analyze(self, ctx: AnalyzerContext) -> list[Finding]:
        raise RuntimeError("boom")


class _Fine(Analyzer):
    name = "working-analyzer"

    def analyze(self, ctx: AnalyzerContext) -> list[Finding]:
        return [finding("fine.rule", file="a.py", line=1)]


class TestEngineIsolation:
    def test_one_analyzer_crashing_does_not_lose_the_others(self) -> None:
        result = ScanEngine(analyzers=[_Boom(), _Fine()]).scan([make_file("a.py", "x = 1\n")])
        assert [f.rule_id for f in result.findings] == ["fine.rule"]
        assert "exploding-analyzer" in result.analyzers_skipped
        assert result.errors

    def test_severity_floor_filters(self) -> None:
        class Mixed(Analyzer):
            name = "mixed"

            def analyze(self, ctx: AnalyzerContext) -> list[Finding]:
                return [
                    finding("a", Severity.CRITICAL, file="a.py", line=1),
                    finding("b", Severity.INFO, file="a.py", line=2),
                ]

        result = ScanEngine(analyzers=[Mixed()], min_severity=Severity.HIGH).scan([])
        assert [f.rule_id for f in result.findings] == ["a"]

    def test_duplicates_collapse(self) -> None:
        class Dupe(Analyzer):
            name = "dupe"

            def analyze(self, ctx: AnalyzerContext) -> list[Finding]:
                return [
                    finding("same", Severity.LOW, file="a.py", line=3),
                    finding("same", Severity.CRITICAL, file="a.py", line=3),
                ]

        result = ScanEngine(analyzers=[Dupe()]).scan([])
        assert len(result.findings) == 1
        assert result.findings[0].severity is Severity.CRITICAL  # keeps the worse one

    def test_findings_sorted_worst_first(self) -> None:
        class Many(Analyzer):
            name = "many"

            def analyze(self, ctx: AnalyzerContext) -> list[Finding]:
                return [
                    finding("low", Severity.LOW, file="a.py", line=1),
                    finding("crit", Severity.CRITICAL, file="a.py", line=2),
                    finding("med", Severity.MEDIUM, file="a.py", line=3),
                ]

        result = ScanEngine(analyzers=[Many()]).scan([])
        ranks = [f.severity.rank for f in result.findings]
        assert ranks == sorted(ranks, reverse=True)

    def test_llm_disabled_by_default(self) -> None:
        assert ScanEngine(analyzers=[_Fine()]).scan([]).llm_used is False


class TestScoring:
    def test_clean_repo_grades_a(self) -> None:
        assert ScanResult().grade == "A"
        assert ScanResult().risk_score == 0

    def test_one_critical_outweighs_many_nits(self) -> None:
        crit = ScanResult(findings=(finding("c", Severity.CRITICAL),))
        nits = ScanResult(findings=tuple(finding(f"l{i}", Severity.LOW) for i in range(20)))
        assert crit.risk_score > nits.risk_score

    def test_score_is_capped(self) -> None:
        result = ScanResult(findings=tuple(finding(f"c{i}", Severity.CRITICAL) for i in range(50)))
        assert result.risk_score == 100
        assert result.grade == "F"


class TestRenderers:
    @pytest.fixture
    def result(self) -> ScanResult:
        return ScanResult(
            findings=(
                finding("sec.key", Severity.CRITICAL, file="a.py", line=4, category=Category.SECRET),
                finding("style.x", Severity.LOW, file="b.py", line=9),
            )
        )

    def test_json_is_parseable(self, result: ScanResult) -> None:
        data = json.loads(render_json(result))
        assert len(data["findings"]) == 2

    def test_sarif_is_valid_shape(self, result: ScanResult) -> None:
        data = json.loads(render_sarif(result, tool_version="0.1.0"))
        assert data["version"] == "2.1.0"
        run = data["runs"][0]
        assert run["tool"]["driver"]["name"]
        assert len(run["results"]) == 2
        for entry in run["results"]:
            assert entry["locations"][0]["physicalLocation"]["artifactLocation"]["uri"]

    def test_markdown_has_no_raw_secret(self) -> None:
        result = ScanResult(
            findings=(finding("s", Severity.CRITICAL, excerpt='K = "AKIAIOSFODNN7EXAMPLE"'),)
        )
        assert "AKIAIOSFODNN7EXAMPLE" not in render_markdown(result)

    def test_markdown_reports_clean(self) -> None:
        assert "No findings" in render_markdown(ScanResult())


class TestGitHistory:
    """The project's headline claim, verified against a real repository."""

    def test_secret_removed_from_head_is_still_found(self, git_repo: Path) -> None:
        from codesentry.ingest.repo import collect_commits, collect_files, local_repository

        repo = local_repository(git_repo)
        files = collect_files(repo)
        commits = collect_commits(repo)

        # HEAD really is clean.
        config = next(f for f in files if f.path == "config.py")
        assert "AKIAIOSFODNN7EXAMPLE" not in config.content

        result = ScanEngine(
            analyzers=default_analyzers(include_static=False, include_history=True)
        ).scan(files, commits=commits, root=repo.root)

        analyzers = {f.analyzer for f in result.findings}
        assert any("history" in a for a in analyzers), (
            f"history analysers found nothing; ran={result.analyzers_run} "
            f"skipped={result.analyzers_skipped}"
        )

    def test_leaky_commit_message_is_flagged(self, git_repo: Path) -> None:
        from codesentry.analyzers.git_history import GitHistoryAnalyzer
        from codesentry.ingest.repo import collect_commits, local_repository

        repo = local_repository(git_repo)
        commits = collect_commits(repo)
        assert commits
        findings = GitHistoryAnalyzer().analyze(AnalyzerContext(commits=tuple(commits)))
        assert findings


class TestCli:
    def test_version(self) -> None:
        result = runner.invoke(app, ["--version"])
        assert result.exit_code == 0
        assert "codesentry" in result.stdout

    def test_rules_lists_every_rule(self) -> None:
        result = runner.invoke(app, ["rules"])
        assert result.exit_code == 0
        assert "inject" in result.stdout

    def test_help_lists_all_commands(self) -> None:
        result = runner.invoke(app, ["--help"])
        for command in ("scan", "serve", "mcp", "rules", "review-pr"):
            assert command in result.stdout

    def test_scan_requires_a_target(self) -> None:
        assert runner.invoke(app, ["scan"]).exit_code == 2

    def test_scan_rejects_both_targets(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["scan", str(tmp_path), "--url", "a/b"])
        assert result.exit_code == 2

    def test_scan_rejects_bad_severity(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["scan", str(tmp_path), "--min-severity", "nope"])
        assert result.exit_code == 2

    def test_clean_directory_exits_zero(self, tmp_path: Path) -> None:
        (tmp_path / "ok.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
        result = runner.invoke(app, ["scan", str(tmp_path), "--no-llm", "--no-static"])
        assert result.exit_code == 0

    def test_fail_on_gates_the_build(self, tmp_path: Path) -> None:
        (tmp_path / "bad.py").write_text(
            'AWS_KEY = "AKIAIOSFODNN7EXAMPLE"\n', encoding="utf-8"
        )
        result = runner.invoke(
            app, ["scan", str(tmp_path), "--no-llm", "--no-static", "--fail-on", "high"]
        )
        assert result.exit_code == 1

    def test_exit_code_agrees_with_reported_findings(self, tmp_path: Path) -> None:
        """The gate must fire exactly when a finding at/above the threshold exists.

        Asserted as an invariant against the tool's own JSON rather than against a
        hardcoded severity, so tuning a rule's severity cannot silently make this
        test meaningless.
        """
        (tmp_path / "bad.py").write_text('K = "AKIAIOSFODNN7EXAMPLE"\n', encoding="utf-8")
        base = ["scan", str(tmp_path), "--no-llm", "--no-static"]

        data = json.loads(runner.invoke(app, [*base, "--format", "json"]).stdout)
        ranks = {s.value: s.rank for s in Severity}
        worst = max((ranks[f["severity"]] for f in data["findings"]), default=-1)

        for threshold in Severity:
            result = runner.invoke(app, [*base, "--fail-on", threshold.value])
            expected = 1 if worst >= threshold.rank else 0
            assert result.exit_code == expected, (
                f"threshold={threshold.value} worst_rank={worst}"
            )

    def test_fail_on_does_not_gate_a_clean_repo(self, tmp_path: Path) -> None:
        (tmp_path / "ok.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
        result = runner.invoke(
            app, ["scan", str(tmp_path), "--no-llm", "--no-static", "--fail-on", "info"]
        )
        assert result.exit_code == 0

    def test_json_output_is_machine_parseable(self, tmp_path: Path) -> None:
        """stdout must stay pure JSON — no rich markup, no status spinner text."""
        (tmp_path / "bad.py").write_text('K = "AKIAIOSFODNN7EXAMPLE"\n', encoding="utf-8")
        result = runner.invoke(
            app, ["scan", str(tmp_path), "--no-llm", "--no-static", "--format", "json"]
        )
        assert result.exit_code == 0
        json.loads(result.stdout)

    def test_sarif_written_to_file(self, tmp_path: Path) -> None:
        (tmp_path / "bad.py").write_text('K = "AKIAIOSFODNN7EXAMPLE"\n', encoding="utf-8")
        out = tmp_path / "r.sarif"
        result = runner.invoke(
            app,
            ["scan", str(tmp_path), "--no-llm", "--no-static", "--format", "sarif", "--out", str(out)],
        )
        assert result.exit_code == 0
        assert json.loads(out.read_text())["version"] == "2.1.0"

    def test_unknown_format_rejected(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["scan", str(tmp_path), "--format", "yaml", "--no-llm"])
        assert result.exit_code == 2

    def test_review_pr_rejects_bad_slug(self) -> None:
        result = runner.invoke(app, ["review-pr", "not-a-slug", "1", "--no-llm"])
        assert result.exit_code == 2
