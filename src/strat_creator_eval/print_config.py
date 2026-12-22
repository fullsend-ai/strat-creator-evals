"""Echo the run's configuration to the job log before anything else happens.

Every variable that shapes a run arrives as an environment variable — from the
"Run pipeline" form, from the GitHub Actions trigger, or from a project CI/CD
variable — and until this existed nothing in the log said which values a given
run actually took. A run that evaluated the wrong config, the wrong PR or the
wrong dataset source looked exactly like one that did not. Stdlib-only, like
the ``echo``s it replaces.

Ported from rfe-creator-eval, which modelled it on ``print_config`` in
agent-eval-harness-model-compare.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping

# STRAT_DATA_REPO is meant to be a plain URL, with the credential supplied
# separately as STRAT_DATA_TOKEN (which is never echoed). GitLab cannot mask a
# value containing "/", so a URL that someone pasted a token into would print
# in full — redact userinfo here rather than trust the convention.
_USERINFO_RE = re.compile(r"(?<=://)[^/@\s]+@")

# (label, env var, default-when-blank). Order matches the .gitlab-ci.yml
# variables block, so the log reads like the form the values were typed into.
_FIELDS: tuple[tuple[str, str, str], ...] = (
    ("EVAL_CONFIG", "EVAL_CONFIG", "eval/strat-refine.yaml"),
    # A value replaces all three roles (skill, subagent, judge), so this one
    # line says what the whole run ran on. CI defaults it to claude-opus-4-6;
    # no literal default here, because "<from strat-refine.yaml>" is then a real
    # signal that someone blanked it and the 404-ing judge pin is back in play.
    ("MODEL", "MODEL", "<from strat-refine.yaml>"),
    ("GITHUB_PR_NUMBER", "GITHUB_PR_NUMBER", "<none>"),
    # No literal default here even though the form supplies one: a blank repo
    # makes before_script's PR lookup build a broken URL, so it is a gap to
    # report rather than a value to fill in.
    ("GITHUB_REPO", "GITHUB_REPO", "<unset>"),
    # Blank on a manual run until before_script resolves it from the PR number,
    # which happens before the runner starts, so a blank here is a real gap.
    ("GITHUB_HEAD_REF", "GITHUB_HEAD_REF", "<unset>"),
    ("GITHUB_SHA", "GITHUB_SHA", "<unset>"),
    # The dataset is git-ignored in strat-creator (it holds internal RFE and
    # strategy content), so unlike rfe-creator every run has to build it. A
    # blank here means the job is about to fail in before_script; echo it so
    # the reason is in the log above the failure rather than inferred from it.
    ("STRAT_DATA_REPO", "STRAT_DATA_REPO", "<unset>"),
    ("STRAT_DATA_SUBDIR", "STRAT_DATA_SUBDIR", "RHAISTRAT"),
    # Blank builds the default type's cases. It has to agree with EVAL_CONFIG
    # and STRAT_DATA_SUBDIR, so the three print next to each other.
    ("STRAT_TYPE", "STRAT_TYPE", "<default: rfe-strategy>"),
    # Which harness a run used is otherwise unrecoverable from the log: main
    # moves, so two runs of the same pipeline can score on different judge
    # code. These two say whether the run was pinned and to what.
    ("HARNESS_REPO", "HARNESS_REPO", "fullsend-ai/agent-eval-harness"),
    ("HARNESS_REF", "HARNESS_REF", "<default branch>"),
    ("QUICK_MODE", "QUICK_MODE", "false"),
    # The runner is installed from the checkout, so these say which runner code
    # ran — it cannot disagree with the pipeline it belongs to.
    ("CI_COMMIT_REF_NAME", "CI_COMMIT_REF_NAME", "<local>"),
    ("CI_COMMIT_SHA", "CI_COMMIT_SHA", "<local>"),
    ("CI_PIPELINE_SOURCE", "CI_PIPELINE_SOURCE", "<local>"),
    ("CI_JOB_URL", "CI_JOB_URL", "<local>"),
)


def render_config(env: Mapping[str, str]) -> str:
    """Render the run-configuration block from an env mapping.

    An unset *or* empty value takes the field's default: GitLab sends a
    declared-but-blank form variable as ``""``, so the two cases are the same
    thing to a reader and must render the same way.
    """
    label_w = max(len(label) for label, _, _ in _FIELDS)
    lines = ["=== Run Configuration ==="]
    for label, var, default in _FIELDS:
        value = _USERINFO_RE.sub("<redacted>@", env.get(var, "") or default)
        lines.append(f"{label + ':':<{label_w + 1}} {value}")
    lines.append("=========================")
    return "\n".join(lines)


def print_config() -> None:
    """Print the run-configuration block to the job log."""
    print(render_config(os.environ), flush=True)
