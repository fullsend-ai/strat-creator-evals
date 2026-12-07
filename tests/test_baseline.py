"""Locating and staging a previous run for report.py --baseline."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from strat_creator_eval import baseline


def _make_run(root: Path, run_id: str, eval_name: str = "strat-creator-eval") -> Path:
    run = root / eval_name / run_id
    (run / "cases" / "case-a").mkdir(parents=True)
    (run / "run_result.json").write_text("{}")
    (run / "summary.yaml").write_text("judges: {}\n")
    (run / "cases" / "case-a" / "run_result.json").write_text("{}")
    return run


class TestLocateRun:
    def test_locates_the_single_run_in_an_uploaded_runs_dir(self, tmp_path: Path) -> None:
        run = _make_run(tmp_path, "public-v1-100-1")
        assert baseline.locate_run(tmp_path) == run

    def test_locates_a_run_given_directly(self, tmp_path: Path) -> None:
        run = _make_run(tmp_path, "public-v1-100-1")
        assert baseline.locate_run(run) == run

    def test_no_run_is_an_error(self, tmp_path: Path) -> None:
        (tmp_path / "something").mkdir()
        with pytest.raises(baseline.BaselineError, match="no run found"):
            baseline.locate_run(tmp_path)

    def test_two_runs_are_an_error_not_a_guess(self, tmp_path: Path) -> None:
        _make_run(tmp_path, "public-v1-100-1")
        _make_run(tmp_path, "public-v1-101-1")
        with pytest.raises(baseline.BaselineError, match="more than one run"):
            baseline.locate_run(tmp_path)

    def test_missing_directory_is_an_error(self, tmp_path: Path) -> None:
        with pytest.raises(baseline.BaselineError, match="not found"):
            baseline.locate_run(tmp_path / "absent")

    def test_symlink_anywhere_in_the_artifact_is_refused(self, tmp_path: Path) -> None:
        run = _make_run(tmp_path, "public-v1-100-1")
        os.symlink("/etc/passwd", run / "cases" / "case-a" / "leak.txt")
        with pytest.raises(baseline.BaselineError, match="symlink"):
            baseline.locate_run(tmp_path)

    def test_symlinked_root_is_refused(self, tmp_path: Path) -> None:
        real = tmp_path / "real"
        _make_run(real, "public-v1-100-1")
        link = tmp_path / "link"
        os.symlink(real, link)
        with pytest.raises(baseline.BaselineError, match="symlink"):
            baseline.locate_run(link)


class TestStage:
    def test_stage_copies_next_to_the_new_run(self, tmp_path: Path) -> None:
        run = _make_run(tmp_path / "artifact", "public-v1-100-1")
        runs = tmp_path / "runs" / "strat-creator-eval"
        baseline_id = baseline.stage(run, runs, "public-v1-200-1")
        assert baseline_id == "public-v1-100-1"
        assert (runs / baseline_id / "summary.yaml").is_file()
        assert (runs / baseline_id / "cases" / "case-a" / "run_result.json").is_file()

    def test_stage_refuses_the_current_run_id(self, tmp_path: Path) -> None:
        run = _make_run(tmp_path / "artifact", "public-v1-100-1")
        with pytest.raises(baseline.BaselineError, match="current run id"):
            baseline.stage(run, tmp_path / "runs", "public-v1-100-1")

    def test_stage_refuses_to_overwrite(self, tmp_path: Path) -> None:
        run = _make_run(tmp_path / "artifact", "public-v1-100-1")
        runs = tmp_path / "runs"
        (runs / "public-v1-100-1").mkdir(parents=True)
        with pytest.raises(baseline.BaselineError, match="already exists"):
            baseline.stage(run, runs, "public-v1-200-1")

    @pytest.mark.parametrize("name", ["bad id", "-rf"])
    def test_stage_refuses_an_unsafe_run_id(self, tmp_path: Path, name: str) -> None:
        run = tmp_path / name
        run.mkdir()
        with pytest.raises(baseline.BaselineError, match="does not match"):
            baseline.stage(run, tmp_path / "runs", "public-v1-200-1")

    def test_unstage_leaves_only_the_new_run_to_serve_as_the_next_baseline(
        self, tmp_path: Path
    ) -> None:
        previous = _make_run(tmp_path / "artifact", "public-v1-100-1")
        runs_root = tmp_path / "runs"
        current = _make_run(runs_root, "public-v1-200-1")
        eval_runs = runs_root / "strat-creator-eval"
        baseline_id = baseline.stage(previous, eval_runs, "public-v1-200-1")
        with pytest.raises(baseline.BaselineError, match="more than one run"):
            baseline.locate_run(runs_root)
        baseline.unstage(eval_runs, baseline_id)
        assert not (eval_runs / baseline_id).exists()
        assert baseline.locate_run(runs_root) == current

    def test_unstage_of_an_absent_copy_is_a_noop(self, tmp_path: Path) -> None:
        baseline.unstage(tmp_path, "public-v1-100-1")
