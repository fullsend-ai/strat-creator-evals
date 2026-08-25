"""Tests for splitting cases across sandboxes and merging the results back."""

import json

import pytest

from strat_creator_eval.shard import (
    load_run_result,
    merge_case_dirs,
    merge_run_results,
    split_cases,
)


def _write_case(run_dir, case_id, content="score: 4\n"):
    case = run_dir / "cases" / case_id
    case.mkdir(parents=True)
    (case / "judge.yaml").write_text(content)
    return case


def _write_run_result(run_dir, payload):
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "run_result.json").write_text(json.dumps(payload))


class TestSplitCases:
    def test_deals_round_robin(self):
        """Not contiguous slices: cases are sorted by ticket key, so any
        ordering-correlated cost would land entirely on one shard."""
        assert split_cases(["a", "b", "c", "d", "e"], 2) == [["a", "c", "e"], ["b", "d"]]

    def test_every_case_lands_exactly_once(self):
        cases = [f"case-{i:02d}" for i in range(24)]
        groups = split_cases(cases, 8)
        assert sorted(c for g in groups for c in g) == cases
        assert len(groups) == 8

    def test_never_returns_an_empty_group(self):
        """A sandbox with nothing to do is provisioning cost for no work."""
        groups = split_cases(["only"], 8)
        assert groups == [["only"]]

    def test_single_shard_is_the_whole_list(self):
        assert split_cases(["a", "b"], 1) == [["a", "b"]]

    def test_no_cases(self):
        assert split_cases([], 4) == []

    def test_rejects_zero_shards(self):
        with pytest.raises(ValueError, match="shards must be"):
            split_cases(["a"], 0)


class TestMergeCaseDirs:
    def test_unions_disjoint_shards(self, tmp_path):
        a, b = tmp_path / "a", tmp_path / "b"
        _write_case(a, "case-1")
        _write_case(b, "case-2")

        merged = merge_case_dirs([a, b], tmp_path / "out")

        assert merged == ["case-1", "case-2"]
        assert (tmp_path / "out" / "cases" / "case-1" / "judge.yaml").is_file()
        assert (tmp_path / "out" / "cases" / "case-2" / "judge.yaml").is_file()

    def test_preserves_case_contents(self, tmp_path):
        a = tmp_path / "a"
        _write_case(a, "case-1", content="score: 5\n")

        merge_case_dirs([a], tmp_path / "out")

        assert (tmp_path / "out" / "cases" / "case-1" / "judge.yaml").read_text() == "score: 5\n"

    def test_a_shard_with_no_cases_dir_is_skipped(self, tmp_path):
        """A shard whose execute.py died leaves no cases/ — that is reported by
        the caller, not a reason to abort the merge of the shards that worked."""
        a, empty = tmp_path / "a", tmp_path / "empty"
        _write_case(a, "case-1")
        empty.mkdir()

        assert merge_case_dirs([a, empty], tmp_path / "out") == ["case-1"]

    def test_duplicate_case_raises(self, tmp_path):
        """Two shards claiming one case means the split is broken; silently
        letting one win would hide it behind a plausible-looking score."""
        a, b = tmp_path / "a", tmp_path / "b"
        _write_case(a, "case-1")
        _write_case(b, "case-1")

        with pytest.raises(ValueError, match="more than one shard"):
            merge_case_dirs([a, b], tmp_path / "out")


class TestMergeRunResults:
    BASE = {
        "duration_s": 100.0,
        "wall_clock_s": 120.0,
        "cost_usd": 3.0,
        "num_turns": 10,
        "num_cases": 1,
        "per_case": [{"case_id": "a"}],
        "model": "claude-opus-4-6",
        "token_usage": {"input": 100, "output": 50},
        "exit_code": 0,
    }

    def _other(self, **overrides):
        merged = dict(self.BASE)
        merged.update(overrides)
        return merged

    def test_costs_and_durations_add_up(self):
        merged = merge_run_results([self.BASE, self._other(cost_usd=2.0, duration_s=50.0)])
        assert merged["cost_usd"] == 5.0
        assert merged["duration_s"] == 150.0

    def test_wall_clock_is_the_max_not_the_sum(self):
        """Shards ran concurrently. Summing would report the serial time the
        sharding exists to remove, and make every later comparison wrong."""
        merged = merge_run_results([self.BASE, self._other(wall_clock_s=300.0)])
        assert merged["wall_clock_s"] == 300.0

    def test_per_case_concatenates_and_num_cases_is_recounted(self):
        merged = merge_run_results(
            [self.BASE, self._other(per_case=[{"case_id": "b"}, {"case_id": "c"}], num_cases=99)]
        )
        assert [c["case_id"] for c in merged["per_case"]] == ["a", "b", "c"]
        assert merged["num_cases"] == 3

    def test_token_usage_sums_per_key(self):
        merged = merge_run_results([self.BASE, self._other(token_usage={"input": 5, "cache": 7})])
        assert merged["token_usage"] == {"input": 105, "output": 50, "cache": 7}

    def test_per_model_usage_sums_per_model(self):
        merged = merge_run_results(
            [
                self._other(per_model_usage={"opus": {"input": 10}}),
                self._other(per_model_usage={"opus": {"input": 5}, "sonnet": {"input": 1}}),
            ]
        )
        assert merged["per_model_usage"] == {"opus": {"input": 15}, "sonnet": {"input": 1}}

    def test_worst_exit_code_wins(self):
        """One shard failing has to fail the run, or sharding launders
        failures into green."""
        merged = merge_run_results([self.BASE, self._other(exit_code=2)])
        assert merged["exit_code"] == 2

    def test_records_the_shard_count(self):
        assert merge_run_results([self.BASE, self._other()])["shards"] == 2

    def test_scalar_fields_survive(self):
        assert merge_run_results([self.BASE])["model"] == "claude-opus-4-6"

    def test_empty_shards_are_ignored(self):
        """A shard that wrote no run_result.json must not zero the totals."""
        merged = merge_run_results([self.BASE, {}])
        assert merged["cost_usd"] == 3.0
        assert merged["shards"] == 1

    def test_nothing_at_all(self):
        assert merge_run_results([]) == {}

    def test_missing_numeric_field_does_not_crash(self):
        merged = merge_run_results([{"per_case": [{"case_id": "a"}]}])
        assert merged["cost_usd"] is None
        assert merged["num_cases"] == 1


class TestLoadRunResult:
    def test_reads_the_payload(self, tmp_path):
        _write_run_result(tmp_path, {"cost_usd": 1.5})
        assert load_run_result(tmp_path) == {"cost_usd": 1.5}

    def test_absent_file(self, tmp_path):
        assert load_run_result(tmp_path) == {}

    def test_corrupt_json_is_not_fatal(self, tmp_path):
        """A truncated file from a killed shard must not take the merge with it."""
        tmp_path.mkdir(parents=True, exist_ok=True)
        (tmp_path / "run_result.json").write_text("{not json")
        assert load_run_result(tmp_path) == {}
