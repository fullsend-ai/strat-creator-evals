"""Tests for strat_creator_eval runner."""

from __future__ import annotations

import subprocess

import pytest

from strat_creator_eval import runner
from strat_creator_eval.runner import (
    _build_summary_prompt,
    _collect_extra_env,
    _format_thresholds,
    _read_eval_name,
    _read_thresholds,
    _threshold_verdict,
)

_STEPS_YAML = """\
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


def _write(tmp_path, body, config="eval/eval.yaml"):
    path = tmp_path / config
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body)
    return path


class TestReadEvalName:
    """The output directory is computed here and recomputed by score.py and
    report.py from --run-id, so this has to agree with the harness's own
    EvalConfig.eval_name() or scoring reads an empty directory."""

    def test_uses_the_name_field_for_a_multi_step_eval(self, tmp_path):
        _write(tmp_path, _STEPS_YAML)
        assert _read_eval_name(str(tmp_path)) == "strat-creator-eval"

    def test_prefers_a_skill_when_one_exists(self, tmp_path):
        _write(tmp_path, "name: strat-creator-eval\nskill: strategy-refine\n")
        assert _read_eval_name(str(tmp_path)) == "strategy-refine"

    def test_prefers_an_execution_skill(self, tmp_path):
        _write(tmp_path, "name: whatever\nexecution:\n  skill: strategy-review\n")
        assert _read_eval_name(str(tmp_path)) == "strategy-review"

    def test_ignores_a_name_defaulted_from_the_filename(self, tmp_path):
        """The harness treats name == stem as auto-defaulted and falls through
        to the path, so eval/eval.yaml with name: eval must become "eval"."""
        _write(tmp_path, "name: eval\nexecution:\n  mode: case\n")
        assert _read_eval_name(str(tmp_path)) == "eval"

    def test_falls_back_to_the_path_when_unnamed(self, tmp_path):
        _write(tmp_path, "execution:\n  mode: case\n")
        assert _read_eval_name(str(tmp_path)) == "eval"

    def test_nested_config_dir_names_the_run(self, tmp_path):
        _write(tmp_path, "execution:\n  mode: case\n", config="eval/robustness/eval.yaml")
        assert _read_eval_name(str(tmp_path), "eval/robustness/eval.yaml") == "robustness"

    def test_sanitizes_a_spaced_name(self, tmp_path):
        _write(tmp_path, "name: Strat Creator Eval\n")
        assert _read_eval_name(str(tmp_path)) == "strat-creator-eval"

    def test_falls_back_to_the_stem_for_a_sibling_config(self, tmp_path):
        _write(tmp_path, "execution:\n  mode: case\n", config="eval/quick.yaml")
        assert _read_eval_name(str(tmp_path), "eval/quick.yaml") == "quick"

    def test_missing_config_still_resolves(self, tmp_path):
        assert _read_eval_name(str(tmp_path)) == "eval"


_THRESHOLD_YAML = """\
name: strat-creator-eval
thresholds:
  files_exist:
    min_pass_rate: 1.0
  architecture_context_used:
    min_pass_rate: 0.85
  feasibility_score:
    min_mean: 1.0
"""


class TestReadThresholds:
    def test_reads_thresholds_from_config(self, tmp_path):
        _write(tmp_path, _THRESHOLD_YAML)
        thresholds = _read_thresholds(str(tmp_path))
        assert thresholds["architecture_context_used"] == {"min_pass_rate": 0.85}
        assert thresholds["feasibility_score"] == {"min_mean": 1.0}

    def test_empty_when_config_missing(self, tmp_path):
        assert _read_thresholds(str(tmp_path)) == {}

    def test_empty_when_no_thresholds_key(self, tmp_path):
        _write(tmp_path, _STEPS_YAML)
        assert _read_thresholds(str(tmp_path)) == {}


class TestFormatThresholds:
    def test_renders_on_one_line(self):
        """The prompt is newline-collapsed before it is passed to the sandbox."""
        rendered = _format_thresholds(
            {"files_exist": {"min_pass_rate": 1.0}, "feasibility_score": {"min_mean": 1.0}}
        )
        assert "\n" not in rendered
        assert "files_exist min_pass_rate>=1.0" in rendered
        assert "feasibility_score min_mean>=1.0" in rendered

    def test_handles_multiple_metrics_per_judge(self):
        rendered = _format_thresholds({"pairwise": {"min_win_rate": 0.5, "min_mean": 3.0}})
        assert "pairwise min_mean>=3.0" in rendered
        assert "pairwise min_win_rate>=0.5" in rendered

    def test_empty_for_no_thresholds(self):
        assert _format_thresholds({}) == ""


class TestThresholdVerdict:
    def test_pass_on_zero_regressions(self):
        assert _threshold_verdict("REGRESSIONS: 0\n") == ("PASS", [])

    def test_fail_with_details(self):
        out = "REGRESSIONS: 1 detected\n  [feasibility_score] mean: >= 1.0 -> 0.83\n"
        verdict, details = _threshold_verdict(out)
        assert verdict == "FAIL"
        assert details == ["[feasibility_score] mean: >= 1.0 -> 0.83"]

    def test_none_when_no_report(self):
        """A crashed or threshold-less run must not be asserted as passing."""
        assert _threshold_verdict("No summary found. Run judges first.\n") == (None, [])

    def test_none_on_empty_output(self):
        assert _threshold_verdict("") == (None, [])


class TestBuildSummaryPrompt:
    def test_includes_artifact_paths(self):
        prompt = _build_summary_prompt("strat-creator-eval", "test-run")
        assert "eval/runs/strat-creator-eval/test-run/summary.yaml" in prompt
        assert "eval/runs/strat-creator-eval/test-run/run_result.json" in prompt
        assert "eval-results/summary.md" in prompt

    def test_forbids_reproducing_case_content(self):
        """opendatahub-io/strat-creator is public and every case is a real
        internal RFE with a real strategy written against it."""
        prompt = _build_summary_prompt("strat-creator-eval", "test-run")
        assert "public GitHub repository" in prompt
        assert "Report ONLY numeric scores" in prompt
        assert "Do NOT quote or paraphrase" in prompt

    def test_asks_for_the_bare_key_without_the_title_slug(self):
        """A case identifier is rfe_key + a slug of the RFE title, so the
        identifier itself is confidential. anonymize.py enforces this; the
        prompt keeps the slug from reaching the host in the first place."""
        prompt = _build_summary_prompt("strat-creator-eval", "test-run")
        assert "bare ticket key" in prompt
        assert "REMOVED" in prompt
        assert "Never write a case's title" in prompt

    def test_tells_the_model_not_to_invent_labels(self):
        """A later step maps keys to pseudonyms; a made-up label would not map
        and would be redacted instead."""
        prompt = _build_summary_prompt("strat-creator-eval", "test-run")
        assert "do not invent your" in prompt

    def test_asks_for_the_four_rubric_dimensions(self):
        prompt = _build_summary_prompt("strat-creator-eval", "test-run")
        for dimension in ("feasibility", "testability", "scope", "architecture"):
            assert dimension in prompt
        assert "pipeline_total" in prompt

    def test_includes_pr_context(self, monkeypatch):
        monkeypatch.setenv("GITHUB_PR_NUMBER", "42")
        monkeypatch.setenv("GITHUB_HEAD_REF", "feature/my-strategy")
        prompt = _build_summary_prompt("strat-creator-eval", "test-run")
        assert "PR: #42" in prompt
        assert "feature/my-strategy" in prompt

    def test_omits_pr_context_when_absent(self, monkeypatch):
        monkeypatch.delenv("GITHUB_PR_NUMBER", raising=False)
        monkeypatch.delenv("GITHUB_HEAD_REF", raising=False)
        prompt = _build_summary_prompt("strat-creator-eval", "test-run")
        assert "PR:" not in prompt

    def test_points_metrics_at_run_metrics(self):
        """Left to itself the model divides cache_read by (cache_read + input)
        and drops the cache-creation tokens."""
        prompt = _build_summary_prompt("strat-creator-eval", "test-run")
        assert "run_metrics" in prompt
        assert "Do NOT recompute" in prompt
        assert "cache_read / (input + cache_read + cache_create)" in prompt

    def test_supplies_the_configured_thresholds(self):
        """Without these the model invents a Threshold column out of nothing."""
        prompt = _build_summary_prompt(
            "strat-creator-eval",
            "test-run",
            {"architecture_context_used": {"min_pass_rate": 0.85}},
        )
        assert "architecture_context_used min_pass_rate>=0.85" in prompt
        assert "COMPLETE list" in prompt
        assert "Never infer" in prompt

    def test_states_a_fail_verdict_as_given(self):
        prompt = _build_summary_prompt(
            "strat-creator-eval",
            "test-run",
            {"files_exist": {"min_pass_rate": 1.0}},
            "FAIL",
            ["[files_exist] pass_rate: >= 1.0 -> 0.9375"],
        )
        assert "The overall result is FAIL" in prompt
        assert "do NOT recompute or override it" in prompt
        assert "[files_exist] pass_rate: >= 1.0 -> 0.9375" in prompt

    def test_falls_back_when_no_verdict_was_computed(self):
        prompt = _build_summary_prompt(
            "strat-creator-eval", "test-run", {"files_exist": {"min_pass_rate": 1.0}}
        )
        assert "harness reported no verdict" in prompt
        assert "The overall result is" not in prompt

    def test_forbids_inventing_thresholds_when_none_configured(self):
        prompt = _build_summary_prompt("strat-creator-eval", "test-run", {})
        assert "No thresholds were supplied" in prompt
        assert "do not invent values" in prompt

    def test_survives_the_newline_collapse(self):
        """runner collapses the prompt to one line before passing it to gRPC."""
        prompt = _build_summary_prompt(
            "strat-creator-eval",
            "test-run",
            {"files_exist": {"min_pass_rate": 1.0}, "feasibility_score": {"min_mean": 1.0}},
            "FAIL",
        )
        collapsed = " ".join(prompt.split())
        assert "feasibility_score min_mean>=1.0; files_exist min_pass_rate>=1.0" in collapsed
        assert "The overall result is FAIL" in collapsed


class TestCollectExtraEnv:
    def test_includes_ci_vars(self, monkeypatch):
        monkeypatch.setenv("CI_JOB_NAME", "strat-creator-eval")
        monkeypatch.setenv("CI_JOB_URL", "https://gitlab.com/job/123")
        monkeypatch.setenv("GITHUB_PR_NUMBER", "42")
        monkeypatch.setenv("GITHUB_REPO", "opendatahub-io/strat-creator")
        env = _collect_extra_env(verbose=False)
        assert env["CI_JOB_NAME"] == "strat-creator-eval"
        assert env["GITHUB_REPO"] == "opendatahub-io/strat-creator"
        assert env["VERBOSE"] == "false"

    def test_withholds_the_data_repo_credential(self, monkeypatch):
        """STRAT_DATA_TOKEN is host-side only: the dataset is built in
        before_script and only its output is mounted into the sandbox."""
        monkeypatch.setenv("STRAT_DATA_TOKEN", "glpat-secret")
        monkeypatch.setenv("STRAT_DATA_REPO", "https://gitlab.com/x/strat-pipeline-data.git")
        env = _collect_extra_env(verbose=False)
        assert "STRAT_DATA_TOKEN" not in env
        assert "STRAT_DATA_REPO" not in env

    def test_withholds_github_app_credentials(self, monkeypatch):
        monkeypatch.setenv("GITHUB_APP_ID", "12345")
        assert "GITHUB_APP_ID" not in _collect_extra_env(verbose=False)

    def test_verbose_flag(self, monkeypatch):
        for var in runner._CI_ENV_VARS + ["CI"]:
            monkeypatch.delenv(var, raising=False)
        assert _collect_extra_env(verbose=True)["VERBOSE"] == "true"

    def test_ci_flag(self, monkeypatch):
        monkeypatch.setenv("CI", "true")
        for var in runner._CI_ENV_VARS:
            monkeypatch.delenv(var, raising=False)
        assert _collect_extra_env(verbose=False)["CI"] == "true"


class TestAllowPythonNetwork:
    """The supervisor matches /proc/<pid>/exe, not the symlink, so allowlisting
    /usr/bin/python3 alone denies every LLM judge call."""

    def _patch(self, monkeypatch, stdout="/usr/bin/python3.12\n", returncode=0, stderr=""):
        calls = []

        def fake_run(cmd, **kwargs):
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, returncode, stdout=stdout, stderr=stderr)

        monkeypatch.setattr(runner.subprocess, "run", fake_run)
        return calls

    def _binaries(self, policy_cmd):
        return [policy_cmd[i + 1] for i, a in enumerate(policy_cmd) if a == "--binary"]

    def test_allowlists_the_resolved_target(self, monkeypatch):
        calls = self._patch(monkeypatch)
        runner._allow_python_network()
        assert "/usr/bin/python3.12" in self._binaries(calls[-1])

    def test_keeps_the_symlink_too(self, monkeypatch):
        calls = self._patch(monkeypatch)
        runner._allow_python_network()
        assert "/usr/bin/python3" in self._binaries(calls[-1])

    def test_does_not_duplicate_when_not_a_symlink(self, monkeypatch):
        calls = self._patch(monkeypatch, stdout="/usr/bin/python3\n")
        runner._allow_python_network()
        assert self._binaries(calls[-1]) == ["/usr/bin/python3"]

    def test_allowlists_every_versioned_interpreter(self, monkeypatch):
        calls = self._patch(monkeypatch, stdout="/usr/bin/python3.12\n/usr/bin/python3.13\n")
        runner._allow_python_network()
        assert self._binaries(calls[-1]) == [
            "/usr/bin/python3",
            "/usr/bin/python3.12",
            "/usr/bin/python3.13",
        ]

    def test_ignores_neighbours_the_glob_sweeps_up(self, monkeypatch):
        """ls /usr/bin/python3.[0-9]* also matches python3.12-config."""
        calls = self._patch(monkeypatch, stdout="/usr/bin/python3.12\n/usr/bin/python3.12-config\n")
        runner._allow_python_network()
        assert self._binaries(calls[-1]) == ["/usr/bin/python3", "/usr/bin/python3.12"]

    def test_still_updates_when_resolution_fails(self, monkeypatch):
        calls = self._patch(monkeypatch, stdout="", returncode=1)
        runner._allow_python_network()
        assert self._binaries(calls[-1]) == ["/usr/bin/python3"]

    def test_warns_when_nothing_resolves(self, monkeypatch, capsys):
        self._patch(monkeypatch, stdout="", stderr="no such thing")
        runner._allow_python_network()
        out = capsys.readouterr().out
        assert "could not resolve" in out
        assert "no such thing" in out

    def test_endpoints_scope_the_binary_grant(self, monkeypatch):
        calls = self._patch(monkeypatch)
        runner._allow_python_network()
        assert "aiplatform.googleapis.com:443:read-write" in calls[-1]

    def test_resolves_through_bash(self, monkeypatch):
        calls = self._patch(monkeypatch)
        runner._allow_python_network()
        assert calls[0][:2] == ["openshell", "sandbox"]
        assert calls[0][-3:-1] == ["bash", "-c"]
        assert "readlink -f /usr/bin/python3" in calls[0][-1]


class TestReportPolicyDenials:
    """A denied CONNECT reaches the client as a bare "Connection error." — the
    supervisor log is the only record of the destination and matched binary."""

    DENIAL = (
        "CONNECT denied aiplatform.googleapis.com:443 "
        "binary=/usr/bin/python3 pid=812 ancestors=- reason=no matching policy"
    )

    OCSF_DENIAL = (
        "[1785875130.106] [sandbox] [OCSF ] [ocsf] NET:OPEN [MED] DENIED "
        "/usr/bin/python3.12(2509) -> aiplatform.googleapis.com:443 "
        "[policy:- engine:opa] [reason:binary '/usr/bin/python3.12' not allowed]"
    )

    SUMMARY = (
        "[1785875873.717] [sandbox] [INFO ] [openshell_sandbox] Flushed activity "
        "summary to gateway denied_action_count=0 network_activity_count=3 sandbox_name=ci"
    )

    def _patch(self, monkeypatch, stdout, returncode=0):
        calls = []

        def fake_run(cmd, **kwargs):
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, returncode, stdout=stdout, stderr="")

        monkeypatch.setattr(runner.subprocess, "run", fake_run)
        return calls

    def test_does_not_stream(self, monkeypatch):
        """--tail streams live logs and would hang the job forever."""
        calls = self._patch(monkeypatch, "")
        runner._report_policy_denials()
        assert "--tail" not in calls[0]

    def test_bounds_the_window(self, monkeypatch):
        calls = self._patch(monkeypatch, "")
        runner._report_policy_denials()
        assert calls[0][:2] == ["openshell", "logs"]
        assert "-n" in calls[0]

    def test_prints_denials(self, monkeypatch, capsys):
        self._patch(monkeypatch, f"CONNECT github.com:443 allowed\n{self.DENIAL}\n")
        runner._report_policy_denials()
        out = capsys.readouterr().out
        assert "/usr/bin/python3" in out
        assert "aiplatform.googleapis.com:443" in out

    def test_omits_allowed_traffic(self, monkeypatch, capsys):
        self._patch(monkeypatch, f"CONNECT github.com:443 allowed\n{self.DENIAL}\n")
        runner._report_policy_denials()
        assert "github.com:443 allowed" not in capsys.readouterr().out

    def test_reports_none_on_a_clean_run(self, monkeypatch, capsys):
        self._patch(monkeypatch, "CONNECT github.com:443 allowed\n")
        runner._report_policy_denials()
        assert "policy denials: none" in capsys.readouterr().out

    def test_truncates_repeated_denials(self, monkeypatch, capsys):
        self._patch(monkeypatch, (self.DENIAL + "\n") * 40)
        runner._report_policy_denials()
        out = capsys.readouterr().out
        assert "policy denials: 40" in out
        assert f"... {40 - runner._MAX_DENIALS_SHOWN} more" in out

    def test_survives_an_unavailable_log(self, monkeypatch, capsys):
        """Non-fatal: a missing log must not fail an eval whose judges passed."""
        self._patch(monkeypatch, "", returncode=1)
        runner._report_policy_denials()
        assert "log unavailable" in capsys.readouterr().out

    def test_ignores_activity_summaries(self, monkeypatch, capsys):
        """ "denied" also appears inside denied_action_count, once every few
        seconds, all run long."""
        self._patch(monkeypatch, (self.SUMMARY + "\n") * 8)
        runner._report_policy_denials()
        assert "policy denials: none" in capsys.readouterr().out

    def test_counts_the_real_ocsf_record(self, monkeypatch, capsys):
        self._patch(monkeypatch, f"{self.SUMMARY}\n{self.OCSF_DENIAL}\n")
        runner._report_policy_denials()
        out = capsys.readouterr().out
        assert "policy denials: 1 " in out
        assert "/usr/bin/python3.12" in out


class TestInstallHarness:
    """The openshell image ships uv and has no pip on PATH."""

    def _run(self, tmp_path, monkeypatch, returncode=0):
        (tmp_path / ".eval-harness").mkdir()
        calls = []

        def fake_run(cmd, **kwargs):
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, returncode, stdout="", stderr="boom")

        monkeypatch.setattr(runner.subprocess, "run", fake_run)
        return calls

    def test_installs_with_uv_not_pip(self, tmp_path, monkeypatch):
        calls = self._run(tmp_path, monkeypatch)
        runner._install_harness(str(tmp_path))
        assert len(calls) == 1
        assert calls[0][:4] == ["uv", "pip", "install", "--target"]

    def test_creates_target_dir(self, tmp_path, monkeypatch):
        self._run(tmp_path, monkeypatch)
        runner._install_harness(str(tmp_path))
        assert (tmp_path / ".python-packages").is_dir()

    def test_skips_when_harness_missing(self, tmp_path, monkeypatch):
        calls = []
        monkeypatch.setattr(runner.subprocess, "run", lambda cmd, **kw: calls.append(cmd))
        runner._install_harness(str(tmp_path))
        assert calls == []

    def test_raises_on_failure(self, tmp_path, monkeypatch, capsys):
        self._run(tmp_path, monkeypatch, returncode=1)
        with pytest.raises(subprocess.CalledProcessError):
            runner._install_harness(str(tmp_path))
        # The reason must reach the log — capture_output otherwise hides it.
        assert "boom" in capsys.readouterr().err


class TestRunEvalGuards:
    def test_errors_when_the_config_is_missing(self, tmp_path, capsys):
        """Nothing downstream can work without it, and the sandbox is expensive
        to start just to fail inside it."""
        assert runner.run_eval(workdir=str(tmp_path), run_id="r1") == 1
        assert "not found" in capsys.readouterr().out
