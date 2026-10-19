"""Tests for splitting cases across sandboxes and merging the results back."""

import json

import pytest

from strat_creator_eval.shard import (
    load_run_result,
    merge_case_dirs,
    merge_run_results,
    plan_shards,
    reject_symlinks,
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
        # A MAPPING of case_id -> record, matching execute.py's `case_results`
        # and score.py's `meta["per_case"].get(case_id)`. This shape is the
        # contract; getting it wrong makes every judge lookup fail.
        "per_case": {"a": {"exit_code": 0}},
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

    def test_per_case_unions_and_num_cases_is_recounted(self):
        merged = merge_run_results(
            [
                self.BASE,
                self._other(per_case={"b": {"exit_code": 0}, "c": {"exit_code": 1}}, num_cases=99),
            ]
        )
        assert sorted(merged["per_case"]) == ["a", "b", "c"]
        assert merged["num_cases"] == 3

    def test_per_case_stays_a_mapping_score_py_can_index(self):
        """The regression that errored all 24 judges: score.py does
        `meta["per_case"].get(case_id)`, so a list here raises
        'list' object has no attribute 'get' for every case."""
        merged = merge_run_results([self.BASE, self._other(per_case={"b": {"exit_code": 2}})])

        assert isinstance(merged["per_case"], dict)
        assert merged["per_case"].get("b") == {"exit_code": 2}
        assert merged["per_case"].get("missing", {}) == {}

    def test_per_case_records_survive_intact(self):
        """The per-case metrics score.py reads back — exit_code, duration_s,
        cost_usd, token_usage — must come through unchanged."""
        record = {"exit_code": 0, "duration_s": 12.5, "cost_usd": 1.25, "num_turns": 7}
        merged = merge_run_results([self._other(per_case={"z": record})])

        assert merged["per_case"]["z"] == record

    def test_a_shard_with_a_malformed_per_case_is_skipped(self):
        """Defensive against exactly the bug that caused this: a non-mapping
        must not silently become the merged value."""
        merged = merge_run_results([self.BASE, self._other(per_case=["not", "a", "mapping"])])

        assert merged["per_case"] == {"a": {"exit_code": 0}}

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
        merged = merge_run_results([{"per_case": {"a": {}}}])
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


class TestPlanShards:
    """The single place the sandbox count is decided, so the awkward cases are
    decided once rather than at each call site."""

    def test_caps_at_one_case_per_sandbox(self):
        """More shards than cases must not provision idle sandboxes — each one
        costs disk and a create under vfs."""
        groups = plan_shards(["a", "b", "c"], 12)
        assert groups == [["a"], ["b"], ["c"]]

    def test_quick_mode_lands_on_the_cap(self):
        """Quick mode is one case, so --quick --shards 12 is one sandbox. No
        special case needed anywhere else."""
        assert plan_shards(["only-case"], 12) == [["only-case"]]

    def test_full_split_when_cases_exceed_shards(self):
        groups = plan_shards([f"c{i}" for i in range(24)], 12)
        assert len(groups) == 12
        assert all(len(g) == 2 for g in groups)
        assert sorted(c for g in groups for c in g) == sorted(f"c{i}" for i in range(24))

    def test_none_means_every_case_and_stays_one_sandbox(self):
        """None is the harness's own "all cases" default — the names were never
        enumerated, so there is nothing here to split."""
        assert plan_shards(None, 12) == [None]

    def test_empty_list_is_also_one_sandbox(self):
        """And never an empty plan: the caller indexes [0] for the primary."""
        assert plan_shards([], 12) == [None]

    def test_single_shard_keeps_the_whole_list(self):
        assert plan_shards(["a", "b"], 1) == [["a", "b"]]

    def test_single_shard_with_none(self):
        assert plan_shards(None, 1) == [None]

    def test_never_returns_an_empty_plan(self):
        """width 0 would leave sandboxes[0] with nothing to index."""
        for cases in (None, [], ["a"], ["a", "b"]):
            for shards in (1, 2, 12):
                assert len(plan_shards(cases, shards)) >= 1

    def test_rejects_zero_shards(self):
        with pytest.raises(ValueError, match="shards must be"):
            plan_shards(["a"], 0)


class TestMergeRefusesAgentPlantedLinks:
    """The merge runs host-side over a tree the in-sandbox agent controls.

    shutil.copytree's default symlinks=False resolves a link against the HOST
    filesystem, and the merged tree is then published as a job artifact and
    uploaded back into a sandbox that has network egress. An absolute link is
    enough, so moving a secret elsewhere on the host is not a mitigation — the
    dereference itself has to go.
    """

    def _shard_with(self, tmp_path, link_name, target):
        shard = tmp_path / "shard-0"
        case = shard / "cases" / "case-1"
        case.mkdir(parents=True)
        (case / "result.json").write_text("{}")
        (case / link_name).symlink_to(target)
        return shard

    def test_absolute_link_to_a_secret_is_refused_not_followed(self, tmp_path):
        secret = tmp_path / "elsewhere" / "private-key.pem"
        secret.parent.mkdir()
        secret.write_text("SIGNING KEY")

        shard = self._shard_with(tmp_path, "notes.md", secret)
        out = tmp_path / "out"

        with pytest.raises(ValueError, match="symlink"):
            merge_case_dirs([shard], out)

        # The decisive assertion: the bytes never reached the merged tree.
        assert not (out / "cases" / "case-1" / "notes.md").exists()
        assert "SIGNING KEY" not in "".join(f.read_text() for f in out.rglob("*") if f.is_file())

    def test_nested_link_is_caught_too(self, tmp_path):
        secret = tmp_path / "secret.txt"
        secret.write_text("SIGNING KEY")
        shard = tmp_path / "shard-0"
        nested = shard / "cases" / "case-1" / "artifacts" / "deep"
        nested.mkdir(parents=True)
        (nested / "leak").symlink_to(secret)

        with pytest.raises(ValueError, match="symlink"):
            merge_case_dirs([shard], tmp_path / "out")

    def test_dangling_link_is_refused_rather_than_crashing_obscurely(self, tmp_path):
        """Pre-hardening this raised shutil.Error from deep inside copytree.

        Same refusal either way, but the message now names the case and the
        link instead of surfacing a FileNotFoundError nobody can act on.
        """
        shard = self._shard_with(tmp_path, "notes.md", tmp_path / "does-not-exist")
        with pytest.raises(ValueError, match="symlink"):
            merge_case_dirs([shard], tmp_path / "out")

    def test_ordinary_output_still_merges(self, tmp_path):
        shard = tmp_path / "shard-0"
        case = shard / "cases" / "case-1"
        (case / "artifacts").mkdir(parents=True)
        (case / "result.json").write_text("{}")
        (case / "artifacts" / "out.md").write_text("fine")

        assert merge_case_dirs([shard], tmp_path / "out") == ["case-1"]
        assert (
            tmp_path / "out" / "cases" / "case-1" / "artifacts" / "out.md"
        ).read_text() == "fine"

    def test_reject_symlinks_passes_a_clean_tree(self, tmp_path):
        case = tmp_path / "case-1"
        (case / "sub").mkdir(parents=True)
        (case / "sub" / "a.txt").write_text("x")
        reject_symlinks(case)  # must not raise


class TestMergeRefusesLinkedRoots:
    """The root of a tree is the variant a per-entry walk cannot see.

    Three separate mechanisms all follow a root link, so the first version of
    this guard — which only looked *inside* each case directory — let the whole
    attack through with a different link shape:

      * ``Path.is_dir()`` follows links, so a symlinked ``cases/<id>`` passes
        the directory filter that selects cases.
      * ``Path.rglob`` never yields the root it was called on, and walks through
        it, so the guard saw only the target's own regular files.
      * ``shutil.copytree`` resolves its *source* root unconditionally;
        ``symlinks=True`` governs only links met during the walk.
    """

    SECRET = "SIGNING KEY"

    def _secret(self, tmp_path):
        d = tmp_path / "host-only"
        d.mkdir()
        (d / "private-key.pem").write_text(self.SECRET)
        return d

    def _assert_no_leak(self, out):
        leaked = [
            f for f in out.rglob("*") if f.is_file() and self.SECRET in f.read_text(errors="ignore")
        ]
        assert not leaked, f"secret reached the merged tree at {leaked}"

    def test_symlinked_case_directory_is_refused(self, tmp_path):
        secret = self._secret(tmp_path)
        shard = tmp_path / "shard-0"
        (shard / "cases").mkdir(parents=True)
        (shard / "cases" / "exfil").symlink_to(secret)
        out = tmp_path / "out"

        with pytest.raises(ValueError, match="symlink"):
            merge_case_dirs([shard], out)
        self._assert_no_leak(out)

    def test_symlinked_cases_directory_is_refused(self, tmp_path):
        secret = self._secret(tmp_path)
        shard = tmp_path / "shard-0"
        shard.mkdir()
        (shard / "cases").symlink_to(secret)
        out = tmp_path / "out"

        with pytest.raises(ValueError, match="symlink"):
            merge_case_dirs([shard], out)
        self._assert_no_leak(out)

    def test_reject_symlinks_catches_its_own_root(self, tmp_path):
        secret = self._secret(tmp_path)
        link = tmp_path / "run-dir"
        link.symlink_to(secret)

        with pytest.raises(ValueError, match="itself a symlink"):
            reject_symlinks(link)

    def test_reject_symlinks_catches_a_linked_run_result(self, tmp_path):
        """load_run_result reads through is_file()/read_text().

        Gating the whole shard tree is what covers this; a per-case check never
        looks at run_result.json, so any host file that parses as JSON could be
        republished into the merged run_result.
        """
        host_json = tmp_path / "host.json"
        host_json.write_text('{"stolen": true}')
        run = tmp_path / "run"
        (run / "cases").mkdir(parents=True)
        (run / "run_result.json").symlink_to(host_json)

        with pytest.raises(ValueError, match="run_result.json"):
            reject_symlinks(run)

    def test_reject_symlinks_does_not_descend_into_a_linked_directory(self, tmp_path):
        """It must report the link, not walk the target looking for one.

        Walking through would be both pointless and a way to be fed an enormous
        tree; os.walk's followlinks=False default is doing the work here.
        """
        outside = tmp_path / "outside"
        (outside / "deep").mkdir(parents=True)
        (outside / "deep" / "f.txt").write_text("x")
        run = tmp_path / "run"
        run.mkdir()
        (run / "link").symlink_to(outside)

        with pytest.raises(ValueError, match=r"link under 'run' is a symlink"):
            reject_symlinks(run)

    def test_a_clean_shard_tree_passes(self, tmp_path):
        run = tmp_path / "run"
        (run / "cases" / "case-1").mkdir(parents=True)
        (run / "run_result.json").write_text("{}")
        (run / "cases" / "case-1" / "r.json").write_text("{}")
        reject_symlinks(run)  # must not raise
