"""Workflow-shape tests for the public-lane GitHub Actions workflows.

These pin the security-relevant shape of ``eval.yml`` and ``checks.yml`` the
same way epic-creator-eval's workflow tests do: dispatch-only triggers,
least privileges, stop-commands guards around evaluated output, upload gated
on the symlink check, no stored keys. A workflow that drifts from this shape
fails here before it reaches a paid dispatch.
"""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path
from typing import Any

import yaml

from strat_creator_eval.host_runner import PINNED_HARNESS_SHA

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"
EVAL = WORKFLOWS / "eval.yml"
CHECKS = WORKFLOWS / "checks.yml"


def _load(path: Path) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def _triggers(workflow: dict[str, Any]) -> dict[str, Any]:
    # PyYAML resolves the unquoted YAML 1.1 key "on" to boolean true.
    triggers = workflow.get("on", workflow.get(True))
    assert isinstance(triggers, dict)
    return triggers


def _job(workflow: dict[str, Any], name: str = "evaluate") -> dict[str, Any]:
    job = workflow["jobs"][name]
    assert isinstance(job, dict)
    return job


def _step_texts(job: dict[str, Any]) -> str:
    return "\n".join(str(step.get("run", "")) for step in job["steps"] if "run" in step)


class TestEvalWorkflowShape:
    def test_dispatch_only(self) -> None:
        triggers = _triggers(_load(EVAL))
        assert list(triggers) == ["workflow_dispatch"]

    def test_least_privilege(self) -> None:
        workflow = _load(EVAL)
        assert workflow["permissions"] == {"contents": "read"}
        job = _job(workflow)
        assert job["permissions"] == {"contents": "read", "actions": "read", "id-token": "write"}

    def test_pinned_actions_and_no_credentials_persistence(self) -> None:
        job = _job(_load(EVAL))
        for step in job["steps"]:
            uses = step.get("uses", "")
            if uses.startswith("actions/"):
                # Every actions/* use is SHA-pinned.
                ref = uses.split("@", 1)[1]
                assert len(ref) == 40 and all(c in "0123456789abcdef" for c in ref), uses
            if uses == "actions/checkout@d23441a48e516b6c34aea4fa41551a30e30af803":
                assert step.get("with", {}).get("persist-credentials") is False

    def test_evaluated_output_cannot_forge_workflow_commands(self) -> None:
        texts = _step_texts(_job(_load(EVAL)))
        # The run steps wrap their output in a random stop-commands token and
        # merge stderr into the same pipe, restoring on exit.
        assert "::stop-commands::%s" in texts
        assert "2>&1" in texts
        assert "printf '\\n::%s::\\n' \"$stop_token\"" in texts

    def test_upload_gated_on_symlink_check(self) -> None:
        job = _job(_load(EVAL))
        upload = [
            s for s in job["steps"] if str(s.get("uses", "")).startswith("actions/upload-artifact")
        ]
        assert len(upload) == 1
        assert upload[0]["if"] == "${{ always() && steps.symlink_check.outcome == 'success' }}"
        checks = [s for s in job["steps"] if s.get("id") == "symlink_check"]
        assert len(checks) == 1 and checks[0]["if"] == "always()"

    def test_no_stored_keys_or_model_override(self) -> None:
        text = EVAL.read_text(encoding="utf-8")
        # WIF only; no service-account key secrets.
        assert "workload_identity_provider:" in text
        assert "GCP_CREDENTIALS" not in text
        # The workflow never overrides model roles; the suite config owns them.
        assert "--model" not in text

    def test_harness_pinned_to_the_runner_sha(self) -> None:
        # The workflow's literal must equal the runner's canonical pin.
        assert PINNED_HARNESS_SHA in EVAL.read_text(encoding="utf-8")

    def test_selection_validation_precedes_credential_steps(self) -> None:
        job = _job(_load(EVAL))
        names = [s.get("name", "") for s in job["steps"]]
        validate = names.index("Validate inputs")
        selection = names.index("Validate selection")
        install = names.index("Install fullsend")
        auth = names.index("Authenticate to Google Cloud")
        # Syntax check, the runner's --validate-only gate, and the (mutable,
        # main-tracked) fullsend install all precede the credential export.
        assert validate < selection < install < auth

    def test_quick_mode_is_exported_to_input_validation(self) -> None:
        job = _job(_load(EVAL))
        validate = [s for s in job["steps"] if s.get("name") == "Validate inputs"][0]
        assert validate["env"]["QUICK_MODE"] == "${{ inputs.quick_mode }}"

    def test_selectors_are_mutually_exclusive(self) -> None:
        texts = _step_texts(_job(_load(EVAL)))
        assert "quick_mode and full_suite are mutually exclusive" in texts
        assert "quick_mode and cases are mutually exclusive" in texts
        assert "full_suite and cases are mutually exclusive" in texts

    def test_rejected_case_identifier_is_not_interpolated(self) -> None:
        texts = _step_texts(_job(_load(EVAL)))
        assert "::error::invalid case identifier: $case" not in texts
        assert "::error::invalid case identifier in the cases input" in texts

    def test_full_suite_is_not_the_silent_default(self) -> None:
        # epic's contract: one of quick_mode / cases / full_suite is required;
        # full_suite must not default to true, or an explicit cases selection
        # is silently dropped and the full paid dataset runs.
        inputs = _triggers(_load(EVAL))["workflow_dispatch"]["inputs"]
        assert inputs["full_suite"]["default"] is False
        texts = _step_texts(_job(_load(EVAL)))
        assert "select quick_mode, full_suite, or at least one case" in texts

    def test_validate_only_uses_the_runner_gate(self) -> None:
        texts = _step_texts(_job(_load(EVAL)))
        assert "--validate-only" in texts

    def test_runner_invocation_shape(self) -> None:
        job = _job(_load(EVAL))
        invokers = [
            s for s in job["steps"] if "strat_creator_eval.host_runner" in str(s.get("run", ""))
        ]
        assert invokers, "no step invokes the host runner"
        for step in invokers:
            # Runs dir is passed explicitly in EVERY invocation, never the
            # default inside the PR-controlled checkout (probe-failure
            # diagnostics must land in the uploaded tree).
            assert "--runs-dir" in step["run"], step.get("name")
            assert "--strat-creator" in step["run"], step.get("name")
            assert "--harness" in step["run"], step.get("name")
        # Fullsend version recorded in provenance (the paid run only).
        run_step = [s for s in job["steps"] if s.get("name") == "Run evaluation"][0]
        assert "--fullsend-version" in run_step["run"]

    def test_selector_contract_behavior(self) -> None:
        # Execute the actual Validate inputs script under bash across the
        # input matrix: message-presence tests alone would stay green if the
        # conditions around them were inverted or reordered.
        import os

        job = _job(_load(EVAL))
        script = [s for s in job["steps"] if s.get("name") == "Validate inputs"][0]["run"]
        base = {
            "REVISION": "main",
            "PR": "",
            "CASES": "",
            "QUICK_MODE": "false",
            "FULL_SUITE": "false",
            "PARALLELISM": "12",
            "BASELINE": "",
        }
        cases = [
            ({"QUICK_MODE": "true"}, 0, None),
            ({"CASES": "RHAIRFE-9001-x, RHAIRFE-9002-y"}, 0, None),
            ({"FULL_SUITE": "true"}, 0, None),
            ({}, 1, "select quick_mode, full_suite, or at least one case"),
            (
                {"QUICK_MODE": "true", "FULL_SUITE": "true"},
                1,
                "quick_mode and full_suite are mutually exclusive",
            ),
            (
                {"QUICK_MODE": "true", "CASES": "RHAIRFE-9001-x"},
                1,
                "quick_mode and cases are mutually exclusive",
            ),
            (
                {"FULL_SUITE": "true", "CASES": "RHAIRFE-9001-x"},
                1,
                "full_suite and cases are mutually exclusive",
            ),
            (
                {"QUICK_MODE": "true", "FULL_SUITE": "true", "CASES": "case-one"},
                1,
                "quick_mode and full_suite are mutually exclusive",
            ),
            ({"CASES": "bad!name"}, 1, "invalid case identifier in the cases input"),
        ]
        with tempfile.NamedTemporaryFile("w", suffix=".sh", delete=False) as fh:
            fh.write(script)
            path = fh.name
        try:
            for overrides, expected_rc, expected_msg in cases:
                env = dict(os.environ)
                env.update(base)
                env.update(overrides)
                proc = subprocess.run(["bash", path], env=env, capture_output=True, text=True)
                assert proc.returncode == expected_rc, (overrides, proc.returncode, proc.stderr)
                if expected_msg:
                    assert expected_msg in proc.stdout, (overrides, proc.stdout)
        finally:
            import os as _os

            _os.unlink(path)

    def test_validate_selection_step_is_stop_command_guarded(self) -> None:
        # locate_run errors print baseline-derived run-directory names, so the
        # Validate selection step needs the same stop-commands guard as the
        # evaluation step.
        job = _job(_load(EVAL))
        step = [s for s in job["steps"] if s.get("name") == "Validate selection"][0]
        text = step["run"]
        assert "::stop-commands::%s" in text
        assert 'printf "\\n::%s::\\n" "$stop_token"' in text
        assert "trap" in text and "EXIT" in text

    def test_selector_env_reaches_every_step(self) -> None:
        # An env-block regression in a later step would let a quick dispatch
        # silently fall through to the full paid dataset (the runner defaults
        # to mode "full" when no selector argument is passed), so all three
        # consuming steps must export the selector inputs.
        job = _job(_load(EVAL))
        expected = {
            "QUICK_MODE": "${{ inputs.quick_mode }}",
            "CASES": "${{ inputs.cases }}",
            "FULL_SUITE": "${{ inputs.full_suite }}",
        }
        for name in ("Validate inputs", "Validate selection", "Run evaluation"):
            step = [s for s in job["steps"] if s.get("name") == name][0]
            for key, value in expected.items():
                assert step["env"].get(key) == value, f"{name} env {key}"

    def test_cases_parsing_is_identical_across_steps(self) -> None:
        # The three steps re-derive the case list from raw inputs; drift
        # between the parsers would decouple validation's count from the
        # actually-run selection. The two consuming steps must share one
        # byte-identical parser block, and the validator must split with the
        # same expression it counts over.
        job = _job(_load(EVAL))
        texts = {}
        for name in ("Validate inputs", "Validate selection", "Run evaluation"):
            texts[name] = [s for s in job["steps"] if s.get("name") == name][0]["run"]
        marker = "printf '%s\\n' \"$CASES\" | tr -s ',[:space:]' '\\n'"
        for name, text in texts.items():
            assert marker in text, f"{name} lost the canonical cases parser"

        def consuming_parser(text: str) -> str:
            # The full block from list init through the split that feeds it.
            start = text.index("case_list=()")
            end = text.index(marker, start) + len(marker)
            return text[start:end]

        assert consuming_parser(texts["Validate selection"]) == consuming_parser(
            texts["Run evaluation"]
        ), "the consuming steps' case parsers diverged"
        assert f"for case in $({marker}); do" in texts["Validate inputs"], (
            "the validator no longer counts with the canonical cases parser"
        )

    def test_openshell_provision_timeout_is_parseable(self) -> None:
        # The openshell CLI reads OPENSHELL_PROVISION_TIMEOUT as a plain
        # integer (str::parse().ok(), default 300): a value like "300s" fails
        # that parse, the error is swallowed, and the launch-burst guard goes
        # inert. Pin a bare, quoted, all-digits value.
        value = _job(_load(EVAL))["env"]["OPENSHELL_PROVISION_TIMEOUT"]
        assert isinstance(value, str), value
        assert value.isdigit(), value

    def test_parallelism_default_is_the_measured_safe_burst(self) -> None:
        # Epic-creator-eval, the precedent on the same ubuntu-24.04 image,
        # measured 15 overloading the runner-local podman during the launch
        # burst and pinned 10 as safe; 12 came from the GitLab lane's
        # 12-CPU-runner SHARDS measurement and was never measured here.
        parallelism = _triggers(_load(EVAL))["workflow_dispatch"]["inputs"]["parallelism"]
        assert parallelism["default"] == 10
        assert "launch burst" in parallelism["description"]

    def test_lint_log_rides_the_uploaded_runs_tree(self) -> None:
        # The lint log must land inside eval-runs, the only directory the
        # upload step collects (gated on the symlink check); anything written
        # to a separate artifacts directory is discarded with the runner.
        job = _job(_load(EVAL))
        lint = [s for s in job["steps"] if s.get("name") == "Lint Fullsend configuration"][0]
        assert "eval-runs" in lint["env"]["RUNS_DIR"], lint["env"]
        assert 'tee "$RUNS_DIR/fullsend-lint.log"' in lint["run"]
        assert "eval-artifacts" not in lint["run"]

    def test_eval_dispatches_are_serialized(self) -> None:
        # workflow_dispatch is not deduplicated: without a fixed group an
        # accidental double-dispatch runs two concurrent paid evaluations.
        # Never cancel in progress: killing a paid run discards its spend and
        # its artifacts; queue instead.
        concurrency = _load(EVAL)["concurrency"]
        assert concurrency["group"] == "${{ github.workflow }}"
        assert concurrency["cancel-in-progress"] is False


class TestChecksWorkflowShape:
    def test_push_and_pr_only(self) -> None:
        triggers = _triggers(_load(CHECKS))
        assert set(triggers) == {"push", "pull_request"}
        assert triggers["push"] == {"branches": ["main"]}
        assert triggers["pull_request"] == {"branches": ["main"]}

    def test_read_only(self) -> None:
        assert _load(CHECKS)["permissions"] == {"contents": "read"}

    def test_stale_ci_runs_are_cancelled(self) -> None:
        # Rapid pushes to one PR would stack full CI runs on stale commits.
        concurrency = _load(CHECKS)["concurrency"]
        assert concurrency["group"] == "${{ github.workflow }}-${{ github.ref }}"
        assert concurrency["cancel-in-progress"] is True

    def test_runs_the_suite(self) -> None:
        texts = _step_texts(_job(_load(CHECKS), "python-checks"))
        assert "uv sync --locked" in texts
        assert "make lint" in texts
        assert "make test" in texts
