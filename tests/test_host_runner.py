"""Host-side runner (public lane): selection, config, failure semantics, provenance.

Nothing here needs the network, a harness install or credentials: the harness
steps go through an injected command runner and the config probe is stubbed,
so the whole contract is exercised as a dry run.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest
import yaml

from strat_creator_eval import host_runner as hr

HARNESS_SHA = hr.PINNED_HARNESS_SHA
STRAT_SHA = "1" * 40


# ── fixtures ───────────────────────────────────────────────────────────


def _write_manifest(dataset: Path) -> None:
    lines = []
    for path in sorted(p for p in dataset.rglob("*") if p.is_file()):
        rel = path.relative_to(dataset)
        lines.append(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  ./{rel}")
    (dataset / hr.MANIFEST_NAME).write_text("\n".join(lines) + "\n")


@pytest.fixture
def dataset(tmp_path: Path) -> Path:
    root = tmp_path / "public-test"
    for case in ("RHAIRFE-9002-second", "RHAIRFE-9001-first", "RHAIRFE-9003-third"):
        (root / case).mkdir(parents=True)
        (root / case / "input.yaml").write_text(f"rfe_key: {case[:12]}\n")
    _write_manifest(root)
    return root


@pytest.fixture
def strat_creator(tmp_path: Path) -> Path:
    root = tmp_path / "strat-creator"
    (root / "eval").mkdir(parents=True)
    (root / hr.DEFAULT_CONFIG).write_text(
        "name: strat-creator-eval\n"
        "models: {skill: m-skill, subagent: m-sub, judge: m-judge}\n"
        "runner: {type: claude-code}\n"
    )
    (root / ".fullsend").mkdir()
    (root / ".fullsend" / "config.yaml").write_text(
        yaml.safe_dump(
            {
                "agents": [
                    {"name": "code"},
                    {"source": "strat-creator-eval/strat-creator-eval.yaml"},
                    {"name": "disabled-one", "enabled": False},
                ]
            }
        )
    )
    return root


@pytest.fixture
def harness(tmp_path: Path) -> Path:
    root = tmp_path / "harness"
    scripts = root / hr.HARNESS_SCRIPTS
    scripts.mkdir(parents=True)
    for name in hr._REQUIRED_SCRIPTS:
        (scripts / name).write_text("")
    return root


@pytest.fixture
def heads(monkeypatch: pytest.MonkeyPatch, strat_creator: Path, harness: Path) -> None:
    shas = {strat_creator.resolve(): STRAT_SHA, harness.resolve(): HARNESS_SHA}
    monkeypatch.setattr(hr, "git_head", lambda path: shas.get(Path(path).resolve()))


@pytest.fixture
def probe(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Stub the harness config probe; returns the knobs and records calls."""
    state: dict[str, Any] = {
        "runner_types": ("fullsend", "fullsend"),
        "fullsend": (hr.FullsendTarget("strat-creator-eval", ".fullsend"),),
        "calls": [],
    }

    def fake(
        python: str, harness: Path, overlay: Path, cwd: Path, env: Mapping[str, str]
    ) -> hr.ConfigProbe:
        state["calls"].append(overlay)
        state["overlay"] = yaml.safe_load(overlay.read_text())
        return hr.ConfigProbe(
            eval_name="strat-creator-eval",
            runner_types=tuple(state["runner_types"]),
            fullsend=tuple(state["fullsend"]),
            dataset_path=state["overlay"]["dataset"]["path"],
        )

    monkeypatch.setattr(hr, "probe_config", fake)
    return state


class FakeHarness:
    """Records harness invocations and simulates their outcomes."""

    def __init__(
        self,
        runs_root: Path,
        *,
        workspace_rc: int = 0,
        execute_rc: int = 0,
        judges_rc: int = 0,
        report_rc: int = 0,
        write_cases: bool = True,
    ) -> None:
        self.runs_root = runs_root
        self.workspace_rc = workspace_rc
        self.execute_rc = execute_rc
        self.judges_rc = judges_rc
        self.report_rc = report_rc
        self.write_cases = write_cases
        self.calls: list[list[str]] = []
        self.envs: list[dict[str, str]] = []

    def names(self) -> list[str]:
        out = []
        for cmd in self.calls:
            name = Path(cmd[1]).stem
            out.append(f"{name} {cmd[2]}" if name == "score" else name)
        return out

    def find(self, name: str) -> list[str]:
        return next(c for c in self.calls if Path(c[1]).stem == name)

    def __call__(
        self, cmd: Sequence[str], *, cwd: Path, env: Mapping[str, str], capture: bool = False
    ) -> tuple[int, str]:
        cmd = list(cmd)
        self.calls.append(cmd)
        self.envs.append(dict(env))
        name = Path(cmd[1]).stem
        if name == "workspace":
            assert capture
            return self.workspace_rc, json.dumps({"workspace": "/tmp/agent-eval/x"}) + "\n"
        if name == "execute":
            return self.execute_rc, ""
        if name == "collect":
            if self.write_cases:
                run_id = cmd[cmd.index("--run-id") + 1]
                case = self.runs_root / "strat-creator-eval" / run_id / "cases" / "c1"
                case.mkdir(parents=True, exist_ok=True)
                (case / "run_result.json").write_text("{}")
            return 0, ""
        if name == "score":
            return self.judges_rc, ""
        if name == "report":
            return self.report_rc, ""
        raise AssertionError(f"unexpected command {cmd}")


def _argv(dataset: Path, strat_creator: Path, harness: Path, runs: Path, *extra: str) -> list[str]:
    return [
        "--dataset",
        str(dataset),
        "--strat-creator",
        str(strat_creator),
        "--harness",
        str(harness),
        "--runs-dir",
        str(runs),
        "--run-id",
        "public-test-1-1",
        "--python",
        "/harness-venv/bin/python",
        *extra,
    ]


# ── selection ──────────────────────────────────────────────────────────


def test_dataset_defaults_to_the_shipped_public_dataset() -> None:
    args = hr.build_parser().parse_args([])
    assert args.dataset == hr.DEFAULT_DATASET
    assert hr.DEFAULT_DATASET.parts[-2:] == ("dataset", "public-v1")
    assert hr.DEFAULT_DATASET.is_dir()


def test_quick_mode_is_the_first_sorted_case_of_public_v1() -> None:
    info = hr.inspect_dataset(hr.DEFAULT_DATASET)
    selection = hr.resolve_selection(info.cases, quick_mode=True, cases=None)
    assert selection.mode == "quick"
    assert selection.cases == ("RHAIRFE-9001-red-hat-ai-inference-ui-mvp",)


def test_public_v1_identity_is_recorded_from_its_manifest() -> None:
    info = hr.inspect_dataset(hr.DEFAULT_DATASET)
    manifest = hr.DEFAULT_DATASET / hr.MANIFEST_NAME
    assert info.version == "public-v1"
    assert info.manifest_sha256 == hashlib.sha256(manifest.read_bytes()).hexdigest()
    assert len(info.cases) == 24


def test_full_dataset_when_nothing_is_selected(dataset: Path) -> None:
    info = hr.inspect_dataset(dataset)
    selection = hr.resolve_selection(info.cases, quick_mode=False, cases=None)
    assert selection.mode == "full"
    assert selection.cases == info.cases == tuple(sorted(info.cases))


def test_cases_accept_names_and_unique_keys_in_dataset_order(dataset: Path) -> None:
    info = hr.inspect_dataset(dataset)
    selection = hr.resolve_selection(
        info.cases, quick_mode=False, cases=["RHAIRFE-9003", "RHAIRFE-9001-first"]
    )
    assert selection.cases == ("RHAIRFE-9001-first", "RHAIRFE-9003-third")


@pytest.mark.parametrize(
    ("cases", "message"),
    [
        (["RHAIRFE-9999"], "unknown case"),
        (["../etc"], "unknown case"),
        (["RHAIRFE-9001", "RHAIRFE-9001-first"], "more than once"),
        ([], "at least one"),
    ],
)
def test_bad_case_selection_fails_closed(dataset: Path, cases: list[str], message: str) -> None:
    info = hr.inspect_dataset(dataset)
    with pytest.raises(hr.HostRunnerError, match=message):
        hr.resolve_selection(info.cases, quick_mode=False, cases=cases)


def test_quick_mode_and_cases_are_mutually_exclusive(dataset: Path) -> None:
    with pytest.raises(SystemExit):
        hr.build_parser().parse_args(["--quick-mode", "--cases", "x"])
    with pytest.raises(hr.HostRunnerError, match="mutually exclusive"):
        hr.resolve_selection(("a",), quick_mode=True, cases=["a"])


@pytest.mark.parametrize("value", ["0", "-1", "two", "1.5"])
def test_parallelism_must_be_a_positive_integer(value: str) -> None:
    with pytest.raises(SystemExit):
        hr.build_parser().parse_args(["--parallelism", value])


def test_parallelism_default_and_value() -> None:
    assert hr.build_parser().parse_args([]).parallelism == hr.DEFAULT_PARALLELISM
    assert hr.build_parser().parse_args(["--parallelism", "3"]).parallelism == 3


def test_tampered_dataset_is_refused(dataset: Path) -> None:
    (dataset / "RHAIRFE-9001-first" / "input.yaml").write_text("rfe_key: CHANGED\n")
    with pytest.raises(hr.HostRunnerError, match="checksum mismatch"):
        hr.inspect_dataset(dataset)


def test_unlisted_dataset_file_is_refused(dataset: Path) -> None:
    (dataset / "RHAIRFE-9001-first" / "extra.md").write_text("x")
    with pytest.raises(hr.HostRunnerError, match="not covered"):
        hr.inspect_dataset(dataset)


def test_symlink_in_dataset_is_refused(dataset: Path) -> None:
    os.symlink("/etc/passwd", dataset / "RHAIRFE-9001-first" / "leak")
    with pytest.raises(hr.HostRunnerError, match="symlink"):
        hr.inspect_dataset(dataset)


def test_dataset_without_manifest_has_no_digest(dataset: Path) -> None:
    (dataset / hr.MANIFEST_NAME).unlink()
    assert hr.inspect_dataset(dataset).manifest_sha256 is None


@pytest.mark.parametrize("run_id", ["a/b", "..", "has space", ""])
def test_unsafe_run_id_is_refused(run_id: str) -> None:
    with pytest.raises(hr.HostRunnerError):
        hr.validate_run_id(run_id)


def test_default_run_id_and_url_under_actions() -> None:
    env = {
        "GITHUB_RUN_ID": "42",
        "GITHUB_RUN_ATTEMPT": "2",
        "GITHUB_SERVER_URL": "https://github.com",
        "GITHUB_REPOSITORY": "fullsend-ai/strat-creator-evals",
    }
    assert hr.default_run_id("public-v1", env) == "public-v1-42-2"
    assert hr.default_run_url(env) == (
        "https://github.com/fullsend-ai/strat-creator-evals/actions/runs/42/attempts/2"
    )
    assert hr.default_run_url({}) == "local"
    assert hr.default_run_id("public-v1", {}).startswith("public-v1-")


# ── validation happens before anything is spent ────────────────────────


def test_validate_only_runs_nothing(
    dataset: Path, probe: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeHarness(Path("/nonexistent"))
    rc = hr.main(
        ["--dataset", str(dataset), "--quick-mode", "--validate-only", "--run-id", "r1"],
        run_cmd=fake,
    )
    assert rc == 0
    assert fake.calls == []
    assert probe["calls"] == []
    assert "RHAIRFE-9001-first" in capsys.readouterr().out


def test_bad_selection_fails_before_checkouts_are_read(
    tmp_path: Path, dataset: Path, probe: dict[str, Any]
) -> None:
    fake = FakeHarness(tmp_path / "runs")
    rc = hr.main(
        _argv(dataset, tmp_path / "absent", tmp_path / "absent", tmp_path / "runs")
        + ["--cases", "RHAIRFE-0000"],
        run_cmd=fake,
    )
    assert rc == hr.VALIDATION_EXIT
    assert fake.calls == []
    assert probe["calls"] == []


def test_missing_baseline_dir_fails_validation(dataset: Path, tmp_path: Path) -> None:
    rc = hr.main(
        [
            "--dataset",
            str(dataset),
            "--validate-only",
            "--baseline-run",
            str(tmp_path / "absent"),
        ]
    )
    assert rc == hr.VALIDATION_EXIT


def test_running_requires_both_checkouts(dataset: Path) -> None:
    assert hr.main(["--dataset", str(dataset), "--quick-mode"]) == hr.VALIDATION_EXIT


def test_target_without_eval_config_gets_an_actionable_error(tmp_path: Path) -> None:
    (tmp_path / "sc").mkdir()
    with pytest.raises(hr.HostRunnerError) as err:
        hr.check_strat_creator(tmp_path / "sc", hr.DEFAULT_CONFIG)
    message = str(err.value)
    assert "target revision is not compatible with this eval pipeline" in message
    assert "Update the target branch to include the expected eval assets" in message


@pytest.mark.parametrize("config", ["/etc/eval.yaml", "../eval.yaml"])
def test_config_must_stay_inside_the_checkout(strat_creator: Path, config: str) -> None:
    with pytest.raises(hr.HostRunnerError, match="relative"):
        hr.check_strat_creator(strat_creator, config)


def test_unpinned_harness_is_refused(harness: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(hr, "git_head", lambda path: "f" * 40)
    with pytest.raises(hr.HostRunnerError, match=hr.PINNED_HARNESS_SHA):
        hr.check_harness(harness, hr.PINNED_HARNESS_SHA)


def test_incomplete_harness_is_refused(tmp_path: Path) -> None:
    with pytest.raises(hr.HostRunnerError, match="workspace.py"):
        hr.check_harness(tmp_path, hr.PINNED_HARNESS_SHA)


def test_existing_run_dir_is_refused(
    tmp_path: Path,
    dataset: Path,
    strat_creator: Path,
    harness: Path,
    heads: None,
    probe: dict[str, Any],
) -> None:
    runs = tmp_path / "runs"
    (runs / "strat-creator-eval" / "public-test-1-1").mkdir(parents=True)
    fake = FakeHarness(runs)
    rc = hr.main(_argv(dataset, strat_creator, harness, runs, "--quick-mode"), run_cmd=fake)
    assert rc == hr.VALIDATION_EXIT
    assert fake.calls == []


def test_unregistered_fullsend_agent_is_refused_before_spend(
    tmp_path: Path,
    dataset: Path,
    strat_creator: Path,
    harness: Path,
    heads: None,
    probe: dict[str, Any],
    capsys: pytest.CaptureFixture[str],
) -> None:
    probe["fullsend"] = (hr.FullsendTarget("not-there", ".fullsend"),)
    fake = FakeHarness(tmp_path / "runs")
    rc = hr.main(
        _argv(dataset, strat_creator, harness, tmp_path / "runs", "--quick-mode"), run_cmd=fake
    )
    assert rc == hr.VALIDATION_EXIT
    assert fake.calls == []
    assert "'not-there' is not registered" in capsys.readouterr().err


def test_registered_agents_match_name_or_source_stem(strat_creator: Path) -> None:
    names = hr.registered_fullsend_agents(strat_creator / ".fullsend")
    assert names == {"code", "strat-creator-eval"}
    assert hr.registered_fullsend_agents(strat_creator / "absent") == set()


def test_non_fullsend_config_is_refused(strat_creator: Path) -> None:
    with pytest.raises(hr.HostRunnerError, match="fullsend runner"):
        hr.check_fullsend_agents(strat_creator, ())


# ── the fullsend profile ───────────────────────────────────────────────


def test_synthesized_overlay_changes_only_runner_env_and_dataset(
    tmp_path: Path, strat_creator: Path, dataset: Path
) -> None:
    dest = tmp_path / "profile"
    dest.mkdir()
    base = strat_creator / hr.DEFAULT_CONFIG
    path, source = hr.write_overlay(strat_creator, base, dataset, "strat-creator-eval", dest)
    overlay = yaml.safe_load(path.read_text())

    assert source == "synthesized"
    assert set(overlay) == {"extends", "runner", "execution", "dataset"}
    assert "models" not in overlay
    assert overlay["runner"] == {
        "type": "fullsend",
        "agent": "strat-creator-eval",
        "extra_args": ["--forge", "github"],
    }
    assert overlay["execution"] == {"env": {"JIRA_SERVER": "", "JIRA_USER": "", "JIRA_TOKEN": ""}}
    # Absolute: an absolute dataset.path is not resolved against the config dir.
    assert overlay["dataset"] == {"path": str(dataset)}
    assert Path(overlay["dataset"]["path"]).is_absolute()
    # The harness rejects an absolute `extends:`; the relative one reaches the base.
    assert not Path(overlay["extends"]).is_absolute()
    assert (dest / overlay["extends"]).resolve() == base.resolve()


def test_upstream_profile_is_preferred_and_only_the_dataset_is_overridden(
    tmp_path: Path, strat_creator: Path, dataset: Path
) -> None:
    upstream = strat_creator / hr.UPSTREAM_PROFILE
    upstream.parent.mkdir(parents=True)
    upstream.write_text("extends: ../strat-refine.yaml\nrunner: {type: fullsend, agent: x}\n")
    dest = tmp_path / "profile"
    dest.mkdir()
    path, source = hr.write_overlay(
        strat_creator, strat_creator / hr.DEFAULT_CONFIG, dataset, "ignored", dest
    )
    overlay = yaml.safe_load(path.read_text())
    assert source == f"upstream {hr.UPSTREAM_PROFILE}"
    assert set(overlay) == {"extends", "dataset"}
    assert (dest / overlay["extends"]).resolve() == upstream.resolve()


# ── per-case isolation ─────────────────────────────────────────────────


def test_fullsend_runs_cases_concurrently_up_to_the_case_count() -> None:
    assert hr.effective_parallelism(12, ("fullsend", "fullsend"), 24) == 12
    assert hr.effective_parallelism(12, ("fullsend", "fullsend"), 1) == 1


def test_any_host_side_step_forces_serial_execution(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert hr.effective_parallelism(12, ("fullsend", "claude-code"), 24) == 1
    assert "/tmp/strat-assess/review" in capsys.readouterr().out


def test_host_side_runner_forces_parallelism_one_end_to_end(
    tmp_path: Path,
    dataset: Path,
    strat_creator: Path,
    harness: Path,
    heads: None,
    probe: dict[str, Any],
) -> None:
    probe["runner_types"] = ("claude-code", "fullsend")
    runs = tmp_path / "runs"
    fake = FakeHarness(runs)
    hr.main(_argv(dataset, strat_creator, harness, runs, "--parallelism", "8"), run_cmd=fake)
    execute = fake.find("execute")
    assert execute[execute.index("--parallelism") + 1] == "1"


# ── pipeline and failure semantics ─────────────────────────────────────


def _run(
    tmp_path: Path,
    dataset: Path,
    strat_creator: Path,
    harness: Path,
    *extra: str,
    **fake_kwargs: Any,
) -> tuple[int, FakeHarness, Path]:
    runs = tmp_path / "runs"
    fake = FakeHarness(runs, **fake_kwargs)
    rc = hr.main(_argv(dataset, strat_creator, harness, runs, *extra), run_cmd=fake)
    return rc, fake, runs / "strat-creator-eval" / "public-test-1-1"


def _provenance(run_dir: Path) -> dict[str, str]:
    text = (run_dir / hr.PROVENANCE_NAME).read_text()
    return dict(line.split(": ", 1) for line in text.splitlines())


def test_success_runs_the_five_steps_in_order(
    tmp_path: Path,
    dataset: Path,
    strat_creator: Path,
    harness: Path,
    heads: None,
    probe: dict[str, Any],
) -> None:
    rc, fake, run_dir = _run(tmp_path, dataset, strat_creator, harness, "--quick-mode")
    assert rc == 0
    assert fake.names() == ["workspace", "execute", "collect", "score judges", "report"]
    for cmd in fake.calls:
        assert cmd[0] == "/harness-venv/bin/python"
        assert "--skill" not in cmd
        assert "--model" not in cmd
    workspace = fake.find("workspace")
    assert workspace[workspace.index("--cases") + 1 :] == ["RHAIRFE-9001-first"]
    execute = fake.find("execute")
    assert execute[execute.index("--workspace") + 1] == "/tmp/agent-eval/x"
    assert execute[execute.index("--parallelism") + 1] == "1"
    assert "--baseline" not in fake.find("report")


def test_full_dataset_passes_no_case_filter(
    tmp_path: Path,
    dataset: Path,
    strat_creator: Path,
    harness: Path,
    heads: None,
    probe: dict[str, Any],
) -> None:
    rc, fake, _ = _run(tmp_path, dataset, strat_creator, harness, "--parallelism", "12")
    assert rc == 0
    assert "--cases" not in fake.find("workspace")
    execute = fake.find("execute")
    assert execute[execute.index("--parallelism") + 1] == "3"


def test_threshold_fail_is_nonzero_but_only_after_the_report(
    tmp_path: Path,
    dataset: Path,
    strat_creator: Path,
    harness: Path,
    heads: None,
    probe: dict[str, Any],
) -> None:
    rc, fake, run_dir = _run(tmp_path, dataset, strat_creator, harness, "--quick-mode", judges_rc=1)
    assert rc == 1
    assert fake.names()[-1] == "report"
    assert _provenance(run_dir)["exit_code"] == "1"


def test_failed_execution_is_still_collected_judged_and_reported(
    tmp_path: Path,
    dataset: Path,
    strat_creator: Path,
    harness: Path,
    heads: None,
    probe: dict[str, Any],
) -> None:
    rc, fake, run_dir = _run(
        tmp_path, dataset, strat_creator, harness, "--quick-mode", execute_rc=3
    )
    assert rc == 3
    assert fake.names() == ["workspace", "execute", "collect", "score judges", "report"]
    assert _provenance(run_dir)["judged"] == "true"


def test_empty_run_is_collected_but_never_judged(
    tmp_path: Path,
    dataset: Path,
    strat_creator: Path,
    harness: Path,
    heads: None,
    probe: dict[str, Any],
) -> None:
    rc, fake, run_dir = _run(
        tmp_path, dataset, strat_creator, harness, "--quick-mode", write_cases=False
    )
    assert rc == hr.EMPTY_RUN_EXIT
    assert fake.names() == ["workspace", "execute", "collect"]
    assert _provenance(run_dir)["judged"] == "false"


def test_empty_run_keeps_the_execution_exit_code(
    tmp_path: Path,
    dataset: Path,
    strat_creator: Path,
    harness: Path,
    heads: None,
    probe: dict[str, Any],
) -> None:
    rc, fake, _ = _run(
        tmp_path,
        dataset,
        strat_creator,
        harness,
        "--quick-mode",
        execute_rc=4,
        write_cases=False,
    )
    assert rc == 4
    assert "score judges" not in fake.names()


def test_workspace_failure_stops_before_execution(
    tmp_path: Path,
    dataset: Path,
    strat_creator: Path,
    harness: Path,
    heads: None,
    probe: dict[str, Any],
) -> None:
    rc, fake, run_dir = _run(
        tmp_path, dataset, strat_creator, harness, "--quick-mode", workspace_rc=1
    )
    assert rc == 1
    assert fake.names() == ["workspace"]
    assert (run_dir / hr.PROVENANCE_NAME).is_file()


def test_report_failure_is_propagated(
    tmp_path: Path,
    dataset: Path,
    strat_creator: Path,
    harness: Path,
    heads: None,
    probe: dict[str, Any],
) -> None:
    rc, _, _ = _run(tmp_path, dataset, strat_creator, harness, "--quick-mode", report_rc=5)
    assert rc == 5


def test_baseline_is_staged_and_passed_to_the_report(
    tmp_path: Path,
    dataset: Path,
    strat_creator: Path,
    harness: Path,
    heads: None,
    probe: dict[str, Any],
) -> None:
    previous = tmp_path / "artifact" / "strat-creator-eval" / "public-test-0-1"
    previous.mkdir(parents=True)
    (previous / "run_result.json").write_text("{}")
    (previous / "summary.yaml").write_text("{}\n")
    rc, fake, run_dir = _run(
        tmp_path,
        dataset,
        strat_creator,
        harness,
        "--quick-mode",
        "--baseline-run",
        str(tmp_path / "artifact"),
    )
    assert rc == 0
    report = fake.find("report")
    assert report[report.index("--baseline") + 1] == "public-test-0-1"
    assert (run_dir.parent / "public-test-0-1" / "summary.yaml").is_file()
    assert _provenance(run_dir)["baseline_run"] == "public-test-0-1"


def test_harness_env_is_scrubbed_and_points_at_the_runs_dir(
    tmp_path: Path,
    dataset: Path,
    strat_creator: Path,
    harness: Path,
    heads: None,
    probe: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-should-not-pass")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "oauth-should-not-pass")
    monkeypatch.setenv("JIRA_TOKEN", "jira-should-not-pass")
    monkeypatch.setenv("ANTHROPIC_VERTEX_PROJECT_ID", "vertex-project")
    rc, fake, _ = _run(tmp_path, dataset, strat_creator, harness, "--quick-mode")
    assert rc == 0
    for env in fake.envs:
        assert "ANTHROPIC_API_KEY" not in env
        assert "CLAUDE_CODE_OAUTH_TOKEN" not in env
        assert not any(k.startswith("JIRA_") for k in env)
        assert env["ANTHROPIC_VERTEX_PROJECT_ID"] == "vertex-project"
        assert env["AGENT_EVAL_RUNS_DIR"] == str((tmp_path / "runs").resolve())


def test_provenance_records_the_revisions_dataset_and_run(
    tmp_path: Path,
    dataset: Path,
    strat_creator: Path,
    harness: Path,
    heads: None,
    probe: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GITHUB_SERVER_URL", "https://github.com")
    monkeypatch.setenv("GITHUB_REPOSITORY", "fullsend-ai/strat-creator-evals")
    monkeypatch.setenv("GITHUB_RUN_ID", "77")
    monkeypatch.delenv("GITHUB_RUN_ATTEMPT", raising=False)
    rc, _, run_dir = _run(tmp_path, dataset, strat_creator, harness, "--cases", "RHAIRFE-9002")
    assert rc == 0
    prov = _provenance(run_dir)
    manifest = dataset / hr.MANIFEST_NAME
    assert prov["strat_creator_sha"] == STRAT_SHA
    assert prov["harness_sha"] == HARNESS_SHA
    assert prov["harness_version"] == hr.PINNED_HARNESS_VERSION
    assert prov["dataset_version"] == "public-test"
    assert prov["dataset_manifest_sha256"] == hashlib.sha256(manifest.read_bytes()).hexdigest()
    assert prov["run_url"] == "https://github.com/fullsend-ai/strat-creator-evals/actions/runs/77"
    assert prov["selection"] == "cases"
    assert prov["cases"] == "RHAIRFE-9002-second"
    assert prov["fullsend_profile"] == "synthesized"
    profile = yaml.safe_load((run_dir / hr.PROFILE_COPY_NAME).read_text())
    assert "models" not in profile


def test_child_env_helper() -> None:
    env = hr.child_env({"PATH": "/bin", "JIRA_USER": "u", "ANTHROPIC_API_KEY": "k"}, Path("/r"))
    assert env == {"PATH": "/bin", "AGENT_EVAL_RUNS_DIR": "/r"}


def test_has_case_results_ignores_symlinks(tmp_path: Path) -> None:
    case = tmp_path / "cases" / "c1"
    case.mkdir(parents=True)
    os.symlink("/etc/hostname", case / "run_result.json")
    assert not hr.has_case_results(tmp_path)
    (case / "run_result.json").unlink()
    (case / "run_result.json").write_text("{}")
    assert hr.has_case_results(tmp_path)
