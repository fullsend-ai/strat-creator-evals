"""Eval runner — calls harness scripts directly inside the OpenShell sandbox.

Instead of launching an outer Claude Code instance to orchestrate the eval
pipeline, this module calls the harness scripts (workspace.py, execute.py,
collect.py, score.py, report.py) directly inside the sandbox. Claude Code
is only used for the actual pipeline execution (via execute.py → claude --print).

Ported from rfe-creator-eval. The one structural difference: strat-creator's
eval is **multi-step** (``execution.steps``: refine then review) rather than a
single skill, so there is no ``skill`` field to name the run after — see
``_read_eval_name``.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

from agentic_ci.backends import create_backend
from agentic_ci.backends.openshell import provider, sandbox
from agentic_ci.harness import create_harness

# Read-only GitHub context passed into the sandbox so Claude can label results.
# GitHub App credentials are intentionally absent — they must never enter the sandbox.
_CI_ENV_VARS = [
    "GITHUB_PR_NUMBER",
    "GITHUB_REPO",
    "GITHUB_SHA",
    "GITHUB_HEAD_REF",
    "CI_JOB_NAME",
    "CI_JOB_URL",
]

_DEFAULT_IMAGE = "quay.io/aipcc/agentic-ci/claude-sandbox:latest"
_DEFAULT_MODEL = "claude-opus-4-6"
_DEFAULT_CONFIG = "eval/eval.yaml"
_ENV_SCRIPT = "/tmp/.agentic-ci-env.sh"


def _collect_extra_env(verbose: bool) -> dict[str, str]:
    """Collect CI context variables for the sandbox (no credentials)."""
    env: dict[str, str] = {}
    for var in _CI_ENV_VARS:
        val = os.environ.get(var, "")
        if val:
            env[var] = val
    env["VERBOSE"] = str(verbose).lower()
    if os.environ.get("CI"):
        env["CI"] = "true"
    return env


def _trust_workspace(path: str) -> None:
    """Mark a workspace as trusted so .claude/settings.json permissions apply.

    Merges with existing config — safe to call multiple times for different paths.
    Writes to both legacy (~/.claude.json) and current (~/.claude/.claude.json)
    locations.
    """
    py = (
        "import json,os,sys;"
        "p=sys.argv[1];"
        "[("
        "os.makedirs(os.path.dirname(f)or'.',exist_ok=True),"
        "c:=json.load(open(f))if os.path.exists(f)else{},"
        "c.setdefault('projects',{}).__setitem__(p,{'hasTrustDialogAccepted':True}),"
        "json.dump(c,open(f,'w'))"
        ")for f in['/sandbox/.claude.json','/sandbox/.claude/.claude.json']]"
    )
    sandbox.exec_cmd(["bash", "-c", f"python3 -c {shlex.quote(py)} {shlex.quote(path)}"])
    print(f"  Trusted workspace: {path}", flush=True)


def _read_eval_config(workdir: str, config: str = _DEFAULT_CONFIG) -> dict[str, Any]:
    """Read the eval config from the cloned strat-creator checkout."""
    eval_yaml = Path(workdir) / config
    if not eval_yaml.exists():
        return {}
    import yaml

    with open(eval_yaml) as f:
        return yaml.safe_load(f) or {}


_VALID_EVAL_NAME_RE = re.compile(r"^[A-Za-z0-9._-]+$")


def _read_eval_name(workdir: str, config: str = _DEFAULT_CONFIG) -> str:
    """Name the harness will file this run under, i.e. eval/runs/<name>/<run-id>.

    This mirrors ``EvalConfig.eval_name()`` in agent-eval-harness, because the
    output directory is computed *here* (passed to execute.py as --output) but
    recomputed *there* by score.py and report.py from --run-id and --config.
    The two must agree or scoring reads an empty directory.

    strat-creator has no ``skill``/``execution.skill`` — it is a multi-step
    eval — so this lands on the ``name`` field (``strat-creator-eval``). The
    skill and path branches are kept anyway so a future single-skill config, or
    a config that drops ``name``, still resolves the same way the harness does.
    """
    parsed = _read_eval_config(workdir, config)

    skill = (parsed.get("execution") or {}).get("skill") or parsed.get("skill")
    if skill:
        return str(skill)

    path = Path(config)
    name = parsed.get("name")
    # The harness ignores a name auto-defaulted from the filename.
    if name and name != path.stem:
        sanitized = str(name).lower().replace(" ", "-")
        sanitized = "".join(c for c in sanitized if c.isalnum() or c in "._-")
        if sanitized and _VALID_EVAL_NAME_RE.match(sanitized):
            return sanitized

    if path.name == "eval.yaml":
        # Nested: eval/<something>/eval.yaml → "<something>"; root eval.yaml → "eval".
        return path.parent.name if path.parent.parent.name == "eval" else "eval"
    return path.stem


def _read_thresholds(workdir: str, config: str = _DEFAULT_CONFIG) -> dict[str, Any]:
    """Read the judge thresholds the eval is actually scored against.

    Same file score.py enforces, so the reported thresholds cannot drift
    from the enforced ones. Without this the summary model is asked for a
    Threshold column it has no source for, and invents plausible values —
    on rfe-creator two consecutive runs reported 0.9 and then 1.0 for a judge
    configured at 0.85, and one of those inventions flipped a FAIL into a PASS.
    """
    return _read_eval_config(workdir, config).get("thresholds") or {}


def _format_thresholds(thresholds: dict[str, Any]) -> str:
    """Render thresholds as a single line (the prompt is newline-collapsed)."""
    parts = []
    for judge, spec in sorted(thresholds.items()):
        if not isinstance(spec, dict):
            continue
        for metric, value in sorted(spec.items()):
            parts.append(f"{judge} {metric}>={value}")
    return "; ".join(parts)


_REGRESSION_RE = re.compile(r"^\s*REGRESSIONS:\s*(\d+)", re.MULTILINE)


def _threshold_verdict(score_output: str) -> tuple[str | None, list[str]]:
    """Derive PASS/FAIL from score.py's own regression report.

    Returns (verdict, detail_lines). The verdict is None when score.py
    printed no REGRESSIONS line at all (crash, or no thresholds config),
    so the summary falls back to comparing values itself rather than
    asserting a verdict nobody computed.
    """
    if not score_output:
        return None, []
    match = _REGRESSION_RE.search(score_output)
    if not match:
        return None, []
    if int(match.group(1)) == 0:
        return "PASS", []
    details = [
        line.strip()
        for line in score_output.splitlines()
        if line.strip().startswith("[") and "->" in line
    ]
    return "FAIL", details


def _persist_verdict(workdir: str, verdict: str | None, details: list[str]) -> None:
    """Write the threshold verdict where post-github-results can find it.

    The verdict normally reaches the PR comment through the generated summary,
    so a summary step that dies takes the verdict with it and the fallback
    comment says nothing about thresholds — a FAIL disappears from the PR
    entirely. This file is the summary-independent copy.

    Ported from rfe-creator-eval, where the loss was observed rather than
    predicted: a full run hit the summary budget cap and its FAIL never
    reached the PR. This project has not been bitten yet only because it has
    not done a full run — its last one was a single case. The FAIL verdict
    itself is not hypothetical here; that run produced one.

    Best-effort: the comment must still post without it.
    """
    if not verdict:
        return
    results_dir = Path(workdir) / "eval-results"
    try:
        results_dir.mkdir(parents=True, exist_ok=True)
        (results_dir / "verdict.json").write_text(
            json.dumps({"verdict": verdict, "details": details})
        )
    except OSError as exc:
        print(f"WARNING: could not write verdict.json: {exc}", flush=True)


def _teardown(
    backend: Any,
    sandbox_workdir: str,
    workdir: str,
    verdict: str | None,
    verdict_details: list[str],
) -> None:
    """Bring the results home, stop the sandbox, and record the verdict anyway.

    The verdict write is nested in its own ``finally`` because both calls above
    it can raise: ``sandbox.download`` runs with ``check=True`` and
    ``backend.stop()`` propagates from ``sandbox.delete()``. Losing the verdict
    to a failed download is the same loss ``verdict.json`` exists to prevent,
    reached from the other end — the summary is gone either way, and the
    thresholds should still reach the PR.

    The write stays *after* the download rather than before it. The download
    lands in this same directory, so a file written first is a file it can
    replace.

    Extracted from ``run_eval`` so that guarantee is testable: ``run_eval``
    itself is a long chain of subprocess calls, and the behavior worth pinning
    here is three lines of ordering.
    """
    try:
        print("--- Downloading results ---", flush=True)
        sandbox.download(sandbox_workdir, workdir)
        backend.stop()
    finally:
        _persist_verdict(workdir, verdict, verdict_details)


def _warn_if_no_summary(sandbox_workdir: str) -> None:
    """Say so when the summary step produced nothing.

    The step runs with ``check=False`` on purpose — a missing summary is not
    worth reddening a finished eval — but that also means a failure leaves no
    trace beyond whatever Claude Code printed.

    This matters more here than in rfe-creator-eval. strat-creator git-ignores
    ``eval/dataset/cases``; the dataset is materialized per run from
    ``STRAT_DATA_REPO``, so the size of a full run is a property of whichever
    data repo the form points at. No fixed budget is right for every dataset,
    and this is what makes a wrong one visible instead of silent.

    The check is for the artifact rather than the exit code, because the exit
    code only covers the ways Claude Code knows it failed. A step that exits 0
    having written nothing is the same problem to whoever reads the comment.
    """
    result = _sandbox_exec(sandbox_workdir, "test -s eval-results/summary.md", check=False)
    if result.returncode != 0:
        print(
            "WARNING: the summary step wrote no eval-results/summary.md — the PR "
            "comment will use the fallback. Check the step's output above for a "
            "budget abort or an API error.",
            flush=True,
        )


def _install_harness(workdir: str) -> None:
    """Install agent-eval-harness into .python-packages/ for sandbox use."""
    harness_dir = Path(workdir) / ".eval-harness"
    pkg_dir = Path(workdir) / ".python-packages"
    if not harness_dir.exists():
        print("WARNING: .eval-harness not found, skipping install", flush=True)
        return
    pkg_dir.mkdir(parents=True, exist_ok=True)
    print("  Installing agent-eval-harness...", flush=True)
    # uv, not bare pip: the openshell image ships uv but has no pip on PATH.
    # The CI before_script already installs anthropic[vertex] into this same
    # --target directory the same way.
    result = subprocess.run(
        ["uv", "pip", "install", "--target", str(pkg_dir), str(harness_dir)],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        # capture_output swallows the reason; surface it or this is undebuggable.
        print(result.stdout, flush=True)
        print(result.stderr, file=sys.stderr, flush=True)
        raise subprocess.CalledProcessError(result.returncode, result.args)


def _build_summary_prompt(
    eval_name: str,
    run_id: str,
    thresholds: dict[str, Any] | None = None,
    verdict: str | None = None,
    verdict_details: list[str] | None = None,
) -> str:
    """Build the prompt for claude --print to generate eval-results/summary.md."""
    output_dir = f"eval/runs/{eval_name}/{run_id}"
    summary_yaml = f"{output_dir}/summary.yaml"
    run_result = f"{output_dir}/run_result.json"
    out_file = "eval-results/summary.md"

    pr_number = os.environ.get("GITHUB_PR_NUMBER", "")
    branch = os.environ.get("GITHUB_HEAD_REF", "")

    pr_context = ""
    if pr_number:
        pr_context += f"PR: #{pr_number}"
        if branch:
            pr_context += f" ({branch})"

    # summary.yaml carries judge values but no thresholds, so the thresholds
    # are supplied here from the eval config and the verdict from score.py.
    # Anything left to the model to infer, it invents.
    rendered = _format_thresholds(thresholds or {})
    if rendered:
        threshold_block = (
            f"Configured thresholds, read from the eval config — this is the\n"
            f"COMPLETE list: {rendered}.\n"
            f"Use these values verbatim in the Threshold column. A judge that is\n"
            f"not in that list has no configured threshold: write an em dash for\n"
            f"its Threshold and a neutral marker for its Status. Never infer,\n"
            f"round, or invent a threshold, and never treat a judge as failing\n"
            f"for missing a threshold it does not have.\n"
        )
    else:
        threshold_block = (
            "No thresholds were supplied. Write an em dash in the Threshold\n"
            "column for every judge and do not invent values.\n"
        )

    if verdict:
        detail_text = ""
        if verdict_details:
            detail_text = " Breaches: " + "; ".join(verdict_details) + "."
        verdict_block = (
            f"The overall result is {verdict}. This verdict was computed by the\n"
            f"scoring harness against the thresholds above — state it as given\n"
            f"and do NOT recompute or override it.{detail_text}\n"
        )
    else:
        verdict_block = (
            "The harness reported no verdict. Determine PASS or FAIL yourself by\n"
            "comparing the judge values in summary.yaml against the thresholds\n"
            "above, and say in the conclusion that the verdict was derived here.\n"
        )

    # This file is posted as a comment on a PUBLIC GitHub repo, and unlike
    # rfe-creator's synthetic dataset every case here is a real internal RFE
    # with a real strategy written against it. Note that a case identifier is
    # NOT safe to publish: build_dataset.py forms it as rfe_key + a slug of the
    # RFE title, so it carries the title with it.
    #
    # This block asks for the bare ticket key so the anonymize module can map
    # it to a pseudonym, and so a slug never reaches the host in the first
    # place. It is the inner of two layers — anonymize.py is what enforces it.
    confidentiality_block = (
        "The summary is posted as a comment on a public GitHub repository, and\n"
        "the cases are real internal RFEs. Report ONLY numeric scores, judge\n"
        "verdicts, run metrics, and — to identify a case — its bare ticket key\n"
        "(for example RHAIRFE-1234) with the title slug that follows it in the\n"
        "case directory name REMOVED. Never write a case's title, in the case\n"
        "column or anywhere else. Do NOT quote or paraphrase any strategy\n"
        "content, RFE description, judge rationale or reviewer prose from the\n"
        "artifacts, and do not name customers, partners or individuals.\n"
        "A later step replaces each key with a pseudonym, so do not invent your\n"
        "own labels — use the keys as they appear in the artifacts.\n"
    )

    return (
        f"Read the eval run artifacts and write a markdown summary to {out_file}.\n"
        f"\n"
        f"Artifacts to read:\n"
        f"- {summary_yaml} — judge scores (aggregated and per-case) and run metrics\n"
        f"- {run_result} — execution results (exit code, duration, cost, tokens, model)\n"
        f"- {output_dir}/cases/ — per-case directories with judge scores\n"
        f"\n"
        f"Eval: {eval_name} (strat-creator pipeline: refine then review)\n"
        f"Run ID: {run_id}\n"
        f"{pr_context}\n"
        f"\n"
        f"{confidentiality_block}"
        f"\n"
        f"{threshold_block}"
        f"\n"
        f"{verdict_block}"
        f"\n"
        f"Write the summary in this format:\n"
        f"1. Header: # Evaluation Summary with PR number, eval name, model, run ID\n"
        f"2. Overall result: the PASS or FAIL stated above\n"
        f"3. Judge Results table: Judge | Type | Result | Threshold | Status\n"
        f"4. Execution Metrics table: cases, duration, cost, turns, cache hit rate\n"
        f"5. Per-Case Scores table: the case's bare ticket key (no title slug)\n"
        f"   and the four rubric dimensions (feasibility, testability, scope,\n"
        f"   architecture) plus pipeline_total\n"
        f"6. Brief conclusion (2-3 sentences)\n"
        f"\n"
        f"For the Execution Metrics table, copy cache hit rate and any other cost\n"
        f"figures from the run_metrics block of {summary_yaml} verbatim\n"
        f"(cache_hit_rate, cost_per_turn_usd, cost_per_mtok_usd,\n"
        f"output_tokens_per_turn). Do NOT recompute them from token counts. If\n"
        f"run_metrics is absent, cache hit rate is\n"
        f"cache_read / (input + cache_read + cache_create) — cache-creation tokens\n"
        f"belong in the denominator.\n"
        f"\n"
        f"If artifacts are missing, write what you can from available data.\n"
        f"Write ONLY the markdown file, nothing else."
    )


# These are already in the agentic-ci defaults, so they grant no new egress.
# They are still required: --binary is scoped to the --add-endpoint rules named
# in the same command, so these identify which rules python3 is added to.
_VERTEX_AI_ENDPOINTS = [
    "aiplatform.googleapis.com:443:read-write",
    "*.aiplatform.googleapis.com:443:read-write",
    "oauth2.googleapis.com:443:read-write",
]

_PYTHON_SYMLINK = "/usr/bin/python3"

# readlink resolves the symlink the supervisor actually matches. The glob is a
# backstop: it enumerates the versioned interpreters that exist regardless of
# what python3 points at, so an image with no python3 symlink still resolves.
# Failures are swallowed so one missing path never costs us the other.
_RESOLVE_PYTHON_CMD = (
    f"readlink -f {_PYTHON_SYMLINK} 2>/dev/null; ls -1 /usr/bin/python3.[0-9]* 2>/dev/null"
)

# The command above also emits neighbours like /usr/bin/python3.12-config.
_PYTHON_PATH_RE = re.compile(r"/usr/bin/python3(\.\d+)?")


def _resolve_python_binaries() -> list[str]:
    """Return the canonical python3 paths inside the sandbox.

    The supervisor identifies a connecting process by the kernel-resolved
    target of /proc/<pid>/exe, never by the symlink that was invoked, so
    allowlisting /usr/bin/python3 matches nothing when it is a symlink. On
    rfe-creator that denied 18 judge calls in one job:

        binary '/usr/bin/python3.12' not allowed in policy
        'allow_aiplatform_googleapis_com_443'

    Resolving at runtime rather than hardcoding python3.12 keeps this correct
    the next time the sandbox image bumps its Python.

    The command runs through `bash -c` because that is the exec form whose
    stdout this file reliably captures — Step 1 parses workspace.py's output
    the same way. A bare `-- readlink -f` instead returns rc=0 with empty
    stdout, so nothing is resolved and nothing says so.
    """
    result = subprocess.run(
        [
            "openshell",
            "sandbox",
            "exec",
            "--name",
            sandbox.SANDBOX_NAME,
            "--no-tty",
            "--",
            "bash",
            "-c",
            _RESOLVE_PYTHON_CMD,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    paths = sorted(
        {
            line.strip()
            for line in result.stdout.splitlines()
            if _PYTHON_PATH_RE.fullmatch(line.strip())
        }
    )
    if not paths:
        # Never fail silently: without this the policy is quietly built from
        # the symlink alone and every judge call is denied.
        print(
            f"  WARNING: could not resolve {_PYTHON_SYMLINK} (rc={result.returncode})"
            f" stdout={result.stdout.strip()!r} stderr={result.stderr.strip()!r}",
            flush=True,
        )
    return paths


def _allow_python_network() -> None:
    """Add python3 to the sandbox policy so it can reach Vertex AI directly.

    The default policy only lists claude and opencode as allowed binaries.
    This adds python3 for the Vertex AI endpoints so score.py can call the
    API without routing through Claude Code.

    Both the symlink and its resolved targets are allowlisted: a resolved path
    is what the supervisor actually matches, and the symlink covers an image
    where python3 is a real file rather than a link.
    """
    binaries = [_PYTHON_SYMLINK]
    for resolved in _resolve_python_binaries():
        if resolved != _PYTHON_SYMLINK:
            print(f"  Resolved python3 -> {resolved}", flush=True)
            binaries.append(resolved)

    args = ["openshell", "policy", "update", "--wait"]
    for binary in binaries:
        args.extend(["--binary", binary])
    for ep in _VERTEX_AI_ENDPOINTS:
        args.extend(["--add-endpoint", ep])
    args.append(sandbox.SANDBOX_NAME)
    subprocess.run(args, check=True)


# Bound on the log window pulled after scoring. Judge traffic is ~40 CONNECTs
# and denials are emitted inline with them, so a window this size reaches back
# past the start of scoring without streaming the whole run.
_LOG_WINDOW_LINES = "1000"

# Cap on denials printed. A blanket denial repeats once per call and the lines
# are identical; the first few carry all the diagnostic content.
_MAX_DENIALS_SHOWN = 10

# The gateway flushes a "denied_action_count=0" activity summary every few
# seconds, so a substring match on "denied" counts every one of them. The word
# boundary does the work — an underscore is a word character, so
# denied_action_count cannot match, while the OCSF record's "DENIED /usr/bin/..."
# and a lowercase "CONNECT denied ..." both still do. The summaries are dropped
# whatever their count: they only tally what the OCSF lines already report in
# full, so counting both would double every real denial.
_DENIAL_RE = re.compile(r"\bdenied\b", re.IGNORECASE)


def _report_policy_denials() -> None:
    """Print any sandbox policy denials the supervisor recorded.

    A denied CONNECT surfaces to the client as a bare "Connection error." —
    on rfe-creator one job lost all 40 LLM judge calls that way and the trace
    held no record of why. The supervisor logs the real reason: an OCSF
    NetworkActivity event, at info level, carrying the destination, the
    resolved binary, its pid, and the ancestor chain. That is the only place
    the *binary* the policy matched against is visible, which is what
    per-binary allowlisting turns on.

    Best-effort and non-fatal: a missing log must never fail an eval whose
    judges succeeded.
    """
    result = subprocess.run(
        ["openshell", "logs", sandbox.SANDBOX_NAME, "-n", _LOG_WINDOW_LINES],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        print(f"  policy denials: log unavailable (rc={result.returncode})", flush=True)
        return

    denials = [ln for ln in result.stdout.splitlines() if _DENIAL_RE.search(ln)]
    if not denials:
        print("  policy denials: none", flush=True)
        return

    print(f"  policy denials: {len(denials)} in the last {_LOG_WINDOW_LINES} log lines", flush=True)
    for line in denials[:_MAX_DENIALS_SHOWN]:
        print(f"    {line}", flush=True)
    if len(denials) > _MAX_DENIALS_SHOWN:
        print(f"    ... {len(denials) - _MAX_DENIALS_SHOWN} more", flush=True)


def _sandbox_exec(
    sandbox_workdir: str,
    cmd: str,
    *,
    capture: bool = False,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    """Run a command inside the sandbox with env sourced and PYTHONPATH set."""
    bash_cmd = (
        f". {_ENV_SCRIPT} && cd {shlex.quote(sandbox_workdir)} && "
        f"PYTHONPATH={sandbox_workdir}/.python-packages:$PYTHONPATH "
        f"{cmd}"
    )
    full_args = [
        "openshell",
        "sandbox",
        "exec",
        "--name",
        sandbox.SANDBOX_NAME,
        "--no-tty",
        "--",
        "bash",
        "-c",
        bash_cmd,
    ]
    kwargs: dict[str, Any] = {"check": check}
    if capture:
        kwargs["capture_output"] = True
        kwargs["text"] = True
    return subprocess.run(full_args, **kwargs)


def run_eval(
    workdir: str,
    run_id: str,
    config: str = _DEFAULT_CONFIG,
    cases: list[str] | None = None,
    verbose: bool = False,
    image: str | None = None,
    model: str | None = None,
) -> int:
    """Run the eval harness scripts inside the OpenShell sandbox.

    Calls workspace.py, execute.py, collect.py, score.py, and report.py
    directly rather than using an outer Claude Code instance to orchestrate.
    """
    image = image or os.environ.get("CLAUDE_CONTAINER_IMAGE", _DEFAULT_IMAGE)
    extra_env = _collect_extra_env(verbose)

    if model:
        model_source = "explicit"
    elif os.environ.get("CLAUDE_MODEL"):
        model = os.environ["CLAUDE_MODEL"]
        model_source = "CLAUDE_MODEL env var"
    else:
        model = _DEFAULT_MODEL
        model_source = "default"

    parsed = _read_eval_config(workdir, config)
    if not parsed:
        print(f"ERROR: eval config {config} not found under {workdir}", flush=True)
        return 1

    # Multi-step is the whole shape of this eval: refine and review share a
    # per-case workspace and hand off through artifacts/ on disk. A config
    # that lost its steps would still run — as a single-skill or prompt eval —
    # and quietly measure something else.
    steps = (parsed.get("execution") or {}).get("steps") or []
    if not steps:
        print(
            f"WARNING: {config} declares no execution.steps — expected the refine/review pipeline.",
            flush=True,
        )
    eval_name = _read_eval_name(workdir, config)

    thresholds = _read_thresholds(workdir, config)
    if thresholds:
        print(f"  Thresholds: {_format_thresholds(thresholds)}", flush=True)
    else:
        print(f"  Thresholds: none configured in {config}", flush=True)

    _install_harness(workdir)

    harness = create_harness("claude-code")
    backend = create_backend(
        "openshell",
        harness=harness,
        workdir=workdir,
        image=image,
        extra_env=extra_env,
    )

    step_ids = " -> ".join(str(s.get("id", "?")) for s in steps) or "(none)"
    print(
        f"--- Eval: {eval_name} [{step_ids}] | Model: {model} ({model_source}) "
        f"| Run ID: {run_id} ---",
        flush=True,
    )
    print(f"  Image: {image}", flush=True)

    backend.setup()

    workdir_name = os.path.basename(os.path.abspath(workdir))
    sandbox_workdir = f"/sandbox/{workdir_name}"
    _trust_workspace(sandbox_workdir)

    backend._write_env_script(model)

    scripts = f"{sandbox_workdir}/.eval-harness/skills/eval-run/scripts"
    output_dir = f"eval/runs/{eval_name}/{run_id}"

    rc = 0
    verdict: str | None = None
    verdict_details: list[str] = []
    try:
        print("--- Step 1: Preparing workspace ---", flush=True)
        cases_arg = f"--cases {' '.join(cases)}" if cases else ""
        ws_result = _sandbox_exec(
            sandbox_workdir,
            f"python3 {scripts}/workspace.py --config {config} --run-id {run_id} {cases_arg}",
            capture=True,
            check=False,
        )
        if ws_result.returncode != 0:
            print("ERROR: workspace.py failed", flush=True)
            if ws_result.stdout:
                print(ws_result.stdout, flush=True)
            if ws_result.stderr:
                print(ws_result.stderr, flush=True)
            return 1

        workspace_path = None
        for line in ws_result.stdout.splitlines():
            if line.startswith("WORKSPACE:"):
                workspace_path = line.split(":", 1)[1].strip()
        if not workspace_path:
            print("ERROR: workspace.py did not report workspace path", flush=True)
            if ws_result.stdout:
                print(ws_result.stdout, flush=True)
            return 1
        print(f"  Workspace: {workspace_path}", flush=True)
        _trust_workspace(workspace_path)

        print(f"--- Step 2: Executing pipeline [{step_ids}] ---", flush=True)
        # No --skill: execution.steps in the config drives the per-step targets.
        # execute.py forces its target to None in multi-step mode, so a --skill
        # here would be accepted and then silently ignored — worse than an
        # error, because it reads as if it selected something. Note that --model
        # reaches models.skill only — subagent and judge resolve from the config
        # — so the CI before_script patches all three rather than relying on it.
        exec_result = _sandbox_exec(
            sandbox_workdir,
            f"python3 {scripts}/execute.py "
            f"--config {config} "
            f"--workspace {workspace_path} "
            f"--model {model} "
            f"--run-id {run_id} "
            f"--output {output_dir}",
            check=False,
        )
        rc = exec_result.returncode
        if rc != 0:
            print(f"WARNING: execute.py exited with code {rc}", flush=True)

        print("--- Step 3: Collecting artifacts ---", flush=True)
        _sandbox_exec(
            sandbox_workdir,
            f"python3 {scripts}/collect.py "
            f"--config {config} --workspace {workspace_path} --output {output_dir}",
        )

        print("--- Step 4: Scoring ---", flush=True)
        # Step 2 can run hours; rotate the provider credential so the
        # supervisor proxy has a fresh GCP token for LLM judge calls.
        subprocess.run(
            [
                "openshell",
                "provider",
                "refresh",
                "rotate",
                "--credential-key",
                "GCP_SA_ACCESS_TOKEN",
                provider.PROVIDER_NAME,
            ],
            check=False,
        )
        _allow_python_network()
        score_cmd = f"python3 {scripts}/score.py judges --run-id {run_id} --config {config}"
        _sandbox_exec(sandbox_workdir, score_cmd, check=False)
        # score.py can exit 0 with every LLM judge erroring, so this is
        # unconditional — a judge that lost egress is otherwise silent.
        _report_policy_denials()

        # Re-run the threshold check with output captured. score.py judges
        # streams live (it is the long step); this second pass only re-reads
        # summary.yaml, so it is cheap and gives us a parseable verdict.
        # Deliberately does NOT affect rc: a threshold breach is reported in
        # the summary, not as a red CI job.
        regression_cmd = (
            f"python3 {scripts}/score.py regression --run-id {run_id} --config {config}"
        )
        regression_result = _sandbox_exec(
            sandbox_workdir, regression_cmd, capture=True, check=False
        )
        verdict, verdict_details = _threshold_verdict(regression_result.stdout or "")
        if verdict:
            print(f"  THRESHOLDS: {verdict}", flush=True)
        else:
            print("  THRESHOLDS: not evaluated (no regression report)", flush=True)
        for detail in verdict_details:
            print(f"    {detail}", flush=True)

        print("--- Step 5: Generating report ---", flush=True)
        _sandbox_exec(
            sandbox_workdir,
            f"python3 {scripts}/report.py --run-id {run_id} --config {config}",
            check=False,
        )

        print("--- Step 6: Generating summary ---", flush=True)
        summary_prompt = _build_summary_prompt(
            eval_name, run_id, thresholds, verdict, verdict_details
        )
        # gRPC rejects newlines in any command argument — collapse to single line
        summary_prompt_oneline = " ".join(summary_prompt.split())
        # Pass the run's resolved model ID, not an alias. This step used to pass
        # `sonnet` to keep a cheap step cheap, but an alias is resolved by Claude
        # Code against whatever the provider offers, and this Vertex project does
        # not offer the whole catalogue — the alias fell through to the default
        # tier and the job logged
        #   Warning: Opus: Opus 5 not available — using Opus 4.6 for this session
        # so the summary silently ran on a model nobody chose. MODEL is the single
        # variable that says which models this project can reach (see AGENTS.md);
        # the summary has to obey it like every other step.
        subprocess.run(
            [
                "openshell",
                "sandbox",
                "exec",
                "--name",
                sandbox.SANDBOX_NAME,
                "--no-tty",
                "--",
                "bash",
                "-c",
                f". {_ENV_SCRIPT} && cd {shlex.quote(sandbox_workdir)} && "
                f"PYTHONPATH={sandbox_workdir}/.python-packages:$PYTHONPATH "
                f'exec "$@"',
                "--",
                "claude",
                "--permission-mode",
                "bypassPermissions",
                "--model",
                model,
                # Raised with rfe-creator-eval, where a 20-case summary.yaml
                # (~170K) on opus blew the old 0.50 cap and no summary.md was
                # written. This number is inherited from there, not measured
                # here — strat-creator git-ignores eval/dataset/cases, so a
                # full run's size depends on whichever STRAT_DATA_REPO the form
                # points at, and no fixed cap is right for every dataset.
                # _warn_if_no_summary is what makes a wrong one visible.
                "--max-budget-usd",
                "2.50",
                "-p",
                summary_prompt_oneline,
            ],
            check=False,
        )
        _warn_if_no_summary(sandbox_workdir)

    finally:
        _teardown(backend, sandbox_workdir, workdir, verdict, verdict_details)

    runs_path = Path(workdir) / "eval" / "runs"
    has_runs = runs_path.is_dir() and any(runs_path.iterdir())
    if not has_runs:
        print("ERROR: eval produced no run artifacts", flush=True)
        return 1

    print(f"\n--- Eval complete: {run_id} (exit {rc}) ---", flush=True)
    return rc
