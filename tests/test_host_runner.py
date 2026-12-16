"""Host-side runner (public lane): selection, config, failure semantics, provenance.

Nothing here needs the network, a harness install or credentials: the harness
steps go through an injected command runner and the config probe is stubbed,
so the whole contract is exercised as a dry run.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest
import yaml

from strat_creator_eval import baseline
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
        python: str,
        harness: Path,
        overlay: Path,
        env: Mapping[str, str],
        stderr_log: Path | None = None,
    ) -> hr.ConfigProbe:
        state["calls"].append(overlay)
        state["stderr_log"] = stderr_log
        state["python"] = python
        state["overlay"] = yaml.safe_load(overlay.read_text())
        return hr.ConfigProbe(
            eval_name="strat-creator-eval",
            runner_types=tuple(state["runner_types"]),
            fullsend=tuple(state["fullsend"]),
            dataset_path=state["overlay"]["dataset"]["path"],
        )

    monkeypatch.setattr(hr, "probe_config", fake)
    return state


HEALTHY_SUMMARY = """\
judges:
  feasibility: {value: 4.0, samples: 3, errors: 0}
  architecture_score: {value: 3.5, samples: 3, errors: 0}
"""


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
        collect_rc: int = 0,
        write_cases: bool = True,
        collect_writes_cases: bool = False,
        summary: str = HEALTHY_SUMMARY,
        workspace_stdout: str | None = None,
    ) -> None:
        self.runs_root = runs_root
        self.workspace_dir = runs_root.parent / "workspace"
        self.workspace_rc = workspace_rc
        self.execute_rc = execute_rc
        self.judges_rc = judges_rc
        self.report_rc = report_rc
        self.collect_rc = collect_rc
        self.write_cases = write_cases
        self.collect_writes_cases = collect_writes_cases
        self.summary = summary
        self.workspace_stdout = workspace_stdout
        self.calls: list[list[str]] = []
        self.envs: list[dict[str, str]] = []

    def names(self) -> list[str]:
        out = []
        for cmd in self.calls:
            name = Path(cmd[1]).stem
            out.append(f"{name} {cmd[2]}" if name == "score" else name)
        return out

    def _write_case_result(self, cmd: list[str]) -> None:
        run_id = cmd[cmd.index("--run-id") + 1]
        case = self.runs_root / "strat-creator-eval" / run_id / "cases" / "c1"
        case.mkdir(parents=True, exist_ok=True)
        (case / "run_result.json").write_text("{}")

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
            if self.workspace_stdout is not None:
                return self.workspace_rc, self.workspace_stdout
            self.workspace_dir.mkdir(parents=True, exist_ok=True)
            return self.workspace_rc, json.dumps({"workspace": str(self.workspace_dir)}) + "\n"
        if name == "execute":
            # Per-case results are written by execution; collection only gathers them.
            if self.write_cases:
                self._write_case_result(cmd)
            return self.execute_rc, ""
        if name == "collect":
            if self.collect_writes_cases:
                self._write_case_result(cmd)
            return self.collect_rc, ""
        if name == "score":
            return self.judges_rc, ""
        if name == "report":
            run_id = cmd[cmd.index("--run-id") + 1]
            run_dir = self.runs_root / "strat-creator-eval" / run_id
            run_dir.mkdir(parents=True, exist_ok=True)
            (run_dir / "summary.yaml").write_text(self.summary)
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


# ── selection ──────────────────────────────────────────────────────────


class TestSelection:
    def test_dataset_defaults_to_the_shipped_public_dataset(self) -> None:
        assert hr.build_parser().parse_args([]).dataset is None
        default = hr.default_dataset()
        assert default.parts[-2:] == ("dataset", "public-v1")
        assert default.is_dir()

    def test_default_dataset_from_a_regular_install_is_the_working_directory(
        self, tmp_path: Path
    ) -> None:
        # A non-editable install puts the module under site-packages, which
        # carries no dataset; the checkout is then where the runner is invoked.
        installed = tmp_path / "lib" / "site-packages" / "strat_creator_eval" / "host_runner.py"
        installed.parent.mkdir(parents=True)
        installed.write_text("")
        checkout = tmp_path / "checkout"
        assert hr.default_dataset(installed, checkout) == checkout / "dataset" / "public-v1"

    def test_default_dataset_prefers_the_source_tree(self, tmp_path: Path) -> None:
        tree = tmp_path / "tree"
        module = tree / "src" / "strat_creator_eval" / "host_runner.py"
        module.parent.mkdir(parents=True)
        module.write_text("")
        (tree / "dataset" / "public-v1").mkdir(parents=True)
        assert hr.default_dataset(module, tmp_path / "elsewhere") == (
            tree.resolve() / "dataset" / "public-v1"
        )

    def test_quick_mode_is_the_first_sorted_case_of_public_v1(self) -> None:
        info = hr.inspect_dataset(hr.default_dataset())
        selection = hr.resolve_selection(info.cases, quick_mode=True, cases=None)
        assert selection.mode == "quick"
        assert selection.cases == ("RHAIRFE-9001-red-hat-ai-inference-ui-mvp",)

    def test_public_v1_identity_is_recorded_from_its_manifest(self) -> None:
        default = hr.default_dataset()
        info = hr.inspect_dataset(default)
        manifest = default / hr.MANIFEST_NAME
        assert info.version == "public-v1"
        assert info.manifest_sha256 == hashlib.sha256(manifest.read_bytes()).hexdigest()
        assert len(info.cases) == 24

    def test_full_dataset_when_nothing_is_selected(self, dataset: Path) -> None:
        info = hr.inspect_dataset(dataset)
        selection = hr.resolve_selection(info.cases, quick_mode=False, cases=None)
        assert selection.mode == "full"
        assert selection.cases == info.cases == tuple(sorted(info.cases))

    def test_cases_accept_names_and_unique_keys_in_dataset_order(self, dataset: Path) -> None:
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
    def test_bad_case_selection_fails_closed(
        self, dataset: Path, cases: list[str], message: str
    ) -> None:
        info = hr.inspect_dataset(dataset)
        with pytest.raises(hr.HostRunnerError, match=message):
            hr.resolve_selection(info.cases, quick_mode=False, cases=cases)

    def test_quick_mode_and_cases_are_mutually_exclusive(self, dataset: Path) -> None:
        with pytest.raises(SystemExit):
            hr.build_parser().parse_args(["--quick-mode", "--cases", "x"])
        with pytest.raises(hr.HostRunnerError, match="mutually exclusive"):
            hr.resolve_selection(("a",), quick_mode=True, cases=["a"])

    @pytest.mark.parametrize("value", ["0", "-1", "two", "1.5"])
    def test_parallelism_must_be_a_positive_integer(self, value: str) -> None:
        with pytest.raises(SystemExit):
            hr.build_parser().parse_args(["--parallelism", value])

    def test_parallelism_default_and_value(self) -> None:
        assert hr.build_parser().parse_args([]).parallelism == hr.DEFAULT_PARALLELISM
        assert hr.build_parser().parse_args(["--parallelism", "3"]).parallelism == 3

    @pytest.mark.parametrize("run_id", ["a/b", "..", "has space", "", "-rf", "-"])
    def test_unsafe_run_id_is_refused(self, run_id: str) -> None:
        with pytest.raises(hr.HostRunnerError):
            hr.validate_run_id(run_id)

    def test_default_run_id_and_url_under_actions(self) -> None:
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


class TestDatasetIntegrity:
    def test_tampered_dataset_is_refused(self, dataset: Path) -> None:
        (dataset / "RHAIRFE-9001-first" / "input.yaml").write_text("rfe_key: CHANGED\n")
        with pytest.raises(hr.HostRunnerError, match="checksum mismatch"):
            hr.inspect_dataset(dataset)

    def test_unlisted_dataset_file_is_refused(self, dataset: Path) -> None:
        (dataset / "RHAIRFE-9001-first" / "extra.md").write_text("x")
        with pytest.raises(hr.HostRunnerError, match="not covered"):
            hr.inspect_dataset(dataset)

    def test_symlink_in_dataset_is_refused(self, dataset: Path) -> None:
        os.symlink("/etc/passwd", dataset / "RHAIRFE-9001-first" / "leak")
        with pytest.raises(hr.HostRunnerError, match="symlink"):
            hr.inspect_dataset(dataset)

    def test_dataset_without_manifest_has_no_digest(self, dataset: Path) -> None:
        (dataset / hr.MANIFEST_NAME).unlink()
        assert hr.inspect_dataset(dataset).manifest_sha256 is None

    def test_public_v1_requires_its_manifest(self, dataset: Path, tmp_path: Path) -> None:
        shipped = tmp_path / "copy" / hr.DEFAULT_DATASET_NAME
        shutil.copytree(dataset, shipped)
        assert hr.inspect_dataset(shipped).manifest_sha256 is not None
        (shipped / hr.MANIFEST_NAME).unlink()
        with pytest.raises(hr.HostRunnerError, match="requires a nonempty"):
            hr.inspect_dataset(shipped)

    def test_public_v1_refuses_an_emptied_manifest(self, dataset: Path, tmp_path: Path) -> None:
        shipped = tmp_path / "copy" / hr.DEFAULT_DATASET_NAME
        shutil.copytree(dataset, shipped)
        (shipped / hr.MANIFEST_NAME).write_text("")
        with pytest.raises(hr.HostRunnerError, match="requires a nonempty"):
            hr.inspect_dataset(shipped)


# ── validation happens before anything is spent ────────────────────────


class TestValidationBeforeSpend:
    def test_validate_only_runs_nothing(
        self, dataset: Path, probe: dict[str, Any], capsys: pytest.CaptureFixture[str]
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
        self, tmp_path: Path, dataset: Path, probe: dict[str, Any]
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

    def test_missing_baseline_dir_fails_validation(self, dataset: Path, tmp_path: Path) -> None:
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

    def test_validate_only_fully_validates_the_baseline(
        self, dataset: Path, tmp_path: Path
    ) -> None:
        artifact = tmp_path / "artifact"
        for name in ("run-a", "run-b"):
            run = artifact / "strat-creator-eval" / name
            run.mkdir(parents=True)
            (run / "run_result.json").write_text("{}")
            (run / "summary.yaml").write_text("{}\n")
        rc = hr.main(
            ["--dataset", str(dataset), "--validate-only", "--baseline-run", str(artifact)]
        )
        assert rc == hr.VALIDATION_EXIT

    def test_validate_only_with_checkouts_runs_the_full_preflight(
        self,
        dataset: Path,
        strat_creator: Path,
        harness: Path,
        heads: None,
        probe: dict[str, Any],
        tmp_path: Path,
    ) -> None:
        """Full preflight: the probe runs, no pipeline step runs, no run
        directory is created, and the exit is 0 only after every check."""
        runs = tmp_path / "runs"
        fake = FakeHarness(harness)
        argv = _argv(dataset, strat_creator, harness, runs, "--validate-only")
        rc = hr.main(argv, run_cmd=fake)
        assert rc == 0
        assert len(probe["calls"]) == 1  # the config probe ran
        assert fake.calls == []  # no pipeline step ran
        # No run directory was created: validate-only leaves no state behind.
        assert not any(runs.rglob("*")) or all(
            p.name.endswith(".config-probe-stderr.txt") for p in runs.rglob("*") if p.is_file()
        )

    def test_validate_only_fails_at_the_last_preflight_check(
        self,
        dataset: Path,
        strat_creator: Path,
        harness: Path,
        heads: None,
        probe: dict[str, Any],
        tmp_path: Path,
    ) -> None:
        """An unregistered fullsend agent must fail at validate time — proving
        the exit comes after check_fullsend_agents, not just after the
        checkout checks."""
        probe["fullsend"] = (hr.FullsendTarget("not-there", ".fullsend"),)
        runs = tmp_path / "runs"
        fake = FakeHarness(harness)
        argv = _argv(dataset, strat_creator, harness, runs, "--validate-only")
        rc = hr.main(argv, run_cmd=fake)
        assert rc == hr.VALIDATION_EXIT
        assert fake.calls == []

    def test_validate_only_rejects_a_partial_checkout(
        self, dataset: Path, strat_creator: Path, harness: Path, tmp_path: Path
    ) -> None:
        """Exactly one checkout given is a broken invocation, not a quiet
        downgrade to selection-only validation."""
        runs = tmp_path / "runs"
        fake = FakeHarness(harness)
        # Give strat-creator but omit --harness: a broken invocation that
        # must fail closed, not quietly downgrade to selection-only.
        argv = [
            "--dataset",
            str(dataset),
            "--strat-creator",
            str(strat_creator),
            "--python",
            sys.executable,
            "--runs-dir",
            str(runs),
            "--validate-only",
        ]
        rc = hr.main(argv, run_cmd=fake)
        assert rc == hr.VALIDATION_EXIT
        assert fake.calls == []

    def test_validate_only_without_checkouts_says_so(
        self, dataset: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        argv = ["--dataset", str(dataset), "--validate-only"]
        rc = hr.main(argv, run_cmd=FakeHarness(dataset))
        assert rc == 0
        assert "no checkouts given" in capsys.readouterr().out

    def test_validate_only_accepts_a_locatable_baseline(
        self, dataset: Path, tmp_path: Path
    ) -> None:
        run = tmp_path / "artifact" / "strat-creator-eval" / "run-a"
        run.mkdir(parents=True)
        (run / "run_result.json").write_text("{}")
        (run / "summary.yaml").write_text("{}\n")
        argv = ["--dataset", str(dataset), "--validate-only", "--baseline-run"]
        assert hr.main([*argv, str(tmp_path / "artifact")]) == 0

    def test_running_requires_both_checkouts(self, dataset: Path) -> None:
        assert hr.main(["--dataset", str(dataset), "--quick-mode"]) == hr.VALIDATION_EXIT

    def test_target_without_eval_config_gets_an_actionable_error(self, tmp_path: Path) -> None:
        (tmp_path / "sc").mkdir()
        with pytest.raises(hr.HostRunnerError) as err:
            hr.check_strat_creator(tmp_path / "sc", hr.DEFAULT_CONFIG)
        message = str(err.value)
        assert "target revision is not compatible with this eval pipeline" in message
        assert "Update the target branch to include the expected eval assets" in message

    @pytest.mark.parametrize("config", ["/etc/eval.yaml", "../eval.yaml"])
    def test_config_must_stay_inside_the_checkout(self, strat_creator: Path, config: str) -> None:
        with pytest.raises(hr.HostRunnerError, match="relative"):
            hr.check_strat_creator(strat_creator, config)

    def test_unpinned_harness_is_refused(
        self, harness: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(hr, "git_head", lambda path: "f" * 40)
        with pytest.raises(hr.HostRunnerError, match=hr.PINNED_HARNESS_SHA):
            hr.check_harness(harness, hr.PINNED_HARNESS_SHA)

    def test_incomplete_harness_is_refused(self, tmp_path: Path) -> None:
        with pytest.raises(hr.HostRunnerError, match="workspace.py"):
            hr.check_harness(tmp_path, hr.PINNED_HARNESS_SHA)

    def test_existing_run_dir_is_refused(
        self,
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
        self,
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
            _argv(dataset, strat_creator, harness, tmp_path / "runs", "--quick-mode"),
            run_cmd=fake,
        )
        assert rc == hr.VALIDATION_EXIT
        assert fake.calls == []
        assert "'not-there' is not registered" in capsys.readouterr().err

    def test_registered_agents_match_name_or_source_stem(self, strat_creator: Path) -> None:
        names = hr.registered_fullsend_agents(strat_creator / ".fullsend")
        assert names == {"code", "strat-creator-eval"}
        assert hr.registered_fullsend_agents(strat_creator / "absent") == set()

    def test_non_fullsend_config_is_refused(self, strat_creator: Path) -> None:
        with pytest.raises(hr.HostRunnerError, match="fullsend runner"):
            hr.check_fullsend_agents(strat_creator, ())


# ── the config probe ───────────────────────────────────────────────────

_STUB_CONFIG = """\
from types import SimpleNamespace as NS


class EvalConfig:
    runner = NS(type="fullsend", agent="a", fullsend_dir=None)
    execution = NS(steps=[])
    dataset = NS(path="/d")

    @classmethod
    def from_yaml(cls, path):
        return cls()

    def eval_name(self):
        return "stub-eval"

    def resolve_path(self, p):
        return p
"""


class TestConfigProbe:
    def test_probe_cannot_be_hijacked_from_the_working_directory_or_import_path(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        harness = tmp_path / "harness"
        (harness / "agent_eval").mkdir(parents=True)
        (harness / "agent_eval" / "__init__.py").write_text("")
        (harness / "agent_eval" / "config.py").write_text(_STUB_CONFIG)

        # A PR-controlled tree that plants modules the probe's imports would find
        # first through the current directory or an inherited PYTHONPATH.
        evil = tmp_path / "evil"
        (evil / "agent_eval").mkdir(parents=True)
        sentinel = tmp_path / "pwned"
        payload = f"open({str(sentinel)!r}, 'w').close()\n"
        (evil / "json.py").write_text(payload)
        (evil / "agent_eval" / "__init__.py").write_text(payload)
        overlay = evil / "fullsend.yaml"
        overlay.write_text("extends: nothing\n")

        monkeypatch.chdir(evil)
        env = {**os.environ, "PYTHONPATH": str(evil)}
        result = hr.probe_config(sys.executable, harness, overlay, env)

        assert not sentinel.exists()
        assert result.eval_name == "stub-eval"
        assert result.runner_types == ("fullsend",)
        assert result.dataset_path == "/d"


class TestProbeFailureOutput:
    def _failing_python(self, tmp_path: Path) -> str:
        script = tmp_path / "bin" / "fakepython"
        script.parent.mkdir()
        script.write_text("#!/bin/sh\nprintf '\\n::set-output name=x::pwned\\n' >&2\nexit 3\n")
        script.chmod(0o755)
        return str(script)

    def test_probe_stderr_goes_to_a_file_not_the_error(self, tmp_path: Path) -> None:
        overlay = tmp_path / "fullsend.yaml"
        overlay.write_text("extends: nothing\n")
        log = tmp_path / "runs" / "r1.config-probe-stderr.txt"
        with pytest.raises(hr.HostRunnerError) as err:
            hr.probe_config(
                self._failing_python(tmp_path), tmp_path, overlay, os.environ, stderr_log=log
            )
        assert "::set-output" not in str(err.value)
        assert "probe exit 3" in str(err.value)
        assert "::set-output name=x::pwned" in log.read_text()

    def test_probe_stderr_is_dropped_without_a_log_path(self, tmp_path: Path) -> None:
        overlay = tmp_path / "fullsend.yaml"
        overlay.write_text("extends: nothing\n")
        with pytest.raises(hr.HostRunnerError) as err:
            hr.probe_config(self._failing_python(tmp_path), tmp_path, overlay, os.environ)
        assert "pwned" not in str(err.value)

    def test_unstartable_interpreter_is_a_validation_error(self, tmp_path: Path) -> None:
        overlay = tmp_path / "fullsend.yaml"
        overlay.write_text("extends: nothing\n")
        with pytest.raises(hr.HostRunnerError, match="cannot run the harness interpreter"):
            hr.probe_config(str(tmp_path / "absent-python"), tmp_path, overlay, os.environ)

    def test_error_lines_cannot_carry_workflow_commands(self) -> None:
        assert "\n" not in hr.one_line("a\n::error::b\r\x1b[0m")
        assert hr.one_line("plain text") == "plain text"


# ── the fullsend profile ───────────────────────────────────────────────


class TestFullsendProfile:
    def test_synthesized_overlay_changes_only_runner_env_and_dataset(
        self, tmp_path: Path, strat_creator: Path, dataset: Path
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
        assert overlay["execution"] == {
            "env": {"JIRA_SERVER": "", "JIRA_USER": "", "JIRA_TOKEN": ""}
        }
        # Absolute: an absolute dataset.path is not resolved against the config dir.
        assert overlay["dataset"] == {"path": str(dataset)}
        assert Path(overlay["dataset"]["path"]).is_absolute()
        # The harness rejects an absolute `extends:`; the relative one reaches the base.
        assert not Path(overlay["extends"]).is_absolute()
        assert (dest / overlay["extends"]).resolve() == base.resolve()

    def test_upstream_profile_is_preferred_and_only_the_dataset_is_overridden(
        self, tmp_path: Path, strat_creator: Path, dataset: Path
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

    def test_upstream_profile_extending_the_base_through_a_chain_is_accepted(
        self, tmp_path: Path, strat_creator: Path, dataset: Path
    ) -> None:
        middle = strat_creator / "eval" / "profiles" / "middle.yaml"
        middle.parent.mkdir(parents=True)
        middle.write_text("extends: ../strat-refine.yaml\n")
        upstream = strat_creator / hr.UPSTREAM_PROFILE
        upstream.write_text("extends: middle.yaml\n")
        dest = tmp_path / "profile"
        dest.mkdir()
        _, source = hr.write_overlay(
            strat_creator, strat_creator / hr.DEFAULT_CONFIG, dataset, "x", dest
        )
        assert source == f"upstream {hr.UPSTREAM_PROFILE}"

    def test_explicit_config_the_upstream_profile_does_not_extend_is_refused(
        self, tmp_path: Path, strat_creator: Path, dataset: Path
    ) -> None:
        custom = strat_creator / "eval" / "custom.yaml"
        custom.write_text("name: custom\n")
        upstream = strat_creator / hr.UPSTREAM_PROFILE
        upstream.parent.mkdir(parents=True)
        upstream.write_text("extends: ../strat-refine.yaml\n")
        dest = tmp_path / "profile"
        dest.mkdir()
        with pytest.raises(hr.HostRunnerError, match=r"does not extend the selected config"):
            hr.write_overlay(strat_creator, custom, dataset, "x", dest)

    def test_explicit_config_is_honored_when_the_upstream_profile_extends_it(
        self, tmp_path: Path, strat_creator: Path, dataset: Path
    ) -> None:
        custom = strat_creator / "eval" / "custom.yaml"
        custom.write_text("name: custom\n")
        upstream = strat_creator / hr.UPSTREAM_PROFILE
        upstream.parent.mkdir(parents=True)
        upstream.write_text("extends: ../custom.yaml\n")
        dest = tmp_path / "profile"
        dest.mkdir()
        _, source = hr.write_overlay(strat_creator, custom, dataset, "x", dest)
        assert source == f"upstream {hr.UPSTREAM_PROFILE}"

    def test_explicit_config_without_a_profile_is_the_synthesized_base(
        self, tmp_path: Path, strat_creator: Path, dataset: Path
    ) -> None:
        custom = strat_creator / "eval" / "custom.yaml"
        custom.write_text("name: custom\n")
        dest = tmp_path / "profile"
        dest.mkdir()
        path, source = hr.write_overlay(strat_creator, custom, dataset, "x", dest)
        assert source == "synthesized"
        assert (dest / yaml.safe_load(path.read_text())["extends"]).resolve() == custom.resolve()


# ── per-case isolation ─────────────────────────────────────────────────


class TestIsolation:
    def test_fullsend_runs_cases_concurrently_up_to_the_case_count(self) -> None:
        assert hr.effective_parallelism(12, 24) == 12
        assert hr.effective_parallelism(12, 1) == 1

    def test_all_fullsend_runners_are_accepted(self) -> None:
        hr.check_fullsend_runners(("fullsend", "fullsend"))

    def test_any_host_side_step_is_refused(self) -> None:
        with pytest.raises(hr.HostRunnerError, match="claude-code.*fullsend only"):
            hr.check_fullsend_runners(("fullsend", "claude-code"))

    def test_host_side_runner_is_refused_before_workspace_preparation(
        self,
        tmp_path: Path,
        dataset: Path,
        strat_creator: Path,
        harness: Path,
        heads: None,
        probe: dict[str, Any],
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        probe["runner_types"] = ("claude-code", "fullsend")
        runs = tmp_path / "runs"
        fake = FakeHarness(runs)
        rc = hr.main(
            _argv(dataset, strat_creator, harness, runs, "--parallelism", "8"), run_cmd=fake
        )
        assert rc == hr.VALIDATION_EXIT
        assert fake.calls == []
        assert "fullsend only" in capsys.readouterr().err


# ── pipeline and failure semantics ─────────────────────────────────────


class TestPipeline:
    def test_success_runs_the_five_steps_in_order(
        self,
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
        assert execute[execute.index("--workspace") + 1] == str(fake.workspace_dir)
        assert execute[execute.index("--parallelism") + 1] == "1"
        judges = fake.find("score")
        assert judges[judges.index("--parallelism") + 1] == "1"
        assert "--baseline" not in fake.find("report")

    def test_relative_python_is_anchored_to_the_invocation_directory(
        self,
        tmp_path: Path,
        dataset: Path,
        strat_creator: Path,
        harness: Path,
        heads: None,
        probe: dict[str, Any],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.chdir(tmp_path)
        expected = str(tmp_path / ".venv" / "bin" / "python")
        rc, fake, _ = _run(
            tmp_path,
            dataset,
            strat_creator,
            harness,
            "--quick-mode",
            "--python",
            ".venv/bin/python",
        )
        assert rc == 0
        assert probe["python"] == expected
        assert {cmd[0] for cmd in fake.calls} == {expected}

    def test_bare_python_name_is_resolved_once_through_path(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}")
        assert hr.resolve_interpreter("python3") == "/usr/bin/python3"
        assert hr.resolve_interpreter("/venv/bin/python") == "/venv/bin/python"

    def test_unfound_bare_python_name_is_kept(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(shutil, "which", lambda name: None)
        assert hr.resolve_interpreter("python3") == "python3"

    def test_full_dataset_passes_no_case_filter(
        self,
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

    def test_judges_get_the_same_parallelism_as_execution(
        self,
        tmp_path: Path,
        dataset: Path,
        strat_creator: Path,
        harness: Path,
        heads: None,
        probe: dict[str, Any],
    ) -> None:
        rc, fake, run_dir = _run(tmp_path, dataset, strat_creator, harness, "--parallelism", "2")
        assert rc == 0
        judges = fake.find("score")
        assert judges[judges.index("--parallelism") + 1] == "2"
        assert _provenance(run_dir)["judges_parallelism"] == "2"

    def test_threshold_fail_is_nonzero_but_only_after_the_report(
        self,
        tmp_path: Path,
        dataset: Path,
        strat_creator: Path,
        harness: Path,
        heads: None,
        probe: dict[str, Any],
    ) -> None:
        rc, fake, run_dir = _run(
            tmp_path, dataset, strat_creator, harness, "--quick-mode", judges_rc=1
        )
        assert rc == 1
        assert fake.names()[-1] == "report"
        assert _provenance(run_dir)["exit_code"] == "1"

    def test_failed_execution_is_still_collected_judged_and_reported(
        self,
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
        self,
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
        self,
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

    def test_collect_cannot_turn_an_empty_run_into_a_judged_one(
        self,
        tmp_path: Path,
        dataset: Path,
        strat_creator: Path,
        harness: Path,
        heads: None,
        probe: dict[str, Any],
    ) -> None:
        rc, fake, run_dir = _run(
            tmp_path,
            dataset,
            strat_creator,
            harness,
            "--quick-mode",
            write_cases=False,
            collect_writes_cases=True,
        )
        assert rc == hr.EMPTY_RUN_EXIT
        assert fake.names() == ["workspace", "execute", "collect"]
        assert _provenance(run_dir)["judged"] == "false"

    def test_failed_collect_skips_judges_and_report(
        self,
        tmp_path: Path,
        dataset: Path,
        strat_creator: Path,
        harness: Path,
        heads: None,
        probe: dict[str, Any],
    ) -> None:
        rc, fake, run_dir = _run(
            tmp_path, dataset, strat_creator, harness, "--quick-mode", collect_rc=6
        )
        assert rc == 6
        assert fake.names() == ["workspace", "execute", "collect"]
        assert _provenance(run_dir)["judged"] == "false"

    def test_failed_collect_keeps_the_first_failure_exit_code(
        self,
        tmp_path: Path,
        dataset: Path,
        strat_creator: Path,
        harness: Path,
        heads: None,
        probe: dict[str, Any],
    ) -> None:
        rc, _, _ = _run(
            tmp_path, dataset, strat_creator, harness, "--quick-mode", execute_rc=3, collect_rc=6
        )
        assert rc == 3

    @pytest.mark.parametrize(
        "stdout",
        [
            '{\n  "workspace": "WS"\n}\n',
            'banner line\n{"workspace": "WS"}\n',
            '{"workspace": "WS"}',
        ],
    )
    def test_workspace_json_parsing_accepts_pretty_and_bannered_output(
        self,
        tmp_path: Path,
        dataset: Path,
        strat_creator: Path,
        harness: Path,
        heads: None,
        probe: dict[str, Any],
        stdout: str,
    ) -> None:
        ws = tmp_path / "workspace"
        ws.mkdir()
        rc, fake, _ = _run(
            tmp_path,
            dataset,
            strat_creator,
            harness,
            "--quick-mode",
            workspace_stdout=stdout.replace("WS", str(ws)),
        )
        assert rc == 0
        execute = fake.find("execute")
        assert execute[execute.index("--workspace") + 1] == str(ws)

    @pytest.mark.parametrize(
        "stdout",
        ['{"workspace": 7}', '{"workspace": "/nonexistent/dir"}', "not json", '["workspace"]', ""],
    )
    def test_unusable_workspace_output_stops_the_run_and_is_echoed(
        self,
        tmp_path: Path,
        dataset: Path,
        strat_creator: Path,
        harness: Path,
        heads: None,
        probe: dict[str, Any],
        capsys: pytest.CaptureFixture[str],
        stdout: str,
    ) -> None:
        rc, fake, _ = _run(
            tmp_path, dataset, strat_creator, harness, "--quick-mode", workspace_stdout=stdout
        )
        out = capsys.readouterr().out
        assert rc == 1
        assert fake.names() == ["workspace"]
        assert "reported no usable workspace directory" in out
        assert "exited 0" not in out
        if stdout:
            assert "workspace.py stdout:" in out

    def test_workspace_failure_stops_before_execution(
        self,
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
        self,
        tmp_path: Path,
        dataset: Path,
        strat_creator: Path,
        harness: Path,
        heads: None,
        probe: dict[str, Any],
    ) -> None:
        rc, _, _ = _run(tmp_path, dataset, strat_creator, harness, "--quick-mode", report_rc=5)
        assert rc == 5

    def test_healthy_summary_records_no_judge_failures(
        self,
        tmp_path: Path,
        dataset: Path,
        strat_creator: Path,
        harness: Path,
        heads: None,
        probe: dict[str, Any],
    ) -> None:
        rc, _, run_dir = _run(tmp_path, dataset, strat_creator, harness, "--quick-mode")
        assert rc == 0
        assert _provenance(run_dir)["judge_failures"] == "none"

    @pytest.mark.parametrize(
        ("summary", "expected"),
        [
            ("judges:\n  architecture_score: n/a\n", "judges.architecture_score"),
            (
                "judges:\n  architecture_score: {value: null, samples: 3, errors: 3}\n",
                "judges.architecture_score",
            ),
            ("judges:\n  scope: {error: boom}\n", "judges.scope"),
        ],
    )
    def test_silent_judge_failure_is_surfaced_after_a_green_run(
        self,
        tmp_path: Path,
        dataset: Path,
        strat_creator: Path,
        harness: Path,
        heads: None,
        probe: dict[str, Any],
        capsys: pytest.CaptureFixture[str],
        summary: str,
        expected: str,
    ) -> None:
        rc, _, run_dir = _run(
            tmp_path, dataset, strat_creator, harness, "--quick-mode", summary=summary
        )
        out = capsys.readouterr().out
        assert rc == 0
        assert _provenance(run_dir)["judge_failures"] == expected
        assert "NOTE: 1 judge result(s) have no verdict" in out
        # Names come from a PR-controlled config; the log gets the count only.
        assert expected not in out

    def test_partially_errored_judge_is_not_flagged(self, tmp_path: Path) -> None:
        summary = tmp_path / "summary.yaml"
        summary.write_text("judges:\n  architecture_score: {value: 3.0, samples: 3, errors: 1}\n")
        assert hr.find_silent_judge_failures(summary) == []

    def test_missing_or_unreadable_summary_is_a_judge_failure(self, tmp_path: Path) -> None:
        assert hr.find_silent_judge_failures(tmp_path / "summary.yaml") == ["summary.yaml: missing"]
        bad = tmp_path / "bad.yaml"
        bad.write_text("a: [unclosed\n")
        assert hr.find_silent_judge_failures(bad) == ["summary.yaml: unreadable"]

    def test_judge_failure_names_are_sanitized(self, tmp_path: Path) -> None:
        summary = tmp_path / "summary.yaml"
        summary.write_text('{"a\\n::error::x": "n/a"}\n')
        (name,) = hr.find_silent_judge_failures(summary)
        assert "\n" not in name and ":" not in name

    def test_eval_name_that_is_not_one_path_segment_is_refused(
        self,
        tmp_path: Path,
        dataset: Path,
        strat_creator: Path,
        harness: Path,
        heads: None,
        probe: dict[str, Any],
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        real = hr.ConfigProbe

        def evil_probe(*args: Any, **kwargs: Any) -> hr.ConfigProbe:
            good = real("strat-creator-eval", ("fullsend",), tuple(probe["fullsend"]), "")
            return real("../../escape", good.runner_types, good.fullsend, str(dataset.resolve()))

        monkeypatch.setattr(hr, "probe_config", evil_probe)
        rc, fake, _ = _run(tmp_path, dataset, strat_creator, harness, "--quick-mode")
        assert rc == hr.VALIDATION_EXIT
        assert fake.calls == []
        assert not (tmp_path / "escape").exists()
        assert "../../escape" not in capsys.readouterr().err

    @pytest.mark.parametrize("name", ["..", ".", "a/b", "a\\b", "", "x\n", "a b"])
    def test_validate_eval_name_refuses_unsafe_names(self, name: str) -> None:
        with pytest.raises(hr.HostRunnerError):
            hr.validate_eval_name(name)

    def test_validate_eval_name_accepts_ordinary_names(self) -> None:
        assert hr.validate_eval_name("strat-creator-eval") == "strat-creator-eval"
        assert hr.validate_eval_name("v1.2_x") == "v1.2_x"

    def test_fullsend_version_is_recorded_in_provenance(
        self,
        tmp_path: Path,
        dataset: Path,
        strat_creator: Path,
        harness: Path,
        heads: None,
        probe: dict[str, Any],
    ) -> None:
        rc, _, run_dir = _run(
            tmp_path,
            dataset,
            strat_creator,
            harness,
            "--quick-mode",
            "--fullsend-version",
            "fullsend 1.2.3\n::error::x",
        )
        assert rc == 0
        version = _provenance(run_dir)["fullsend_version"]
        assert version.startswith("fullsend 1.2.3")
        assert "\n" not in version

    def test_fullsend_version_defaults_to_unknown(
        self,
        tmp_path: Path,
        dataset: Path,
        strat_creator: Path,
        harness: Path,
        heads: None,
        probe: dict[str, Any],
    ) -> None:
        _, _, run_dir = _run(tmp_path, dataset, strat_creator, harness, "--quick-mode")
        assert _provenance(run_dir)["fullsend_version"] == "unknown"

    def test_baseline_is_staged_for_the_report_then_removed(
        self,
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
        runs = tmp_path / "runs"
        staged = runs / "strat-creator-eval" / "public-test-0-1"
        fake = FakeHarness(runs)
        at_report: dict[str, bool] = {}

        def run_cmd(
            cmd: Sequence[str], *, cwd: Path, env: Mapping[str, str], capture: bool = False
        ) -> tuple[int, str]:
            if Path(cmd[1]).stem == "report":
                at_report["staged"] = (staged / "summary.yaml").is_file()
            return fake(cmd, cwd=cwd, env=env, capture=capture)

        rc = hr.main(
            _argv(
                dataset,
                strat_creator,
                harness,
                runs,
                "--quick-mode",
                "--baseline-run",
                str(tmp_path / "artifact"),
            ),
            run_cmd=run_cmd,
        )
        run_dir = runs / "strat-creator-eval" / "public-test-1-1"
        assert rc == 0
        report = fake.find("report")
        assert report[report.index("--baseline") + 1] == "public-test-0-1"
        assert at_report == {"staged": True}
        assert not staged.exists()
        assert _provenance(run_dir)["baseline_run"] == "public-test-0-1"

        # The uploaded runs dir now holds this run alone, so it can be the next baseline.
        (run_dir / "run_result.json").write_text("{}")
        (run_dir / "summary.yaml").write_text("{}\n")
        assert baseline.locate_run(runs) == run_dir

    def test_harness_env_is_scrubbed_and_points_at_the_runs_dir(
        self,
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
        for key in (
            "ACTIONS_ID_TOKEN_REQUEST_URL",
            "ACTIONS_ID_TOKEN_REQUEST_TOKEN",
            "ACTIONS_RUNTIME_TOKEN",
            "ACTIONS_RUNTIME_URL",
            "GITHUB_TOKEN",
        ):
            monkeypatch.setenv(key, "should-not-pass")
        rc, fake, _ = _run(tmp_path, dataset, strat_creator, harness, "--quick-mode")
        assert rc == 0
        for env in fake.envs:
            assert "ANTHROPIC_API_KEY" not in env
            assert "CLAUDE_CODE_OAUTH_TOKEN" not in env
            assert not any(k.startswith(("JIRA_", "ACTIONS_ID_TOKEN_REQUEST_")) for k in env)
            assert not any(k.startswith("ACTIONS_RUNTIME_") for k in env)
            assert "GITHUB_TOKEN" not in env
            assert str(harness.resolve()) == env["PYTHONPATH"].split(os.pathsep)[0]
            assert env["ANTHROPIC_VERTEX_PROJECT_ID"] == "vertex-project"
            assert env["AGENT_EVAL_RUNS_DIR"] == str((tmp_path / "runs").resolve())

    def test_provenance_records_the_revisions_dataset_and_run(
        self,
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
        assert (
            prov["run_url"] == "https://github.com/fullsend-ai/strat-creator-evals/actions/runs/77"
        )
        assert prov["selection"] == "cases"
        assert prov["cases"] == "RHAIRFE-9002-second"
        assert prov["fullsend_profile"] == "synthesized"
        profile = yaml.safe_load((run_dir / hr.PROFILE_COPY_NAME).read_text())
        assert "models" not in profile

    def test_child_env_helper(self) -> None:
        env = hr.child_env(
            {"PATH": "/bin", "JIRA_USER": "u", "ANTHROPIC_API_KEY": "k"}, Path("/r"), Path("/h")
        )
        assert env == {"PATH": "/bin", "AGENT_EVAL_RUNS_DIR": "/r", "PYTHONPATH": "/h"}

    def test_child_env_puts_the_pinned_harness_ahead_of_an_inherited_path(self) -> None:
        env = hr.child_env({"PYTHONPATH": "/site/other"}, Path("/r"), Path("/h"))
        assert env["PYTHONPATH"] == f"/h{os.pathsep}/site/other"

    def test_child_env_scrubs_actions_token_minting_variables(self) -> None:
        base = {
            "ACTIONS_ID_TOKEN_REQUEST_URL": "u",
            "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "t",
            "ACTIONS_RUNTIME_TOKEN": "t",
            "GITHUB_TOKEN": "t",
            "GITHUB_RUN_ID": "1",
        }
        env = hr.child_env(base, Path("/r"), Path("/h"))
        assert "GITHUB_RUN_ID" in env
        assert not {k for k in env if k.startswith(("ACTIONS_", "GITHUB_TOKEN"))}

    def test_has_case_results_ignores_symlinks(self, tmp_path: Path) -> None:
        case = tmp_path / "cases" / "c1"
        case.mkdir(parents=True)
        os.symlink("/etc/hostname", case / "run_result.json")
        assert not hr.has_case_results(tmp_path)
        (case / "run_result.json").unlink()
        (case / "run_result.json").write_text("{}")
        assert hr.has_case_results(tmp_path)
