"""Tests for the run-configuration block echoed at the top of every job."""

from __future__ import annotations

from strat_creator_eval.print_config import render_config


class TestRenderConfig:
    def test_lists_every_field(self):
        out = render_config({})
        for label in ("EVAL_CONFIG", "MODEL", "GITHUB_PR_NUMBER", "STRAT_DATA_REPO", "QUICK_MODE"):
            assert f"{label}:" in out

    def test_says_when_the_models_came_from_the_config(self):
        """A blank MODEL is the normal case — every role keeps strat-refine.yaml's
        pin — so it must not read as a missing value."""
        assert "<from strat-refine.yaml>" in render_config({})

    def test_uses_defaults_for_unset_values(self):
        out = render_config({})
        assert "EVAL_CONFIG:" in out
        assert "eval/strat-refine.yaml" in out
        assert "STRAT_DATA_SUBDIR" in out
        assert "RHAISTRAT" in out

    def test_names_the_work_type_whose_cases_were_built(self):
        assert "<default: rfe-strategy>" in render_config({})
        out = render_config({"STRAT_TYPE": "initiative-strategy"})
        assert "initiative-strategy" in out.split("STRAT_TYPE:")[1].splitlines()[0]

    def test_treats_a_blank_form_value_as_unset(self):
        """GitLab sends a declared-but-blank form variable as "", which is the
        same thing to a reader as never having been set."""
        assert "<unset>" in render_config({"STRAT_DATA_REPO": ""})

    def test_echoes_a_supplied_value(self):
        out = render_config({"GITHUB_PR_NUMBER": "42"})
        assert "42" in out
        assert "<none>" not in out.split("GITHUB_PR_NUMBER:")[1].splitlines()[0]

    def test_names_the_harness_the_run_scored_with(self):
        """main moves, so two runs of the same pipeline can score on different
        judge code unless HARNESS_REF pinned it."""
        out = render_config({"HARNESS_REF": "judge-score-range"})
        assert "judge-score-range" in out
        assert "fullsend-ai/agent-eval-harness" in out

    def test_redacts_a_token_pasted_into_the_repo_url(self):
        """GitLab cannot mask a value containing "/", so a URL with embedded
        credentials would otherwise print in full."""
        out = render_config(
            {"STRAT_DATA_REPO": "https://oauth2:glpat-secret@gitlab.com/x/strat-pipeline-data.git"}
        )
        assert "glpat-secret" not in out
        assert "<redacted>@gitlab.com/x/strat-pipeline-data.git" in out

    def test_leaves_a_clean_url_alone(self):
        out = render_config({"STRAT_DATA_REPO": "https://gitlab.com/x/strat-pipeline-data.git"})
        assert "https://gitlab.com/x/strat-pipeline-data.git" in out

    def test_never_echoes_the_token_itself(self):
        assert "glpat-secret" not in render_config({"STRAT_DATA_TOKEN": "glpat-secret"})

    def test_never_echoes_github_app_credentials(self):
        assert "12345" not in render_config({"GITHUB_APP_ID": "12345"})
