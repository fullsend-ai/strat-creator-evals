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

import concurrent.futures
import importlib.resources
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

import yaml
from agentic_ci.backends.openshell import provider
from agentic_ci.harness import create_harness

from strat_creator_eval import shard as shard_mod
from strat_creator_eval.openshell import (
    ENV_SCRIPT as _ENV_SCRIPT,
)
from strat_creator_eval.openshell import (
    Sandbox,
    ensure_host_services,
    stop_host_services,
)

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
_DEFAULT_CONFIG = "eval/strat-refine.yaml"

# Sandbox naming. A single-shard run keeps the name agentic-ci would have used,
# so nothing about the existing path changes; shards get a suffix.
_PRIMARY_SANDBOX = "ci"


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


def _free_disk_gb() -> float:
    """Free space on the runner, in GB.

    Reported around provisioning because podman runs on the **vfs** driver in
    CI — no copy-on-write, so every sandbox is a full copy of the image plus a
    full copy of the workspace. Disk, not CPU, is the limit that decides how
    wide sharding can go here, and it is the one number no amount of reading
    the config can supply.
    """
    return shutil.disk_usage("/").free / 1e9


def _sandbox_name(index: int) -> str:
    """Name for shard ``index``. Shard 0 keeps the historical ``ci``."""
    return _PRIMARY_SANDBOX if index == 0 else f"{_PRIMARY_SANDBOX}-{index}"


def _trust_workspace(sb: Sandbox, path: str) -> None:
    """Mark a workspace as trusted so .claude/settings.json permissions apply.

    Merges with existing config — safe to call multiple times for different paths.
    Writes to both legacy (~/.claude.json) and current (~/.claude/.claude.json)
    locations.

    Per sandbox: the trust file lives inside the container, so every shard
    needs its own call.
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
    sb.exec_raw(["bash", "-c", f"python3 -c {shlex.quote(py)} {shlex.quote(path)}"])
    print(f"  [{sb.name}] Trusted workspace: {path}", flush=True)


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


def _delete_all(sandboxes: list[Sandbox]) -> None:
    """Delete every sandbox concurrently, and say how long it took.

    Concurrently because each delete costs a fixed ~46s that has nothing to do
    with this code: the sandbox does not honour SIGTERM, so podman waits its
    full 45s stop timeout and then SIGKILLs. Job 16096386032 paid that twelve
    times in series — 8m29s, 15% of a 57-minute run — and it scales linearly
    with the shard count. In parallel the whole teardown costs one timeout.

    Safe to run concurrently: ``Sandbox.delete`` is per-name, checks existence
    first, and never raises, so one failure cannot abandon the others.
    """
    if not sandboxes:
        return
    started = time.monotonic()
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(sandboxes)) as pool:
        list(pool.map(lambda sb: sb.delete(), sandboxes))
    print(
        f"  Deleted {len(sandboxes)} sandbox(es) in {time.monotonic() - started:.0f}s",
        flush=True,
    )


def _teardown(
    primary: Sandbox,
    others: list[Sandbox],
    sandbox_workdir: str,
    workdir: str,
    verdict: str | None,
    verdict_details: list[str],
) -> None:
    """Bring the results home, stop every sandbox, and record the verdict anyway.

    The verdict write is nested in its own ``finally`` because the calls above
    it can raise: the download runs with ``check=True``. Losing the verdict to
    a failed download is the same loss ``verdict.json`` exists to prevent,
    reached from the other end — the summary is gone either way, and the
    thresholds should still reach the PR.

    The write stays *after* the download rather than before it. The download
    lands in this same directory, so a file written first is a file it can
    replace.

    Only the primary is downloaded: the shards' case directories were already
    merged into it before scoring, so a second download would add nothing and
    would race the first over the same host paths.

    Deleting the shards and stopping the gateway are in their own ``finally``
    for the reason the verdict is: a container left running past the job holds
    disk on the runner, and the gateway must come down last or the deletes
    lose their transport.
    """
    try:
        try:
            print("--- Downloading results ---", flush=True)
            primary.download(sandbox_workdir, workdir)
        finally:
            _delete_all([*others, primary])
            stop_host_services()
            print("  Gateway stopped", flush=True)
    finally:
        _persist_verdict(workdir, verdict, verdict_details)


def _warn_if_no_summary(sb: Sandbox, sandbox_workdir: str) -> None:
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
    result = sb.exec_in_workdir(sandbox_workdir, "test -s eval-results/summary.md", check=False)
    if result.returncode != 0:
        print(
            "WARNING: the summary step wrote no eval-results/summary.md — the PR "
            "comment will use the fallback. Check the step's output above for a "
            "budget abort or an API error.",
            flush=True,
        )


def _install_sandbox_dependencies(sb: Sandbox, sandbox_workdir: str) -> None:
    """Install the SDK and harness for this shard's Python ABI."""
    print(f"  [{sb.name}] Installing sandbox dependencies...", flush=True)
    sb.exec_in_workdir(
        sandbox_workdir,
        "uv pip install --python python3 --target .python-packages "
        "'anthropic[vertex]' .eval-harness",
    )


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


# The Vertex hosts agentic-ci's provider profile declares, in the form
# `openshell policy update --add-endpoint` takes and with the profile's own
# metadata (L7 `rest`, `enforce`, `read-write`). They grant no new egress: the
# rule already exists, composed from the profile; --binary is scoped to the
# --add-endpoint rules named in the same command, so these identify which rules
# python3 is added to. OpenShell >= 0.1.2 refuses a sandbox endpoint for a
# credentialed host whose metadata conflicts with the provider's rule ("uses
# L4-only; configure L7 inspection"), which is why the entries are read from
# the packaged profile instead of being written here: they cannot drift from
# the rule they must match. The token exchange host (oauth2.googleapis.com) is
# not needed: the gateway mints the token and the proxy swaps the placeholder.
_VERTEX_PROFILE_RESOURCE = ("agentic_ci.backends.openshell", "profiles")


def _vertex_profile_endpoints() -> list[str]:
    """Return the profile's Vertex endpoints in ``--add-endpoint`` form."""
    package, directory = _VERTEX_PROFILE_RESOURCE
    resource = (
        importlib.resources.files(package)
        .joinpath(directory)
        .joinpath(f"{provider.VERTEX_PROFILE_ID}.yaml")
    )
    data = yaml.safe_load(resource.read_text(encoding="utf-8"))
    endpoints = []
    for endpoint in data.get("endpoints", []):
        endpoints.append(
            f"{endpoint['host']}:{endpoint.get('port', 443)}:{endpoint.get('access', 'read-write')}"
            f":{endpoint.get('protocol', '')}:{endpoint.get('enforcement', '')}"
        )
    if not endpoints:
        raise RuntimeError(f"agentic-ci profile {provider.VERTEX_PROFILE_ID} declares no endpoints")
    return endpoints


_VERTEX_AI_ENDPOINTS = _vertex_profile_endpoints()

# Package installation is performed by uv, not Python. Restricting these
# existing default endpoints to uv avoids granting evaluated code new egress.
_PYPI_ENDPOINTS = [
    "pypi.org:443:read-only",
    "files.pythonhosted.org:443:read-only",
]

_RESOLVE_UV_CMD = 'p="$(command -v uv)"; printf "%s\\n" "$p"; readlink -f "$p" 2>/dev/null'


def _resolve_uv_binaries(sb: Sandbox) -> list[str]:
    """Return the invoked and kernel-resolved uv paths inside one shard."""
    result = sb.exec_raw(["bash", "-c", _RESOLVE_UV_CMD], capture=True, check=False)
    paths = sorted({line.strip() for line in result.stdout.splitlines() if line.startswith("/")})
    if not paths:
        raise RuntimeError(
            f"uv was not found inside sandbox {sb.name} "
            f"(rc={result.returncode}, stderr={result.stderr.strip()!r})"
        )
    return paths


def _allow_uv_package_network(sb: Sandbox) -> None:
    """Allow only this shard's uv binary to download packages from PyPI."""
    args = ["openshell", "policy", "update", "--wait"]
    for binary in _resolve_uv_binaries(sb):
        args.extend(["--binary", binary])
    for endpoint in _PYPI_ENDPOINTS:
        args.extend(["--add-endpoint", endpoint])
    args.append(sb.name)
    subprocess.run(args, check=True)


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


def _resolve_python_binaries(sb: Sandbox) -> list[str]:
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
    result = sb.exec_raw(["bash", "-c", _RESOLVE_PYTHON_CMD], capture=True, check=False)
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


def _allow_python_network(sb: Sandbox) -> None:
    """Add python3 to the sandbox policy so it can reach Vertex AI directly.

    The default policy only lists claude and opencode as allowed binaries.
    This adds python3 for the Vertex AI endpoints so score.py can call the
    API without routing through Claude Code.

    Both the symlink and its resolved targets are allowlisted: a resolved path
    is what the supervisor actually matches, and the symlink covers an image
    where python3 is a real file rather than a link.
    """
    binaries = [_PYTHON_SYMLINK]
    for resolved in _resolve_python_binaries(sb):
        if resolved != _PYTHON_SYMLINK:
            print(f"  [{sb.name}] Resolved python3 -> {resolved}", flush=True)
            binaries.append(resolved)

    args = ["openshell", "policy", "update", "--wait"]
    for binary in binaries:
        args.extend(["--binary", binary])
    for ep in _VERTEX_AI_ENDPOINTS:
        args.extend(["--add-endpoint", ep])
    args.append(sb.name)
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


def _report_policy_denials(sb: Sandbox) -> None:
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
        ["openshell", "logs", sb.name, "-n", _LOG_WINDOW_LINES],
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


# How much of a shard's log to echo into the job log when it finishes. Enough
# to see the harness's own EXIT/DURATION/COST summary and whatever failed just
# before it, without pasting thousands of lines per shard.
_LOG_TAIL_LINES = 40


def _echo_log_tail(label: str, log_path: Path) -> None:
    """Print the tail of a shard's log so the job log is not silent."""
    try:
        lines = log_path.read_text(errors="replace").splitlines()
    except OSError as exc:
        print(f"  {label} could not read {log_path.name}: {exc}", flush=True)
        return
    shown = lines[-_LOG_TAIL_LINES:]
    elided = len(lines) - len(shown)
    header = f"----- {label} execute.py, last {len(shown)} of {len(lines)} lines -----"
    print(header, flush=True)
    if elided:
        print(f"  ... {elided} earlier lines in {log_path.name} (job artifact)", flush=True)
    print("\n".join(shown), flush=True)


def _report_scoring_width(sb: Sandbox, case_count: int) -> None:
    """Say how wide score.py will run, and whether the CPU count is the cap.

    score.py sets ``parallelism = min(len(case_dirs), os.cpu_count() or 4)``
    with no override, so this is a read-only diagnostic rather than a knob.
    It is worth printing because the bound is on the wrong axis — a judge call
    is almost entirely time spent waiting on Vertex, not on this box — and
    because ``os.cpu_count()`` reports the host's cores rather than any cgroup
    limit, so the number is not predictable from the runner size alone.

    Read it together with the "Scoring took" line below: if the width already
    equals the case count, case-level parallelism is not the bottleneck and
    the serial work inside each case is (judges run in sequence, and a sampled
    judge runs its samples in sequence).
    """
    result = sb.exec_raw(
        ["bash", "-c", "python3 -c 'import os; print(os.cpu_count())'"],
        capture=True,
        check=False,
    )
    reported = (result.stdout or "").strip()
    if not reported.isdigit():
        print(f"  scoring width: could not read cpu_count ({reported!r})", flush=True)
        return
    cpus = int(reported)
    width = min(case_count, cpus) if case_count else cpus
    note = " — CPU count is the cap, not the case count" if cpus < case_count else ""
    print(
        f"  scoring width: {width} of {case_count} cases at a time, "
        f"sandbox reports {cpus} CPUs{note}",
        flush=True,
    )


def _run_shard(
    sb: Sandbox,
    *,
    sandbox_workdir: str,
    scripts: str,
    config: str,
    run_id: str,
    output_dir: str,
    model: str,
    cases: list[str] | None,
    step_ids: str,
    log_path: Path | None,
) -> int:
    """Run steps 1-3 (workspace, execute, collect) for one shard's cases.

    Returns execute.py's exit code, or 1 if the workspace step failed outright.

    ``log_path`` is set whenever more than one shard is running: several shards
    streaming into the same job log interleaves them line by line and the
    result is unreadable, so each writes its own file instead. With one shard
    it is None and the output streams to the job log exactly as before.

    A file rather than a buffer because the output is only worth having when
    something goes wrong, and the things that go wrong on a long sharded run —
    the job timeout, a quota storm, an OOM — kill the process before a buffer
    is ever printed. The file is under ``eval-results/``, which the job
    artifacts with ``when: always``, so a killed run still ships what each
    shard managed to say.
    """
    label = f"[{sb.name}]"
    case_note = f" ({len(cases)} cases)" if cases else ""
    print(f"--- {label} Step 1: Preparing workspace{case_note} ---", flush=True)

    cases_arg = f"--cases {' '.join(cases)}" if cases else ""
    ws_result = sb.exec_in_workdir(
        sandbox_workdir,
        f"python3 {scripts}/workspace.py --config {config} --run-id {run_id} {cases_arg}",
        capture=True,
        check=False,
    )
    if ws_result.returncode != 0:
        print(f"ERROR: {label} workspace.py failed", flush=True)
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
        print(f"ERROR: {label} workspace.py did not report workspace path", flush=True)
        if ws_result.stdout:
            print(ws_result.stdout, flush=True)
        return 1
    print(f"  {label} Workspace: {workspace_path}", flush=True)
    _trust_workspace(sb, workspace_path)

    print(f"--- {label} Step 2: Executing pipeline [{step_ids}] ---", flush=True)
    # No --skill: execution.steps in the config drives the per-step targets.
    # execute.py forces its target to None in multi-step mode, so a --skill
    # here would be accepted and then silently ignored — worse than an
    # error, because it reads as if it selected something. Note that --model
    # reaches models.skill only — subagent and judge resolve from the config
    # — so the CI before_script patches all three rather than relying on it.
    execute_cmd = (
        f"python3 {scripts}/execute.py "
        f"--config {config} "
        f"--workspace {workspace_path} "
        f"--model {model} "
        f"--run-id {run_id} "
        f"--output {output_dir}"
    )
    if log_path is None:
        rc = sb.exec_in_workdir(sandbox_workdir, execute_cmd, check=False).returncode
    else:
        print(f"  {label} streaming execute.py output to {log_path.name}", flush=True)
        rc = sb.exec_to_file(sandbox_workdir, execute_cmd, log_path)
        _echo_log_tail(label, log_path)
    if rc != 0:
        print(f"WARNING: {label} execute.py exited with code {rc}", flush=True)

    print(f"--- {label} Step 3: Collecting artifacts ---", flush=True)
    sb.exec_in_workdir(
        sandbox_workdir,
        f"python3 {scripts}/collect.py "
        f"--config {config} --workspace {workspace_path} --output {output_dir}",
        capture=log_path is not None,
        check=False,
    )
    return rc


def _gather_shards(
    primary: Sandbox,
    others: list[Sandbox],
    sandbox_run_dir: str,
    workdir: str,
) -> None:
    """Merge every shard's cases into the primary sandbox's run directory.

    Scoring, reporting and the summary all run once over one run directory, so
    the shards' output has to be in one place first. Every shard is downloaded
    to the host — the primary included, since its run directory also lives
    inside its container at this point — merged there, and the result uploaded
    back into the primary. The round trip is necessary because openshell has no
    sandbox-to-sandbox copy, and the host is where the ``run_result.json``
    arithmetic has to happen anyway.
    """
    if not others:
        return

    run_basename = Path(sandbox_run_dir).name
    staging = Path(tempfile.mkdtemp(prefix="strat-shards-"))
    try:
        downloaded: list[Path] = []
        for sb in [primary, *others]:
            dest = staging / sb.name
            dest.mkdir(parents=True, exist_ok=True)
            rc = sb.download(sandbox_run_dir, str(dest), check=False)
            if rc != 0:
                print(f"WARNING: [{sb.name}] produced no run directory (rc={rc})", flush=True)
                continue
            # download lands the remote directory under its own basename.
            landed = dest / run_basename
            root = landed if landed.is_dir() else dest
            # Gate the whole tree once, here, before merge_case_dirs reads the
            # case dirs or load_run_result reads run_result.json. Checking per
            # case would leave the roots open — a symlinked cases/ or
            # cases/<id> is followed by is_dir(), by rglob and by copytree
            # alike — and load_run_result would still read a symlinked
            # run_result.json, republishing any host file that parses as JSON.
            shard_mod.reject_symlinks(root)
            downloaded.append(root)

        if not downloaded:
            print("ERROR: no shard produced a run directory — nothing to score", flush=True)
            return

        combined = staging / "combined"
        combined.mkdir(parents=True, exist_ok=True)
        case_ids = shard_mod.merge_case_dirs(downloaded, combined)
        merged_result = shard_mod.merge_run_results(
            [shard_mod.load_run_result(run) for run in downloaded]
        )
        if merged_result:
            (combined / "run_result.json").write_text(json.dumps(merged_result, indent=2) + "\n")
        print(
            f"  Merged {len(case_ids)} cases from {len(downloaded)} shard(s): "
            f"cost ${merged_result.get('cost_usd')}, "
            f"wall clock {merged_result.get('wall_clock_s')}s",
            flush=True,
        )

        # Keep a host-side copy so the merge is inspectable in job artifacts
        # even if the upload or the scoring that follows it falls over.
        host_copy = Path(workdir) / "eval-results" / "merged-run"
        shutil.rmtree(host_copy, ignore_errors=True)
        host_copy.parent.mkdir(parents=True, exist_ok=True)
        # symlinks=True throughout: merge_case_dirs already rejects links in
        # agent-written output, and nothing downstream should be the first
        # place a link gets resolved against the host filesystem.
        shutil.copytree(combined, host_copy, symlinks=True)

        upload_dir = staging / run_basename
        shutil.rmtree(upload_dir, ignore_errors=True)
        shutil.copytree(combined, upload_dir, symlinks=True)
        primary.upload(str(upload_dir))
        # upload lands at /sandbox/<basename>; move its contents into the run
        # directory the harness scripts will look in.
        landing = f"/sandbox/{run_basename}"
        primary.exec_raw(
            [
                "bash",
                "-c",
                f"mkdir -p {shlex.quote(sandbox_run_dir)} && "
                f"cp -a {shlex.quote(landing)}/. {shlex.quote(sandbox_run_dir)}/ && "
                f"rm -rf {shlex.quote(landing)}",
            ],
            check=True,
        )
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def run_eval(
    workdir: str,
    run_id: str,
    config: str = _DEFAULT_CONFIG,
    cases: list[str] | None = None,
    verbose: bool = False,
    image: str | None = None,
    model: str | None = None,
    shards: int = 1,
) -> int:
    """Run the eval harness scripts inside one or more OpenShell sandboxes.

    Calls workspace.py, execute.py, collect.py, score.py, and report.py
    directly rather than using an outer Claude Code instance to orchestrate.

    With ``shards > 1`` the cases are dealt across that many sandboxes, each
    running its own cases **one at a time**. That serialization within a
    sandbox is load-bearing, not incidental: strategy-review wipes and rebuilds
    the fixed path ``/tmp/strat-assess/review`` at the start of every run, so
    two cases reviewing concurrently in one container would delete each other's
    results. Separate containers give each case its own /tmp, which is why this
    parallelizes across sandboxes instead of passing execute.py --parallelism.

    Steps 4-6 (score, regression, report, summary) always run once, on the
    primary sandbox, over the merged run directory.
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

    harness = create_harness("claude-code")

    case_groups = shard_mod.plan_shards(cases, shards)
    width = len(case_groups)
    if shards > 1 and width < shards:
        print(f"  NOTE: {shards} shards requested, {width} used (one per case)", flush=True)

    step_ids = " -> ".join(str(s.get("id", "?")) for s in steps) or "(none)"
    print(
        f"--- Eval: {eval_name} [{step_ids}] | Model: {model} ({model_source}) "
        f"| Run ID: {run_id} | Shards: {width} ---",
        flush=True,
    )
    print(f"  Image: {image}", flush=True)

    ensure_host_services(harness.auth_mode)

    workdir_name = os.path.basename(os.path.abspath(workdir))
    sandbox_workdir = f"/sandbox/{workdir_name}"
    scripts = f"{sandbox_workdir}/.eval-harness/skills/eval-run/scripts"
    output_dir = f"eval/runs/{eval_name}/{run_id}"
    sandbox_run_dir = f"{sandbox_workdir}/{output_dir}"

    sandboxes = [Sandbox(_sandbox_name(i)) for i in range(width)]
    primary = sandboxes[0]
    env_lines = harness.build_env_script_lines()

    # Provisioning is the fixed per-shard cost, and under vfs it is neither
    # cheap nor free of disk — time it so the spike produces a number rather
    # than an impression.
    # Serially, not in parallel: under vfs the creates contend on the same disk,
    # and one-at-a-time is what makes the per-sandbox timing below meaningful.
    print(f"--- Provisioning {width} sandbox(es) ---", flush=True)
    provision_started = time.monotonic()
    disk_before = _free_disk_gb()
    deltas: list[float] = []
    try:
        for sb in sandboxes:
            before = _free_disk_gb()
            elapsed = sb.provision(image=image, workdir=workdir, auth_mode=harness.auth_mode)
            free = _free_disk_gb()
            deltas.append(before - free)
            print(
                f"  [{sb.name}] created and uploaded in {elapsed:.0f}s "
                f"(+{deltas[-1]:.1f} GB, {free:.1f} GB free)",
                flush=True,
            )
            _trust_workspace(sb, sandbox_workdir)
            sb.write_env_script(env_lines, extra_env, model)
            _allow_uv_package_network(sb)
            _install_sandbox_dependencies(sb, sandbox_workdir)
    except BaseException:
        # Provisioning sits outside the main try/finally, so without this a
        # failure on shard 5 of 8 leaves four containers holding runner disk
        # for the rest of the job. Running out of disk mid-provision is the
        # most likely way a wide run fails, which is exactly when the cleanup
        # has to work.
        print("ERROR: provisioning failed — cleaning up partial sandboxes", flush=True)
        _delete_all(sandboxes)
        stop_host_services()
        raise
    disk_after = _free_disk_gb()
    print(
        f"  Provisioning total: {time.monotonic() - provision_started:.0f}s, "
        f"disk {disk_before:.1f} -> {disk_after:.1f} GB free",
        flush=True,
    )
    # First-vs-marginal, not an average. Under vfs the first sandbox pays for
    # unpacking every image layer into the store — measured at 22.5 GB against
    # a ~2 GB image, because vfs duplicates the whole filesystem per layer —
    # while each one after it only adds its own writable layer and workspace
    # copy, measured at 2.1 GB. Averaging the two overstates the marginal cost
    # about sixfold, which is the number that decides how wide this can go.
    if len(deltas) > 1:
        marginal = sum(deltas[1:]) / len(deltas[1:])
        headroom = int(disk_after / marginal) if marginal > 0 else 0
        print(
            f"  Disk: first sandbox {deltas[0]:.1f} GB, "
            f"each additional {marginal:.1f} GB "
            f"(~{headroom} more would fit in {disk_after:.0f} GB)",
            flush=True,
        )

    rc = 0
    verdict: str | None = None
    verdict_details: list[str] = []
    try:
        exec_started = time.monotonic()
        if width == 1:
            rc = _run_shard(
                primary,
                sandbox_workdir=sandbox_workdir,
                scripts=scripts,
                config=config,
                run_id=run_id,
                output_dir=output_dir,
                model=model,
                cases=case_groups[0],
                step_ids=step_ids,
                log_path=None,
            )
        else:
            shard_log_dir = Path(workdir) / "eval-results"
            print(f"  Per-shard logs: {shard_log_dir}/shard-*.log (job artifact)", flush=True)
            with concurrent.futures.ThreadPoolExecutor(max_workers=width) as pool:
                futures = [
                    pool.submit(
                        _run_shard,
                        sb,
                        sandbox_workdir=sandbox_workdir,
                        scripts=scripts,
                        config=config,
                        run_id=run_id,
                        output_dir=output_dir,
                        model=model,
                        cases=group,
                        step_ids=step_ids,
                        log_path=shard_log_dir / f"shard-{sb.name}.log",
                    )
                    for sb, group in zip(sandboxes, case_groups, strict=True)
                ]
                # A shard that fails must fail the run, so take the worst code
                # rather than the primary's.
                rc = max(f.result() for f in futures)
        print(
            f"--- Execution complete in {time.monotonic() - exec_started:.0f}s "
            f"across {width} shard(s) (exit {rc}) ---",
            flush=True,
        )

        _gather_shards(primary, sandboxes[1:], sandbox_run_dir, workdir)

        print("--- Step 4: Scoring ---", flush=True)
        _report_scoring_width(primary, len(cases) if cases else 0)
        # Step 2 can run hours; rotate the provider credential so the
        # supervisor proxy has a fresh GCP token for LLM judge calls.
        subprocess.run(
            [
                "openshell",
                "provider",
                "refresh",
                "rotate",
                "--credential-key",
                provider.VERTEX_SA_TOKEN_KEY,
                provider.PROVIDER_NAME,
            ],
            check=False,
        )
        _allow_python_network(primary)
        score_cmd = f"python3 {scripts}/score.py judges --run-id {run_id} --config {config}"
        score_started = time.monotonic()
        primary.exec_in_workdir(sandbox_workdir, score_cmd, check=False)
        print(f"  Scoring took {time.monotonic() - score_started:.0f}s", flush=True)
        # score.py can exit 0 with every LLM judge erroring, so this is
        # unconditional — a judge that lost egress is otherwise silent.
        _report_policy_denials(primary)

        # Re-run the threshold check with output captured. score.py judges
        # streams live (it is the long step); this second pass only re-reads
        # summary.yaml, so it is cheap and gives us a parseable verdict.
        # Deliberately does NOT affect rc: a threshold breach is reported in
        # the summary, not as a red CI job.
        regression_cmd = (
            f"python3 {scripts}/score.py regression --run-id {run_id} --config {config}"
        )
        regression_result = primary.exec_in_workdir(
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
        primary.exec_in_workdir(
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
        primary.exec_raw(
            [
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
                # Doubled from 2.50 when SHARDS made a full sweep possible:
                # the timeout previously allowed ~9 of the 24 cases, so a
                # summary now reads roughly 2.5x the summary.yaml it used to,
                # across 11 judges with 3x sampling on three of them. The old
                # number was inherited from rfe-creator-eval, where a 20-case
                # summary.yaml (~170K) on opus blew a 0.50 cap and no
                # summary.md was written at all.
                #
                # Still not measured here: the only 24-case run so far had
                # every judge error, so its summary.yaml was degenerate and
                # tells us nothing about the real size. strat-creator also
                # git-ignores eval/dataset/cases, so a run's size depends on
                # whichever STRAT_DATA_REPO the form points at and no fixed cap
                # is right for every dataset. _warn_if_no_summary is what makes
                # a wrong one visible.
                "--max-budget-usd",
                "5.00",
                "-p",
                summary_prompt_oneline,
            ],
            check=False,
        )
        _warn_if_no_summary(primary, sandbox_workdir)

    finally:
        _teardown(primary, sandboxes[1:], sandbox_workdir, workdir, verdict, verdict_details)

    runs_path = Path(workdir) / "eval" / "runs"
    has_runs = runs_path.is_dir() and any(runs_path.iterdir())
    if not has_runs:
        print("ERROR: eval produced no run artifacts", flush=True)
        return 1

    print(f"\n--- Eval complete: {run_id} (exit {rc}) ---", flush=True)
    return rc
