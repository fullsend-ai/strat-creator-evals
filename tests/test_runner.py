"""Tests for strat_creator_eval runner."""

from __future__ import annotations

import inspect
import json
import subprocess
from unittest import mock

import pytest

from strat_creator_eval import runner
from strat_creator_eval.runner import (
    _build_summary_prompt,
    _collect_extra_env,
    _format_thresholds,
    _persist_verdict,
    _read_eval_name,
    _read_thresholds,
    _teardown,
    _threshold_verdict,
    _warn_if_no_summary,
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


def _write(tmp_path, body, config="eval/strat-refine.yaml"):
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
        _write(tmp_path, "name: eval\nexecution:\n  mode: case\n", config="eval/eval.yaml")
        assert _read_eval_name(str(tmp_path), "eval/eval.yaml") == "eval"

    def test_falls_back_to_the_path_when_unnamed(self, tmp_path):
        _write(tmp_path, "execution:\n  mode: case\n")
        assert _read_eval_name(str(tmp_path)) == "strat-refine"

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
        assert _read_eval_name(str(tmp_path)) == "strat-refine"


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


class _RecordingSandbox(runner.Sandbox):
    """A real Sandbox whose subprocess layer is swapped for a recorder.

    Subclassing rather than mocking keeps the argv construction under test —
    the point of these tests is that the sandbox *name* reaches every command,
    and a stub that never builds the argv could not show that.
    """

    def __init__(self, name="ci", stdout="", returncode=0, stderr=""):
        super().__init__(name)
        self.calls: list[list[str]] = []
        self._stdout = stdout
        self._returncode = returncode
        self._stderr = stderr

    def _record(self, args):
        self.calls.append(args)
        return subprocess.CompletedProcess(args, self._returncode, self._stdout, self._stderr)

    def exec_raw(self, cmd, *, capture=False, check=True):
        return self._record(
            ["openshell", "sandbox", "exec", "--name", self.name, "--no-tty", "--", *cmd]
        )

    def exec_in_workdir(self, workdir, cmd, *, capture=False, check=True):
        self.last_kwargs = {"capture": capture, "check": check}
        return self._record(["openshell", "sandbox", "exec", "--name", self.name, cmd])


class TestAllowPythonNetwork:
    """The supervisor matches /proc/<pid>/exe, not the symlink, so allowlisting
    /usr/bin/python3 alone denies every LLM judge call."""

    def _patch(self, monkeypatch, stdout="/usr/bin/python3.12\n", returncode=0, stderr=""):
        """Returns (sandbox, calls); calls sees both the sandbox exec and the
        `openshell policy update`, which runner.py issues directly."""
        sb = _RecordingSandbox(stdout=stdout, returncode=returncode, stderr=stderr)

        def fake_run(cmd, **kwargs):
            sb.calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        monkeypatch.setattr(runner.subprocess, "run", fake_run)
        return sb, sb.calls

    def _binaries(self, policy_cmd):
        return [policy_cmd[i + 1] for i, a in enumerate(policy_cmd) if a == "--binary"]

    def test_allowlists_the_resolved_target(self, monkeypatch):
        sb, calls = self._patch(monkeypatch)
        runner._allow_python_network(sb)
        assert "/usr/bin/python3.12" in self._binaries(calls[-1])

    def test_keeps_the_symlink_too(self, monkeypatch):
        sb, calls = self._patch(monkeypatch)
        runner._allow_python_network(sb)
        assert "/usr/bin/python3" in self._binaries(calls[-1])

    def test_does_not_duplicate_when_not_a_symlink(self, monkeypatch):
        sb, calls = self._patch(monkeypatch, stdout="/usr/bin/python3\n")
        runner._allow_python_network(sb)
        assert self._binaries(calls[-1]) == ["/usr/bin/python3"]

    def test_allowlists_every_versioned_interpreter(self, monkeypatch):
        sb, calls = self._patch(monkeypatch, stdout="/usr/bin/python3.12\n/usr/bin/python3.13\n")
        runner._allow_python_network(sb)
        assert self._binaries(calls[-1]) == [
            "/usr/bin/python3",
            "/usr/bin/python3.12",
            "/usr/bin/python3.13",
        ]

    def test_ignores_neighbours_the_glob_sweeps_up(self, monkeypatch):
        """ls /usr/bin/python3.[0-9]* also matches python3.12-config."""
        sb, calls = self._patch(
            monkeypatch, stdout="/usr/bin/python3.12\n/usr/bin/python3.12-config\n"
        )
        runner._allow_python_network(sb)
        assert self._binaries(calls[-1]) == ["/usr/bin/python3", "/usr/bin/python3.12"]

    def test_still_updates_when_resolution_fails(self, monkeypatch):
        sb, calls = self._patch(monkeypatch, stdout="", returncode=1)
        runner._allow_python_network(sb)
        assert self._binaries(calls[-1]) == ["/usr/bin/python3"]

    def test_warns_when_nothing_resolves(self, monkeypatch, capsys):
        sb, _ = self._patch(monkeypatch, stdout="", stderr="no such thing")
        runner._allow_python_network(sb)
        out = capsys.readouterr().out
        assert "could not resolve" in out
        assert "no such thing" in out

    def test_endpoints_scope_the_binary_grant(self, monkeypatch):
        sb, calls = self._patch(monkeypatch)
        runner._allow_python_network(sb)
        assert "aiplatform.googleapis.com:443:read-write:rest:enforce" in calls[-1]
        assert "*-aiplatform.googleapis.com:443:read-write:rest:enforce" in calls[-1]
        assert "aiplatform.googleapis.com:443:read-write" not in calls[-1]
        assert not any(arg.startswith("oauth2.googleapis.com") for arg in calls[-1])

    def test_resolves_through_bash(self, monkeypatch):
        sb, calls = self._patch(monkeypatch)
        runner._allow_python_network(sb)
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

    SB = runner.Sandbox("ci")

    def test_does_not_stream(self, monkeypatch):
        """--tail streams live logs and would hang the job forever."""
        calls = self._patch(monkeypatch, "")
        runner._report_policy_denials(self.SB)
        assert "--tail" not in calls[0]

    def test_bounds_the_window(self, monkeypatch):
        calls = self._patch(monkeypatch, "")
        runner._report_policy_denials(self.SB)
        assert calls[0][:2] == ["openshell", "logs"]
        assert "-n" in calls[0]

    def test_prints_denials(self, monkeypatch, capsys):
        self._patch(monkeypatch, f"CONNECT github.com:443 allowed\n{self.DENIAL}\n")
        runner._report_policy_denials(self.SB)
        out = capsys.readouterr().out
        assert "/usr/bin/python3" in out
        assert "aiplatform.googleapis.com:443" in out

    def test_omits_allowed_traffic(self, monkeypatch, capsys):
        self._patch(monkeypatch, f"CONNECT github.com:443 allowed\n{self.DENIAL}\n")
        runner._report_policy_denials(self.SB)
        assert "github.com:443 allowed" not in capsys.readouterr().out

    def test_reports_none_on_a_clean_run(self, monkeypatch, capsys):
        self._patch(monkeypatch, "CONNECT github.com:443 allowed\n")
        runner._report_policy_denials(self.SB)
        assert "policy denials: none" in capsys.readouterr().out

    def test_truncates_repeated_denials(self, monkeypatch, capsys):
        self._patch(monkeypatch, (self.DENIAL + "\n") * 40)
        runner._report_policy_denials(self.SB)
        out = capsys.readouterr().out
        assert "policy denials: 40" in out
        assert f"... {40 - runner._MAX_DENIALS_SHOWN} more" in out

    def test_survives_an_unavailable_log(self, monkeypatch, capsys):
        """Non-fatal: a missing log must not fail an eval whose judges passed."""
        self._patch(monkeypatch, "", returncode=1)
        runner._report_policy_denials(self.SB)
        assert "log unavailable" in capsys.readouterr().out

    def test_ignores_activity_summaries(self, monkeypatch, capsys):
        """ "denied" also appears inside denied_action_count, once every few
        seconds, all run long."""
        self._patch(monkeypatch, (self.SUMMARY + "\n") * 8)
        runner._report_policy_denials(self.SB)
        assert "policy denials: none" in capsys.readouterr().out

    def test_counts_the_real_ocsf_record(self, monkeypatch, capsys):
        self._patch(monkeypatch, f"{self.SUMMARY}\n{self.OCSF_DENIAL}\n")
        runner._report_policy_denials(self.SB)
        out = capsys.readouterr().out
        assert "policy denials: 1 " in out
        assert "/usr/bin/python3.12" in out


class TestSandboxDependencies:
    def test_installs_with_each_sandbox_python(self):
        sb = mock.Mock(name="strat-eval-0")
        sb.name = "strat-eval-0"
        runner._install_sandbox_dependencies(sb, "/sandbox/workspace")
        workdir, command = sb.exec_in_workdir.call_args.args
        assert workdir == "/sandbox/workspace"
        assert "uv pip install --python python3" in command
        assert "'anthropic[vertex]' .eval-harness" in command


class TestAllowUvPackageNetwork:
    def _sandbox(self, stdout="/usr/local/bin/uv\n/opt/uv/bin/uv\n"):
        sb = mock.Mock()
        sb.name = "strat-eval-3"
        sb.exec_raw.return_value = subprocess.CompletedProcess([], 0, stdout=stdout, stderr="")
        return sb

    def test_allowlists_invoked_and_resolved_uv(self, monkeypatch):
        sb = self._sandbox()
        calls = []
        monkeypatch.setattr(runner.subprocess, "run", lambda cmd, **kwargs: calls.append(cmd))
        runner._allow_uv_package_network(sb)
        binaries = [calls[0][i + 1] for i, arg in enumerate(calls[0]) if arg == "--binary"]
        assert binaries == ["/opt/uv/bin/uv", "/usr/local/bin/uv"]
        assert calls[0][-1] == "strat-eval-3"

    def test_grants_only_package_endpoints(self, monkeypatch):
        sb = self._sandbox()
        calls = []
        monkeypatch.setattr(runner.subprocess, "run", lambda cmd, **kwargs: calls.append(cmd))
        runner._allow_uv_package_network(sb)
        endpoints = [calls[0][i + 1] for i, arg in enumerate(calls[0]) if arg == "--add-endpoint"]
        assert endpoints == [
            "pypi.org:443:read-only",
            "files.pythonhosted.org:443:read-only",
        ]

    def test_fails_clearly_when_uv_is_missing(self):
        sb = self._sandbox(stdout="")
        with pytest.raises(RuntimeError, match="uv was not found inside sandbox strat-eval-3"):
            runner._allow_uv_package_network(sb)


class TestRunEvalGuards:
    def test_errors_when_the_config_is_missing(self, tmp_path, capsys):
        """Nothing downstream can work without it, and the sandbox is expensive
        to start just to fail inside it."""
        assert runner.run_eval(workdir=str(tmp_path), run_id="r1") == 1
        assert "not found" in capsys.readouterr().out


class TestPersistVerdict:
    """The verdict has to reach the PR even when the summary step does not.

    Ported from rfe-creator-eval, where a full run hit the summary budget cap
    and its FAIL never reached the PR. Not hypothetical here either: the last
    real run computed a FAIL and it survived only because the summary did.
    """

    def test_writes_verdict_and_details(self, tmp_path):
        _persist_verdict(str(tmp_path), "FAIL", ["[scope_score] mean: >= 1.5 -> 0.0"])

        data = json.loads((tmp_path / "eval-results" / "verdict.json").read_text())
        assert data == {"verdict": "FAIL", "details": ["[scope_score] mean: >= 1.5 -> 0.0"]}

    def test_no_verdict_writes_nothing(self, tmp_path):
        """score.py printing no REGRESSIONS line means nobody computed a
        verdict — writing one here would invent it."""
        _persist_verdict(str(tmp_path), None, [])

        assert not (tmp_path / "eval-results").exists()

    def test_write_failure_does_not_raise(self, tmp_path):
        """Best-effort: the results are already downloaded by this point, and a
        full disk must not turn a finished eval into a red job."""
        (tmp_path / "eval-results").write_text("a file where the directory should go")

        _persist_verdict(str(tmp_path), "PASS", [])


class TestTeardown:
    """The download runs with check=True, so a failure in it would otherwise
    lose the verdict — the same loss verdict.json exists to prevent, from the
    other end. Deleting the sandboxes and stopping the gateway must happen even
    then, or a failed download leaks containers onto the runner for the rest of
    the job.
    """

    @staticmethod
    def _sandbox(name="ci", on_download=None):
        class _Fake(runner.Sandbox):
            def __init__(self):
                super().__init__(name)
                self.deleted = False

            def download(self, sandbox_path, local_dest, *, check=True):
                if on_download is not None:
                    return on_download()
                return 0

            def delete(self):
                self.deleted = True

        return _Fake()

    def _teardown(self, primary, others=(), workdir=".", verdict=None, details=()):
        return _teardown(
            primary, list(others), "/sandbox/workspace", workdir, verdict, list(details)
        )

    def test_verdict_is_written_when_the_download_raises(self, monkeypatch, tmp_path):
        monkeypatch.setattr(runner, "stop_host_services", lambda: None)

        def _boom():
            raise subprocess.CalledProcessError(1, "openshell sandbox download")

        with pytest.raises(subprocess.CalledProcessError):
            self._teardown(
                self._sandbox(on_download=_boom),
                workdir=str(tmp_path),
                verdict="FAIL",
                details=["x -> y"],
            )

        data = json.loads((tmp_path / "eval-results" / "verdict.json").read_text())
        assert data == {"verdict": "FAIL", "details": ["x -> y"]}

    def test_verdict_is_written_when_stopping_raises(self, monkeypatch, tmp_path):
        monkeypatch.setattr(
            runner,
            "stop_host_services",
            lambda: (_ for _ in ()).throw(RuntimeError("gateway gone")),
        )

        with pytest.raises(RuntimeError):
            self._teardown(self._sandbox(), workdir=str(tmp_path), verdict="PASS")

        assert (tmp_path / "eval-results" / "verdict.json").exists()

    def test_the_failure_still_propagates(self, monkeypatch, tmp_path):
        """Persisting must not turn a broken teardown into a clean one."""
        monkeypatch.setattr(runner, "stop_host_services", lambda: None)

        def _boom():
            raise OSError("no route to host")

        with pytest.raises(OSError, match="no route to host"):
            self._teardown(self._sandbox(on_download=_boom), workdir=str(tmp_path), verdict="FAIL")

    def test_the_download_lands_before_the_write(self, monkeypatch, tmp_path):
        """Ordering, not just presence: the download lands in this same
        directory, so a verdict written first is one it can replace."""
        order = []
        monkeypatch.setattr(runner, "stop_host_services", lambda: None)
        monkeypatch.setattr(runner, "_persist_verdict", lambda *a, **k: order.append("persist"))
        primary = self._sandbox(on_download=lambda: order.append("download") or 0)

        self._teardown(primary, workdir=str(tmp_path), verdict="PASS")

        assert order == ["download", "persist"]

    def test_every_sandbox_is_deleted_and_the_gateway_stopped(self, monkeypatch, tmp_path):
        stopped = []
        monkeypatch.setattr(runner, "stop_host_services", lambda: stopped.append(True))
        primary = self._sandbox()
        others = [self._sandbox("ci-1"), self._sandbox("ci-2")]

        self._teardown(primary, others, workdir=str(tmp_path))

        assert primary.deleted
        assert all(sb.deleted for sb in others)
        assert stopped == [True]

    def test_shards_are_deleted_even_when_the_download_fails(self, monkeypatch, tmp_path):
        """A leaked container holds runner disk for the rest of the job, which
        is exactly what a wide shard run cannot afford."""
        monkeypatch.setattr(runner, "stop_host_services", lambda: None)

        def _boom():
            raise OSError("gone")

        primary = self._sandbox(on_download=_boom)
        others = [self._sandbox("ci-1")]

        with pytest.raises(OSError):
            self._teardown(primary, others, workdir=str(tmp_path))

        assert others[0].deleted
        assert primary.deleted


class TestWarnIfNoSummary:
    """A summary that was never written should say so in the job log.

    This matters more here than in rfe-creator-eval: strat-creator git-ignores
    eval/dataset/cases, so a full run's size depends on whichever
    STRAT_DATA_REPO the form points at and no fixed budget is right for every
    dataset.
    """

    def test_warns_when_the_summary_is_missing(self, capsys):
        _warn_if_no_summary(_RecordingSandbox(returncode=1), "/sandbox/workspace")

        out = capsys.readouterr().out
        assert "WARNING" in out
        assert "eval-results/summary.md" in out

    def test_silent_when_the_summary_exists(self, capsys):
        """The common path. A warning on every run is one nobody reads."""
        _warn_if_no_summary(_RecordingSandbox(returncode=0), "/sandbox/workspace")

        assert capsys.readouterr().out == ""

    def test_the_probe_cannot_fail_the_run(self):
        """check=False: a diagnostic that aborts a finished eval is worse than
        the silence it replaces."""
        sb = _RecordingSandbox(returncode=0)

        _warn_if_no_summary(sb, "/sandbox/workspace")

        assert sb.last_kwargs["check"] is False


class TestRunEvalWiring:
    """Both helpers are only useful if `run_eval` still calls them.

    Source assertions rather than behavior tests, deliberately: `run_eval` is a
    long chain of subprocess calls with no test of its own, and standing up
    enough mocks to reach these two lines would test the mocks.
    """

    def test_teardown_is_the_finally(self):
        source = inspect.getsource(runner.run_eval)

        assert (
            "_teardown(primary, sandboxes[1:], sandbox_workdir, workdir, verdict, verdict_details)"
            in source
        )

    def test_the_summary_step_is_followed_by_the_check(self):
        source = inspect.getsource(runner.run_eval)

        assert "_warn_if_no_summary(primary, sandbox_workdir)" in source


class TestEchoLogTail:
    """A sharded run is silent while it works, so the tail is the only thing
    the job log gets when a shard finishes."""

    def test_prints_the_tail(self, tmp_path, capsys):
        log = tmp_path / "shard-ci-1.log"
        log.write_text("\n".join(f"line {i}" for i in range(100)))

        runner._echo_log_tail("[ci-1]", log)

        out = capsys.readouterr().out
        assert "line 99" in out
        assert "line 0" not in out

    def test_says_how_much_was_elided(self, tmp_path, capsys):
        """Otherwise the tail reads as the whole output and a failure earlier
        in the run looks like it never happened."""
        log = tmp_path / "shard-ci-1.log"
        log.write_text("\n".join(f"line {i}" for i in range(100)))

        runner._echo_log_tail("[ci-1]", log)

        out = capsys.readouterr().out
        assert f"{100 - runner._LOG_TAIL_LINES} earlier lines" in out
        assert "shard-ci-1.log" in out

    def test_short_log_is_printed_whole(self, tmp_path, capsys):
        log = tmp_path / "shard-ci.log"
        log.write_text("only line\n")

        runner._echo_log_tail("[ci]", log)

        out = capsys.readouterr().out
        assert "only line" in out
        assert "earlier lines" not in out

    def test_unreadable_log_is_reported_not_raised(self, tmp_path, capsys):
        """The shard already ran; a missing log must not lose its exit code."""
        runner._echo_log_tail("[ci-2]", tmp_path / "never-written.log")

        assert "could not read" in capsys.readouterr().out

    def test_undecodable_bytes_do_not_crash(self, tmp_path, capsys):
        """Agent output is arbitrary bytes, and a stray one must not take the
        whole run down at the last step."""
        log = tmp_path / "shard-ci.log"
        log.write_bytes(b"before \xff\xfe after\n")

        runner._echo_log_tail("[ci]", log)

        assert "after" in capsys.readouterr().out


class TestDeleteAll:
    """Each delete costs a fixed ~46s the sandbox image imposes (it ignores
    SIGTERM, so podman waits its full stop timeout then SIGKILLs). Serially
    that was 8m29s of a 57-minute run and grows with the shard count."""

    @staticmethod
    def _sandbox(name, on_delete=None):
        class _Fake(runner.Sandbox):
            def __init__(self):
                super().__init__(name)
                self.deleted = False

            def delete(self):
                if on_delete is not None:
                    on_delete(name)
                self.deleted = True

        return _Fake()

    def test_deletes_every_sandbox(self):
        boxes = [self._sandbox(f"ci-{i}") for i in range(5)]

        runner._delete_all(boxes)

        assert all(sb.deleted for sb in boxes)

    def test_deletes_concurrently(self):
        """The whole point: twelve 46s timeouts must cost one timeout, not
        twelve. Asserts overlap rather than wall-clock, which would be flaky."""
        import threading

        in_flight = []
        peak = [0]
        lock = threading.Lock()
        barrier = threading.Barrier(4, timeout=5)

        def _slow(_name):
            with lock:
                in_flight.append(1)
                peak[0] = max(peak[0], len(in_flight))
            barrier.wait()
            with lock:
                in_flight.pop()

        runner._delete_all([self._sandbox(f"ci-{i}", on_delete=_slow) for i in range(4)])

        assert peak[0] == 4

    def test_empty_list_is_a_no_op(self):
        runner._delete_all([])

    def test_reports_how_long_it_took(self, capsys):
        runner._delete_all([self._sandbox("ci")])

        assert "Deleted 1 sandbox(es) in" in capsys.readouterr().out


class TestReportScoringWidth:
    """score.py caps parallelism at min(cases, cpu_count) with no override, so
    the CPU count is what decides whether scoring is 24-wide or 4-wide."""

    def test_flags_the_cpu_count_when_it_is_the_cap(self, capsys):
        runner._report_scoring_width(_RecordingSandbox(stdout="4\n"), 24)

        out = capsys.readouterr().out
        assert "4 of 24 cases at a time" in out
        assert "CPU count is the cap" in out

    def test_no_cap_note_when_every_case_runs_at_once(self, capsys):
        """Then the bottleneck is the serial work inside each case, and the
        note would point at the wrong thing."""
        runner._report_scoring_width(_RecordingSandbox(stdout="32\n"), 24)

        out = capsys.readouterr().out
        assert "24 of 24 cases at a time" in out
        assert "CPU count is the cap" not in out

    def test_unreadable_cpu_count_is_reported_not_raised(self, capsys):
        """A diagnostic must never be why a finished eval fails."""
        runner._report_scoring_width(_RecordingSandbox(stdout="not a number"), 24)

        assert "could not read cpu_count" in capsys.readouterr().out
