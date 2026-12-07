"""Workflow-shape tests for the public-lane GitHub Actions workflows.

These pin the security-relevant shape of ``eval.yml`` and ``checks.yml`` the
same way epic-creator-eval's workflow tests do: dispatch-only triggers,
least privileges, stop-commands guards around evaluated output, upload gated
on the symlink check, no stored keys. A workflow that drifts from this shape
fails here before it reaches a paid dispatch.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"
EVAL = WORKFLOWS / "eval.yml"
CHECKS = WORKFLOWS / "checks.yml"
HARNESS_SHA = "945cf608bfafcf29913a2d5f87d05e79b90f114c"  # v1.70.0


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
        assert HARNESS_SHA in EVAL.read_text(encoding="utf-8")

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
        texts = _step_texts(_job(_load(EVAL)))
        assert "python -m strat_creator_eval.host_runner" in texts
        # Runs dir is passed explicitly, never the default inside the checkout.
        assert "--runs-dir" in texts
        # Fullsend version recorded in provenance.
        assert "--fullsend-version" in texts


class TestChecksWorkflowShape:
    def test_push_and_pr_only(self) -> None:
        triggers = _triggers(_load(CHECKS))
        assert set(triggers) == {"push", "pull_request"}
        assert triggers["push"] == {"branches": ["main"]}
        assert triggers["pull_request"] == {"branches": ["main"]}

    def test_read_only(self) -> None:
        assert _load(CHECKS)["permissions"] == {"contents": "read"}

    def test_runs_the_suite(self) -> None:
        texts = _step_texts(_job(_load(CHECKS), "python-checks"))
        assert "uv sync --locked" in texts
        assert "make lint" in texts
        assert "make test" in texts
