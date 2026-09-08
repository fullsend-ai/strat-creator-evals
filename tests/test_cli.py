"""Tests for strat_creator_eval CLI."""

from __future__ import annotations

import json
import os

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


def _make_workspace(tmp_path, cases=(), config="eval/strat-refine.yaml", body=_EVAL_YAML):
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
        monkeypatch.setenv("GCP_SERVICE_ACCOUNT_KEY", "wrong-key")
        monkeypatch.setenv("GOOGLE_APPLICATION_CREDENTIALS", "wrong-key")
        monkeypatch.setenv("GCLOUD_CREDENTIALS", '{"type":"service_account"}')
        monkeypatch.setenv("HOME", str(tmp_path))
        monkeypatch.delenv("AIPCC_CICD_GCP_PROJECT_ID", raising=False)

        _normalize_aipcc_env()

        adc = tmp_path / ".config" / "gcloud" / "application_default_credentials.json"
        assert json.loads(adc.read_text())["type"] == "service_account"
        assert os.environ["GCP_SERVICE_ACCOUNT_KEY"] == str(key)
        assert os.environ["GOOGLE_APPLICATION_CREDENTIALS"] == str(key)
        assert "GCLOUD_CREDENTIALS" not in os.environ

    def test_sets_the_vertex_project(self, monkeypatch):
        monkeypatch.delenv("AIPCC_CICD_GCP_SERVICE_ACCOUNT_KEY", raising=False)
        monkeypatch.setenv("AIPCC_CICD_GCP_PROJECT_ID", "proj-123")
        monkeypatch.setenv("GCP_PROJECT_ID", "wrong-project")
        monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "also-wrong")
        _normalize_aipcc_env()
        import os

        assert os.environ["ANTHROPIC_VERTEX_PROJECT_ID"] == "proj-123"
        assert os.environ["GCP_PROJECT_ID"] == "proj-123"
        assert os.environ["GOOGLE_CLOUD_PROJECT"] == "proj-123"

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
        assert patched_run_eval["config"] == "eval/strat-refine.yaml"

    def test_does_not_override_effort(self, tmp_path, patched_run_eval):
        """A strat case is scored on strategy quality by a held-constant judge,
        so a smoke test at reduced effort measures the wrong thing."""
        _make_workspace(tmp_path, cases=["RHAIRFE-1-a"])
        main(["--workdir", str(tmp_path), "--quick"])
        assert "effort" not in patched_run_eval


class TestShardResolution:
    """--shards has to resolve the case list here, because the split happens
    host-side and each sandbox is told its subset via workspace.py --cases."""

    @staticmethod
    def _dataset(tmp_path, count):
        (tmp_path / "eval").mkdir(parents=True, exist_ok=True)
        (tmp_path / "eval" / "strat-refine.yaml").write_text(
            "name: strat-creator-eval\ndataset:\n  path: dataset/cases\n"
        )
        cases = tmp_path / "eval" / "dataset" / "cases"
        cases.mkdir(parents=True)
        for i in range(count):
            (cases / f"RHAISTRAT-{i:03d}").mkdir()
        return tmp_path

    def _run(self, monkeypatch, workdir, argv):
        seen: dict = {}

        def fake_run_eval(**kwargs):
            seen.update(kwargs)
            return 0

        monkeypatch.setattr("strat_creator_eval.runner.run_eval", fake_run_eval)
        rc = main(["--workdir", str(workdir), *argv])
        return rc, seen

    def test_shards_resolves_the_full_case_list(self, tmp_path, monkeypatch):
        self._dataset(tmp_path, 24)

        rc, seen = self._run(monkeypatch, tmp_path, ["--shards", "12"])

        assert rc == 0
        assert len(seen["cases"]) == 24
        assert seen["shards"] == 12

    def test_unsharded_leaves_cases_none(self, tmp_path, monkeypatch):
        """None is the harness's "every case" default; enumerating would be a
        behaviour change for the path that already works."""
        self._dataset(tmp_path, 24)

        _, seen = self._run(monkeypatch, tmp_path, [])

        assert seen["cases"] is None
        assert seen["shards"] == 1

    def test_quick_mode_with_shards_still_passes_one_case(self, tmp_path, monkeypatch):
        """--quick --shards 12 must not enumerate the full set behind the
        user's back; plan_shards then caps the width at one sandbox."""
        self._dataset(tmp_path, 24)

        _, seen = self._run(monkeypatch, tmp_path, ["--quick", "--shards", "12"])

        assert len(seen["cases"]) == 1

    def test_shards_below_one_is_rejected(self, tmp_path, monkeypatch):
        self._dataset(tmp_path, 4)

        rc, seen = self._run(monkeypatch, tmp_path, ["--shards", "0"])

        assert rc == 1
        assert seen == {}

    def test_shards_without_a_dataset_is_rejected(self, tmp_path, monkeypatch):
        """Sharding with nothing to split reaches workspace.py as no --cases at
        all, i.e. every case on one sandbox — a full run from a command that
        asked for twelve."""
        (tmp_path / "eval").mkdir()
        (tmp_path / "eval" / "strat-refine.yaml").write_text("name: strat-creator-eval\n")

        rc, seen = self._run(monkeypatch, tmp_path, ["--shards", "12"])

        assert rc == 1
        assert seen == {}

    def test_quick_mode_without_a_dataset_is_rejected_too(self, tmp_path, monkeypatch):
        """The same hole reached through quick mode: discovery returns [], not
        None, so a check on `is None` alone would let it through."""
        (tmp_path / "eval").mkdir()
        (tmp_path / "eval" / "strat-refine.yaml").write_text("name: strat-creator-eval\n")

        rc, seen = self._run(monkeypatch, tmp_path, ["--quick", "--shards", "12"])

        assert rc == 1
        assert seen == {}
