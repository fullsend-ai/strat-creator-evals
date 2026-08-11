"""Tests for strat_creator_eval CLI."""

from __future__ import annotations

import json

import pytest

from strat_creator_eval.cli import (
    _build_run_id,
    _discover_quick_cases,
    _model_short_name,
    _normalize_aipcc_env,
    main,
)

_EVAL_YAML = """\
name: strat-creator-eval
execution:
  mode: case
  steps:
    - id: refine
      skill: strategy-refine
    - id: review
      skill: strategy-review
dataset:
  path: dataset/cases
"""


def _make_workspace(tmp_path, cases=(), config="eval/eval.yaml", body=_EVAL_YAML):
    eval_yaml = tmp_path / config
    eval_yaml.parent.mkdir(parents=True, exist_ok=True)
    eval_yaml.write_text(body)
    for case in cases:
        (eval_yaml.parent / "dataset" / "cases" / case).mkdir(parents=True)
    return tmp_path


class TestDiscoverQuickCases:
    """dataset.path resolves against the CONFIG's directory, not the workdir
    (agent_eval.config.EvalConfig.resolve_path). Joining against the workdir
    finds nothing, which reads as "quick mode found no cases" and silently
    runs the full 24-case set at full cost."""

    def test_resolves_relative_to_the_config_dir(self, tmp_path):
        _make_workspace(tmp_path, cases=["RHAIRFE-1-a", "RHAIRFE-2-b", "RHAIRFE-3-c"])
        assert _discover_quick_cases(str(tmp_path), 1) == ["RHAIRFE-1-a"]

    def test_returns_them_sorted(self, tmp_path):
        _make_workspace(tmp_path, cases=["RHAIRFE-3-c", "RHAIRFE-1-a", "RHAIRFE-2-b"])
        assert _discover_quick_cases(str(tmp_path), 2) == ["RHAIRFE-1-a", "RHAIRFE-2-b"]

    def test_honours_a_non_default_dataset_path(self, tmp_path):
        body = _EVAL_YAML.replace("dataset/cases", "jira-cases")
        _make_workspace(tmp_path, body=body)
        (tmp_path / "eval" / "jira-cases" / "case-1").mkdir(parents=True)
        assert _discover_quick_cases(str(tmp_path), 1) == ["case-1"]

    def test_empty_when_dataset_not_built(self, tmp_path):
        """The dataset is git-ignored upstream, so an unbuilt tree is the
        expected failure mode, not an exceptional one."""
        _make_workspace(tmp_path)
        assert _discover_quick_cases(str(tmp_path), 1) == []

    def test_empty_when_config_missing(self, tmp_path):
        assert _discover_quick_cases(str(tmp_path), 1) == []

    def test_ignores_files_beside_the_case_dirs(self, tmp_path):
        _make_workspace(tmp_path, cases=["RHAIRFE-1-a"])
        (tmp_path / "eval" / "dataset" / "cases" / "README.md").write_text("x")
        assert _discover_quick_cases(str(tmp_path), 5) == ["RHAIRFE-1-a"]


class TestModelShortName:
    def test_strips_claude_prefix(self):
        assert _model_short_name("claude-opus-4-6") == "opus-4-6"

    def test_strips_bedrock_prefix(self):
        assert _model_short_name("anthropic.claude-opus-4-6") == "opus-4-6"

    def test_drops_vertex_suffix(self):
        assert _model_short_name("claude-opus-4-6@20260101") == "opus-4-6"

    def test_passes_through_unknown_shapes(self):
        assert _model_short_name("some-model") == "some-model"


class TestBuildRunId:
    def test_includes_the_model(self):
        assert _build_run_id("claude-opus-4-6").endswith("-opus-4-6")

    def test_starts_with_an_iso_date(self):
        run_id = _build_run_id("claude-opus-4-6")
        assert len(run_id.split("-")[0]) == 4


class TestNormalizeAipccEnv:
    def test_copies_the_service_account_key_to_adc(self, tmp_path, monkeypatch):
        key = tmp_path / "sa.json"
        key.write_text(json.dumps({"type": "service_account"}))
        monkeypatch.setenv("AIPCC_CICD_GCP_SERVICE_ACCOUNT_KEY", str(key))
        monkeypatch.setenv("HOME", str(tmp_path))
        monkeypatch.delenv("AIPCC_CICD_GCP_PROJECT_ID", raising=False)

        _normalize_aipcc_env()

        adc = tmp_path / ".config" / "gcloud" / "application_default_credentials.json"
        assert json.loads(adc.read_text())["type"] == "service_account"

    def test_sets_the_vertex_project(self, monkeypatch):
        monkeypatch.delenv("AIPCC_CICD_GCP_SERVICE_ACCOUNT_KEY", raising=False)
        monkeypatch.setenv("AIPCC_CICD_GCP_PROJECT_ID", "proj-123")
        _normalize_aipcc_env()
        import os

        assert os.environ["ANTHROPIC_VERTEX_PROJECT_ID"] == "proj-123"

    def test_tolerates_a_missing_key_file(self, monkeypatch):
        monkeypatch.setenv("AIPCC_CICD_GCP_SERVICE_ACCOUNT_KEY", "/nonexistent/sa.json")
        monkeypatch.delenv("AIPCC_CICD_GCP_PROJECT_ID", raising=False)
        _normalize_aipcc_env()


class TestMain:
    def test_errors_when_workdir_missing(self, tmp_path, capsys):
        assert main(["--workdir", str(tmp_path / "nope")]) == 1
        assert "does not exist" in capsys.readouterr().err

    def test_prints_the_config_before_failing(self, tmp_path, capsys):
        """A run that dies on a missing workspace still has to say what it was
        configured to evaluate."""
        main(["--workdir", str(tmp_path / "nope")])
        assert "=== Run Configuration ===" in capsys.readouterr().out

    @pytest.fixture
    def patched_run_eval(self, monkeypatch):
        calls = {}

        def fake_run_eval(**kwargs):
            calls.update(kwargs)
            return 0

        import strat_creator_eval.runner as runner_mod

        monkeypatch.setattr(runner_mod, "run_eval", fake_run_eval)
        return calls

    def test_passes_quick_cases_through(self, tmp_path, patched_run_eval):
        _make_workspace(tmp_path, cases=["RHAIRFE-1-a", "RHAIRFE-2-b"])
        assert main(["--workdir", str(tmp_path), "--quick"]) == 0
        assert patched_run_eval["cases"] == ["RHAIRFE-1-a"]

    def test_full_run_passes_no_case_filter(self, tmp_path, patched_run_eval):
        _make_workspace(tmp_path, cases=["RHAIRFE-1-a"])
        assert main(["--workdir", str(tmp_path)]) == 0
        assert patched_run_eval["cases"] is None

    def test_warns_when_quick_mode_finds_nothing(self, tmp_path, patched_run_eval, capsys):
        """Silence here runs the full set at full cost while the log claims
        quick mode."""
        _make_workspace(tmp_path)
        assert main(["--workdir", str(tmp_path), "--quick"]) == 0
        assert "WARNING: quick mode found no cases" in capsys.readouterr().out

    def test_defaults_the_eval_config(self, tmp_path, patched_run_eval):
        _make_workspace(tmp_path)
        main(["--workdir", str(tmp_path)])
        assert patched_run_eval["config"] == "eval/eval.yaml"

    def test_does_not_override_effort(self, tmp_path, patched_run_eval):
        """A strat case is scored on strategy quality by a held-constant judge,
        so a smoke test at reduced effort measures the wrong thing."""
        _make_workspace(tmp_path, cases=["RHAIRFE-1-a"])
        main(["--workdir", str(tmp_path), "--quick"])
        assert "effort" not in patched_run_eval
