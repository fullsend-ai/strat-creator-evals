"""Tests for the pseudonymization boundary.

This is the last thing that runs before an internal identifier would become a
public PR comment, so the tests lean on the leak cases rather than the happy
path.
"""

from __future__ import annotations

from strat_creator_eval.anonymize import (
    CASE_ID_RE,
    REDACTED,
    anonymize,
    build_case_map,
    render_case_map,
)

_CASES = (
    "RHAIRFE-127-consolidate-widget-telemetry",
    "RHAIRFE-1056-enable-tenant-scoped-quotas",
    "RHAIRFE-2675-retire-legacy-scheduler-shim",
)


def _dataset(tmp_path, cases=_CASES):
    root = tmp_path / "cases"
    for case in cases:
        (root / case).mkdir(parents=True)
    return root


class TestBuildCaseMap:
    def test_numbers_cases_in_sorted_order(self, tmp_path):
        mapping = build_case_map(_dataset(tmp_path))
        assert mapping["RHAIRFE-1056-enable-tenant-scoped-quotas"] == "case-01"
        assert mapping["RHAIRFE-127-consolidate-widget-telemetry"] == "case-02"
        assert mapping["RHAIRFE-2675-retire-legacy-scheduler-shim"] == "case-03"

    def test_maps_the_bare_key_to_the_same_pseudonym(self, tmp_path):
        """The summary is asked for bare keys, but the case dirs carry slugs —
        both forms have to land on the same label."""
        mapping = build_case_map(_dataset(tmp_path))
        assert mapping["RHAIRFE-127"] == mapping["RHAIRFE-127-consolidate-widget-telemetry"]

    def test_pads_to_the_case_count(self, tmp_path):
        cases = [f"RHAIRFE-{1000 + i}-case" for i in range(12)]
        mapping = build_case_map(_dataset(tmp_path, cases))
        assert mapping["RHAIRFE-1000-case"] == "case-01"
        assert mapping["RHAIRFE-1011-case"] == "case-12"

    def test_empty_when_dataset_absent(self, tmp_path):
        """The unbuilt-dataset case is expected, not exceptional — everything
        then falls through to redaction rather than passing through."""
        assert build_case_map(tmp_path / "nope") == {}

    def test_ignores_stray_files(self, tmp_path):
        root = _dataset(tmp_path)
        (root / "README.md").write_text("x")
        assert "README.md" not in build_case_map(root)

    def test_is_stable_across_runs(self, tmp_path):
        assert build_case_map(_dataset(tmp_path)) == build_case_map(_dataset(tmp_path / "b"))


class TestAnonymize:
    def test_replaces_the_full_identifier_including_the_slug(self, tmp_path):
        """The slug is a slugified RFE title — publishing it is the leak."""
        mapping = build_case_map(_dataset(tmp_path))
        out, unmapped = anonymize("| RHAIRFE-127-consolidate-widget-telemetry | 2 |", mapping)
        assert out == "| case-02 | 2 |"
        assert "telemetry" not in out
        assert unmapped == 0

    def test_replaces_a_bare_key(self, tmp_path):
        mapping = build_case_map(_dataset(tmp_path))
        out, _ = anonymize("Case RHAIRFE-2675 scored 5/8.", mapping)
        assert out == "Case case-03 scored 5/8."

    def test_redacts_an_identifier_absent_from_the_dataset(self, tmp_path):
        """A hallucinated or out-of-tree key must not pass through just because
        the mapping does not know it."""
        out, unmapped = anonymize(
            "RHAIRFE-9999-invented-thing regressed.", build_case_map(_dataset(tmp_path))
        )
        assert out == f"{REDACTED} regressed."
        assert unmapped == 1

    def test_redacts_everything_when_the_map_is_empty(self, tmp_path):
        out, unmapped = anonymize("RHAIRFE-127-consolidate-widget-telemetry", {})
        assert out == REDACTED
        assert unmapped == 1

    def test_catches_strat_keys_too(self, tmp_path):
        out, unmapped = anonymize("Attached to RHAISTRAT-400.", {})
        assert "RHAISTRAT-400" not in out
        assert unmapped == 1

    def test_does_not_swallow_following_prose(self, tmp_path):
        mapping = build_case_map(_dataset(tmp_path))
        out, _ = anonymize("RHAIRFE-2675 and the rest passed", mapping)
        assert out == "case-03 and the rest passed"

    def test_leaves_unrelated_text_alone(self, tmp_path):
        mapping = build_case_map(_dataset(tmp_path))
        body = "## Evaluation Summary\n\n| Judge | Result |\n| feasibility | 1.71 |\n"
        out, unmapped = anonymize(body, mapping)
        assert out == body
        assert unmapped == 0

    def test_scrubs_a_whole_summary(self, tmp_path):
        mapping = build_case_map(_dataset(tmp_path))
        body = "\n".join(f"| {case} | 2 | 1 | 2 | 2 | 7/8 |" for case in _CASES)
        out, unmapped = anonymize(body, mapping)
        assert unmapped == 0
        assert not CASE_ID_RE.search(out)
        for pseudonym in ("case-01", "case-02", "case-03"):
            assert pseudonym in out


class TestRenderCaseMap:
    def test_lists_pseudonym_and_case(self, tmp_path):
        rendered = render_case_map(build_case_map(_dataset(tmp_path)))
        assert "| case-01 | RHAIRFE-1056-enable-tenant-scoped-quotas |" in rendered

    def test_omits_the_bare_key_aliases(self, tmp_path):
        """They alias rows that are already present; listing them would imply
        six cases where there are three."""
        rendered = render_case_map(build_case_map(_dataset(tmp_path)))
        assert rendered.count("| case-01 |") == 1

    def test_sorted_by_pseudonym(self, tmp_path):
        rendered = render_case_map(build_case_map(_dataset(tmp_path)))
        assert rendered.index("case-01") < rendered.index("case-02") < rendered.index("case-03")

    def test_empty_map_still_renders_a_header(self):
        assert "Pseudonym" in render_case_map({})
