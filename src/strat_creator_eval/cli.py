"""CLI entry point for strat-creator-eval."""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone

from strat_creator_eval.print_config import print_config

_DEFAULT_CONFIG = "eval/strat-refine.yaml"
_DEFAULT_MODEL = "claude-opus-4-6"

# One case, not two. A strat case is two opus steps (refine forks a subagent,
# review forks a scorer plus four prose reviewers) *plus* a grounded agent
# judge at samples: 3, so a single case already costs more than the two-case
# quick mode on rfe-creator.
_QUICK_CASE_COUNT = 1


def _list_cases(workdir: str, config: str = _DEFAULT_CONFIG) -> list[str]:
    """Return every case directory name in the eval dataset, sorted.

    ``dataset.path`` resolves against the directory holding the eval config,
    not the repo root (agent_eval.config.EvalConfig.resolve_path). strat-creator
    keeps its config at ``eval/strat-refine.yaml`` with ``path: dataset/cases``, so
    joining against the workdir would look in the wrong place and silently
    return no cases — which reads as "quick mode found nothing" and runs the
    full 24-case set.
    """
    import yaml

    eval_yaml = os.path.join(workdir, config)
    if not os.path.isfile(eval_yaml):
        return []
    with open(eval_yaml) as f:
        parsed = yaml.safe_load(f) or {}
    dataset_path = (parsed.get("dataset") or {}).get("path", "dataset/cases")
    cases_dir = os.path.join(os.path.dirname(eval_yaml), dataset_path)
    if not os.path.isdir(cases_dir):
        return []
    return sorted(d for d in os.listdir(cases_dir) if os.path.isdir(os.path.join(cases_dir, d)))


def _discover_quick_cases(workdir: str, count: int, config: str = _DEFAULT_CONFIG) -> list[str]:
    """Return the first N case directory names from the eval dataset."""
    return _list_cases(workdir, config)[:count]


def _normalize_aipcc_env() -> None:
    """Normalize AIPCC CI/CD group-level variables for the OpenShell backend.

    Promote the configured AIPCC key and project together under every canonical
    name used by agentic-ci and the Vertex client. GitLab project/group variables
    outrank YAML aliases, so doing this at runtime prevents a higher-precedence
    key from being paired with the AIPCC project.
    """
    sa_key = os.environ.get("AIPCC_CICD_GCP_SERVICE_ACCOUNT_KEY", "")
    if sa_key and os.path.isfile(sa_key):
        import shutil

        os.environ["GCP_SERVICE_ACCOUNT_KEY"] = sa_key
        os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = sa_key
        os.environ.pop("GCLOUD_CREDENTIALS", None)
        adc_path = os.path.expanduser("~/.config/gcloud/application_default_credentials.json")
        os.makedirs(os.path.dirname(adc_path), exist_ok=True)
        shutil.copy2(sa_key, adc_path)

    project_id = os.environ.get("AIPCC_CICD_GCP_PROJECT_ID", "")
    if project_id:
        os.environ["GCP_PROJECT_ID"] = project_id
        os.environ["GOOGLE_CLOUD_PROJECT"] = project_id
        os.environ["ANTHROPIC_VERTEX_PROJECT_ID"] = project_id


def _model_short_name(model: str) -> str:
    """Extract a short name from a model ID for use in run IDs."""
    for prefix in ("claude-", "anthropic.claude-"):
        if model.startswith(prefix):
            model = model[len(prefix) :]
    return model.split("@")[0]


def _build_run_id(model: str) -> str:
    """Generate a default run ID from the date and model name."""
    date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return f"{date}-{_model_short_name(model)}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="strat-creator-eval",
        description="Run agent-eval-harness against a strat-creator PR via OpenShell",
    )
    parser.add_argument(
        "--workdir",
        default="workspace",
        help="Path to the cloned strat-creator workspace (default: workspace)",
    )
    parser.add_argument(
        "--model",
        default=None,
        help=f"Model to use (default: {_DEFAULT_MODEL})",
    )
    parser.add_argument(
        "--run-id",
        default=None,
        help="Run identifier (default: YYYY-MM-DD-<model-short>)",
    )
    parser.add_argument(
        "--shards",
        type=int,
        default=1,
        help=(
            "Number of OpenShell sandboxes to spread the cases across, each running "
            "its cases one at a time (default: 1, a single sandbox)"
        ),
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable verbose output")
    parser.add_argument("--image", default=None, help="Container image override")
    parser.add_argument(
        "--eval-config",
        default=_DEFAULT_CONFIG,
        help=f"Eval config file in the workspace (default: {_DEFAULT_CONFIG})",
    )
    parser.add_argument(
        "--quick",
        action="store_true",
        default=False,
        help=f"Quick mode: run only {_QUICK_CASE_COUNT} case (smoke test)",
    )
    args = parser.parse_args(argv)

    # Before the workdir check, not after: a run that dies on a missing
    # workspace still has to say what it was configured to evaluate.
    print_config()

    if not os.path.isdir(args.workdir):
        print(
            f"ERROR: workdir {args.workdir!r} does not exist. "
            "Clone the strat-creator PR branch there first.",
            file=sys.stderr,
        )
        return 1

    _normalize_aipcc_env()

    model = args.model or os.environ.get("CLAUDE_MODEL") or _DEFAULT_MODEL
    run_id = args.run_id or _build_run_id(model)

    config = args.eval_config
    cases = _discover_quick_cases(args.workdir, _QUICK_CASE_COUNT, config) if args.quick else None

    if args.shards < 1:
        print("ERROR: --shards must be at least 1", file=sys.stderr)
        return 1

    # Sharding needs the cases named, because the split happens here and each
    # sandbox is told its subset via workspace.py --cases. Without a shard the
    # list stays None, which the harness reads as "every case" — the existing
    # behaviour, left untouched.
    if args.shards > 1:
        if cases is None:
            cases = _list_cases(args.workdir, config)
        # Checked on the resolved list, not on `is None`, so quick mode is
        # covered too: quick discovery returns [] when the dataset is missing,
        # and an empty list reaches workspace.py as no --cases at all, i.e.
        # every case — a full 24-case run on one sandbox, from a command that
        # asked for twelve. That is a timeout dressed up as a smoke test.
        if not cases:
            print(
                "ERROR: --shards > 1 needs a built dataset to split, and none was "
                "found. Was the dataset built?",
                file=sys.stderr,
            )
            return 1
        # Report the width that will actually be used, not the one requested:
        # fewer cases than shards caps at one case per sandbox.
        print(
            f"  Sharding {len(cases)} cases across {min(args.shards, len(cases))} sandboxes",
            flush=True,
        )

    if args.quick:
        if cases:
            print(f"  Quick mode: {len(cases)} case ({', '.join(cases)})", flush=True)
        else:
            # Silence here would run the full 24-case set at full cost while
            # the log claimed quick mode.
            print(
                "  WARNING: quick mode found no cases — was the dataset built? "
                "Running the full set.",
                flush=True,
            )

    # No --effort override. rfe-creator's quick mode drops to low effort, but a
    # strat case is scored on strategy quality by a held-constant judge, so a
    # smoke test at reduced effort measures the wrong thing.
    from strat_creator_eval.runner import run_eval

    return run_eval(
        workdir=args.workdir,
        run_id=run_id,
        config=config,
        cases=cases,
        verbose=args.verbose,
        image=args.image,
        model=args.model,
        shards=args.shards,
    )


if __name__ == "__main__":
    sys.exit(main())
