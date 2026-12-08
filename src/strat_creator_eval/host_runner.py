"""Host-side eval runner — the public lane.

Runs the strat-creator eval suite from a GitHub Actions host against the shipped
public dataset (``dataset/public-v1``), with fullsend as the execution runtime.
The legacy GitLab lane (``cli.py`` / ``runner.py``) is untouched: that lane builds
its dataset from internal data and runs the harness *inside* one OpenShell sandbox
per shard. Here the harness runs on the host and fullsend owns the sandboxes.

Ownership is the same split as the GitLab lane: the eval *suite* (config, judges,
prompts, hooks) lives in strat-creator and is checked out at the revision under
test; this module owns orchestration only. It drives the pipeline scripts of a
pinned agent-eval-harness checkout::

    workspace.py → execute.py → collect.py → score.py judges → report.py

What it adds around them:

- **Selection contract, validated before any credential step or spend.**
  ``--quick-mode`` (the first case of the dataset) | ``--cases <ids…>`` | the full
  dataset; ``--parallelism`` a positive integer; ``--baseline-run`` a downloaded
  previous run. ``--validate-only`` stops before any run directory, baseline
  staging, or spend; with both checkouts it first runs the full offline
  preflight (checkout checks, harness pin, config probe, fullsend-only
  runners, and agent registration), so the workflow can fail closed on bad
  input before it authenticates to anything.
- **Dataset override.** ``dataset.path`` resolves against the directory of the
  *root* config of an ``extends:`` chain (``EvalConfig.resolve_path``), so a
  relative path always lands inside the strat-creator checkout. An absolute path
  is returned as-is, which is how the overlay points the suite at ``--dataset``.
- **fullsend profile.** strat-creator's ``eval/profiles/fullsend.yaml`` when the
  checkout has one; otherwise an equivalent overlay synthesized into a temp dir,
  changing only ``runner`` (``type: fullsend``, ``--forge github``) and blanking
  the Jira variables. ``models.*`` is never touched: the config's pins, including
  its independent judge, are the single source of truth, and an unreachable model
  fails the run rather than being substituted.
- **Per-case isolation.** ``strategy-review`` wipes the fixed path
  ``/tmp/strat-assess/review`` at the start of every case, so two cases must never
  share a ``/tmp``. The fullsend runner invokes ``fullsend run`` once per case and
  step, each against its own case workspace, and fullsend provisions and tears
  down a dedicated OpenShell sandbox for each invocation — so concurrent cases do
  not share a ``/tmp``. A merged config that leaves any execution step on another
  runner is refused before anything runs, so no evaluated skill executes on this
  host.
- **Failure semantics.** A threshold FAIL from ``score.py judges`` is a nonzero
  exit, returned only after the report is written (the workflow's upload step runs
  ``if: always()``). A failed execution is still collected, judged and reported. A
  run with no per-case ``run_result.json`` (decided before collection, from what
  execution wrote) is collected for diagnostics and never judged; neither is a run
  whose collection failed. A judge that left ``n/a`` or errored on every sample
  after a green run is reported loudly and recorded in provenance. An existing
  run-id directory is refused.
- **Provenance.** ``provenance.txt`` in the run directory records the strat-creator
  SHA, the harness SHA, the dataset version and manifest digest, the run URL, the
  fullsend version and the judge parallelism.
- **PR-controlled text stays out of the job log.** The config probe's stderr goes
  to a file next to the runs, the eval name is validated as one path segment and
  never echoed, and error lines have control characters escaped.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from strat_creator_eval import baseline as baseline_mod

PINNED_HARNESS_VERSION = "v1.70.0"
PINNED_HARNESS_SHA = "945cf608bfafcf29913a2d5f87d05e79b90f114c"

DEFAULT_CONFIG = "eval/strat-refine.yaml"
UPSTREAM_PROFILE = "eval/profiles/fullsend.yaml"
DEFAULT_FULLSEND_AGENT = "strat-creator-eval"
DEFAULT_PARALLELISM = 12
DEFAULT_DATASET_NAME = "public-v1"
DEFAULT_DATASET_RELPATH = Path("dataset") / DEFAULT_DATASET_NAME

HARNESS_SCRIPTS = Path("skills") / "eval-run" / "scripts"
_REQUIRED_SCRIPTS = ("workspace.py", "execute.py", "collect.py", "score.py", "report.py")

# A leading alphanumeric: an id starting with "-" would read as an option downstream.
RUN_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
# Same character set as the legacy lane's runner._VALID_EVAL_NAME_RE, which is not
# imported: runner.py pulls in agentic_ci, absent from the public lane's host.
# fullmatch, so a trailing newline does not slip through a "$".
_EVAL_NAME_RE = re.compile(r"[A-Za-z0-9._-]+")
MANIFEST_NAME = "MANIFEST.sha256"
PROVENANCE_NAME = "provenance.txt"
PROFILE_COPY_NAME = "fullsend-profile.yaml"

# Exit code for input that fails validation (selection, checkouts, config).
VALIDATION_EXIT = 2
# Exit code for an empty run when no harness step reported a failure of its own.
EMPTY_RUN_EXIT = 1

# Credentials that must not reach the harness or fullsend: the run authenticates
# to Vertex only (host judges via ANTHROPIC_VERTEX_PROJECT_ID + the WIF
# credentials file, sandboxes via fullsend), and the suite runs --dry-run, so
# nothing may talk to Jira.
#
# The Actions token-minting variables go too: under ``id-token: write`` any
# PR-controlled code running on the host could otherwise mint OIDC tokens.
_SCRUBBED_ENV_KEYS = frozenset({"ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN", "GITHUB_TOKEN"})
_SCRUBBED_ENV_PREFIXES = ("JIRA_", "ACTIONS_ID_TOKEN_REQUEST_", "ACTIONS_RUNTIME_")
_NEUTRALIZED_JIRA_ENV = {"JIRA_SERVER": "", "JIRA_USER": "", "JIRA_TOKEN": ""}


class HostRunnerError(ValueError):
    """Input or environment that fails validation; nothing has been spent."""


# ── Selection ──────────────────────────────────────────────────────────


@dataclass(frozen=True)
class DatasetInfo:
    path: Path
    version: str
    manifest_sha256: str | None
    cases: tuple[str, ...]


@dataclass(frozen=True)
class Selection:
    mode: str  # "quick" | "cases" | "full"
    cases: tuple[str, ...]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _verify_manifest(dataset: Path, manifest: Path) -> None:
    """Every file listed matches its digest and every file is listed."""
    listed: set[Path] = set()
    for lineno, line in enumerate(manifest.read_text().splitlines(), start=1):
        if not line.strip():
            continue
        digest, sep, rel = line.partition("  ")
        if not sep or not rel:
            raise HostRunnerError(f"{manifest}:{lineno}: malformed manifest line")
        target = (dataset / rel.removeprefix("./")).resolve()
        if dataset not in target.parents:
            raise HostRunnerError(f"{manifest}:{lineno}: path escapes the dataset: {rel}")
        if not target.is_file():
            raise HostRunnerError(f"{manifest}:{lineno}: listed file is missing: {rel}")
        if _sha256(target) != digest:
            raise HostRunnerError(f"{manifest}:{lineno}: checksum mismatch: {rel}")
        listed.add(target)
    present = {p.resolve() for p in dataset.rglob("*") if p.is_file() and p != manifest}
    unlisted = sorted(str(p.relative_to(dataset)) for p in present - listed)
    if unlisted:
        raise HostRunnerError(f"files not covered by {MANIFEST_NAME}: {', '.join(unlisted)}")


def default_dataset(module_file: str | Path = __file__, cwd: Path | None = None) -> Path:
    """The shipped ``dataset/public-v1`` of this repository's checkout.

    From a source tree (or an editable install) the checkout is two levels above
    this module. A regular install puts the module under site-packages, where no
    dataset is packaged, so the checkout is then taken to be the working directory
    (the root of this repository, where the workflow runs). Pass ``--dataset`` to
    name any other location.
    """
    in_tree = Path(module_file).resolve().parents[2] / DEFAULT_DATASET_RELPATH
    if in_tree.is_dir():
        return in_tree
    return (cwd or Path.cwd()) / DEFAULT_DATASET_RELPATH


def inspect_dataset(path: Path) -> DatasetInfo:
    """Validate a dataset directory and list its cases (sorted, as the harness does).

    The shipped ``public-v1`` must carry a nonempty ``MANIFEST.sha256``: a lost
    manifest would otherwise turn off integrity checking before a paid run. Any
    other dataset may omit it.
    """
    if path.is_symlink() or not path.is_dir():
        raise HostRunnerError(f"dataset directory not found: {path}")
    dataset = path.resolve()
    for entry in dataset.rglob("*"):
        if entry.is_symlink():
            raise HostRunnerError(f"dataset contains a symlink: {entry}")
    cases = tuple(
        sorted(p.name for p in dataset.iterdir() if p.is_dir() and not p.name.startswith("."))
    )
    if not cases:
        raise HostRunnerError(f"dataset has no case directories: {dataset}")
    manifest = dataset / MANIFEST_NAME
    # Checked before the manifest is verified: an emptied manifest would otherwise
    # fail there as "files not covered" and hide the actual cause.
    if dataset.name == DEFAULT_DATASET_NAME and (
        not manifest.is_file() or manifest.stat().st_size == 0
    ):
        raise HostRunnerError(
            f"{dataset.name} requires a nonempty {MANIFEST_NAME} to verify its contents"
        )
    digest = None
    if manifest.is_file():
        _verify_manifest(dataset, manifest)
        digest = _sha256(manifest)
    return DatasetInfo(path=dataset, version=dataset.name, manifest_sha256=digest, cases=cases)


def _resolve_case(requested: str, available: Sequence[str]) -> str:
    """An exact case directory name, or a key that prefixes exactly one of them."""
    if requested in available:
        return requested
    matches = [c for c in available if c.startswith(requested + "-")]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        raise HostRunnerError(f"case {requested!r} is ambiguous: {', '.join(matches)}")
    raise HostRunnerError(f"unknown case {requested!r}; available cases: {', '.join(available)}")


def resolve_selection(
    available: Sequence[str], *, quick_mode: bool, cases: Sequence[str] | None
) -> Selection:
    """Resolve the selection contract against the dataset, failing closed."""
    if quick_mode and cases is not None:
        raise HostRunnerError("--quick-mode and --cases are mutually exclusive")
    if not available:
        raise HostRunnerError("the dataset has no cases")
    if quick_mode:
        return Selection(mode="quick", cases=(available[0],))
    if cases is None:
        return Selection(mode="full", cases=tuple(available))
    if not cases:
        raise HostRunnerError("--cases needs at least one case id")
    resolved = [_resolve_case(c, available) for c in cases]
    duplicates = sorted({c for c in resolved if resolved.count(c) > 1})
    if duplicates:
        raise HostRunnerError(f"case selected more than once: {', '.join(duplicates)}")
    order = {c: i for i, c in enumerate(available)}
    return Selection(mode="cases", cases=tuple(sorted(resolved, key=order.__getitem__)))


def validate_run_id(run_id: str) -> str:
    # "." and ".." match the character class but are not a directory of their own.
    if not RUN_ID_RE.fullmatch(run_id) or run_id in (".", ".."):
        raise HostRunnerError(f"run id {run_id!r} does not match {RUN_ID_RE.pattern}")
    return run_id


def validate_eval_name(name: str) -> str:
    """The config's eval name becomes a directory under the runs root; keep it one segment."""
    if not _EVAL_NAME_RE.fullmatch(name) or name in (".", ".."):
        raise HostRunnerError(f"the eval config's name does not match {_EVAL_NAME_RE.pattern}")
    return name


def one_line(text: str) -> str:
    """Escape control characters, so text from a PR-controlled config stays on one log line.

    The Actions log parses ``::command::`` at the start of a line; no newline, no command.
    """
    return re.sub(r"[\x00-\x1f\x7f]", lambda m: repr(m.group())[1:-1], text)


def default_run_id(dataset_version: str, env: Mapping[str, str]) -> str:
    """``<dataset>-<run>-<attempt>`` under Actions, else ``<dataset>-<UTC timestamp>``.

    Prefixed with the dataset version so public-v1 runs form their own series.
    """
    run, attempt = env.get("GITHUB_RUN_ID"), env.get("GITHUB_RUN_ATTEMPT") or "1"
    if run:
        return f"{dataset_version}-{run}-{attempt}"
    return f"{dataset_version}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"


def default_run_url(env: Mapping[str, str]) -> str:
    server, repo, run = (
        env.get("GITHUB_SERVER_URL"),
        env.get("GITHUB_REPOSITORY"),
        env.get("GITHUB_RUN_ID"),
    )
    if not (server and repo and run):
        return "local"
    url = f"{server}/{repo}/actions/runs/{run}"
    attempt = env.get("GITHUB_RUN_ATTEMPT")
    return f"{url}/attempts/{attempt}" if attempt else url


def effective_parallelism(requested: int, case_count: int) -> int:
    """Never run more cases at once than there are cases (see module docstring).

    Every step runs through fullsend (``check_fullsend_runners``), one sandbox per
    case, so concurrent cases never share a ``/tmp``.
    """
    if requested < 1:
        raise HostRunnerError("--parallelism must be a positive integer")
    return max(1, min(requested, case_count))


# ── Checkouts and config ───────────────────────────────────────────────


def git_head(path: Path) -> str | None:
    """``git rev-parse HEAD`` of a checkout, or None when it is not one."""
    try:
        out = subprocess.run(
            ["git", "-C", str(path), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None
    sha = out.stdout.strip()
    return sha if out.returncode == 0 and sha else None


def check_strat_creator(checkout: Path, config: str) -> Path:
    """Return the absolute path of the base config inside the strat-creator checkout."""
    if not checkout.is_dir():
        raise HostRunnerError(f"strat-creator checkout not found: {checkout}")
    if Path(config).is_absolute() or ".." in Path(config).parts:
        raise HostRunnerError(f"--config must be relative to the checkout: {config}")
    path = checkout.resolve() / config
    if not path.is_file():
        raise HostRunnerError(
            "The target revision is not compatible with this eval pipeline: "
            f"the eval config {config} was not found in the strat-creator checkout. "
            "Update the target branch to include the expected eval assets."
        )
    return path


def check_harness(checkout: Path, expected_sha: str) -> tuple[Path, str]:
    """Return the harness scripts directory and the verified harness SHA."""
    scripts = checkout.resolve() / HARNESS_SCRIPTS
    missing = [s for s in _REQUIRED_SCRIPTS if not (scripts / s).is_file()]
    if missing:
        raise HostRunnerError(
            f"agent-eval-harness checkout {checkout} lacks {', '.join(missing)} "
            f"under {HARNESS_SCRIPTS}"
        )
    sha = git_head(checkout)
    if sha != expected_sha:
        raise HostRunnerError(
            f"agent-eval-harness checkout is at {sha or 'an unknown revision'}, "
            f"expected the pinned {PINNED_HARNESS_VERSION} ({expected_sha})"
        )
    return scripts, sha


def build_overlay(
    *, extends: str, dataset: Path, agent: str, synthesize_runner: bool
) -> dict[str, Any]:
    """The overlay mapping layered over the suite config.

    Always points ``dataset.path`` at ``dataset`` (absolute, so it is not resolved
    against the config's directory). With ``synthesize_runner`` it also carries the
    fullsend profile itself, mirroring epic-creator's ``eval/profiles/fullsend.yaml``.
    It never carries ``models``.
    """
    overlay: dict[str, Any] = {"extends": extends}
    if synthesize_runner:
        overlay["runner"] = {
            "type": "fullsend",
            "agent": agent,
            # fullsend resolves its forge from --forge, then config.yaml, then the
            # CI environment. The eval never contacts a forge; say github so the
            # auto-detection cannot pick another one.
            "extra_args": ["--forge", "github"],
        }
        overlay["execution"] = {"env": dict(_NEUTRALIZED_JIRA_ENV)}
    overlay["dataset"] = {"path": str(dataset)}
    return overlay


def _extends_chain(start: Path) -> set[Path]:
    """Every config file ``start`` extends, directly or transitively (resolved paths)."""
    chain: set[Path] = set()
    pending = [start.resolve()]
    visited: set[Path] = set()
    while pending:
        current = pending.pop()
        if current in visited:
            continue
        visited.add(current)
        try:
            data = yaml.safe_load(current.read_text())
        except (OSError, yaml.YAMLError) as exc:
            raise HostRunnerError(f"cannot read eval config {current}: {exc}") from None
        extends = data.get("extends") if isinstance(data, dict) else None
        for entry in extends if isinstance(extends, list) else [extends]:
            if isinstance(entry, str) and entry:
                parent = (current.parent / entry).resolve()
                chain.add(parent)
                pending.append(parent)
    return chain


def write_overlay(
    strat_creator: Path, base_config: Path, dataset: Path, agent: str, dest_dir: Path
) -> tuple[Path, str]:
    """Write the overlay into ``dest_dir``; return its path and the profile source.

    An upstream profile replaces the synthesized one only when it extends the
    selected ``base_config``; otherwise the run would evaluate a different suite
    than the one named (and recorded in provenance), so it is refused.
    """
    upstream = strat_creator.resolve() / UPSTREAM_PROFILE
    if upstream.is_file():
        if base_config.resolve() not in _extends_chain(upstream):
            raise HostRunnerError(
                f"{UPSTREAM_PROFILE} does not extend the selected config "
                f"{base_config.name}; "
                "select the config the profile extends, or make the profile extend it"
            )
        base, source, synthesize = upstream, f"upstream {UPSTREAM_PROFILE}", False
    else:
        base, source, synthesize = base_config, "synthesized", True
    # `extends:` must be relative to the overlay file (the harness rejects an
    # absolute one), so reach the checkout from the temp dir with a relative path.
    extends = os.path.relpath(base, Path(dest_dir).resolve())
    overlay = build_overlay(
        extends=extends, dataset=dataset, agent=agent, synthesize_runner=synthesize
    )
    path = dest_dir / "fullsend.yaml"
    path.write_text(yaml.safe_dump(overlay, sort_keys=False))
    return path, source


@dataclass(frozen=True)
class FullsendTarget:
    agent: str
    fullsend_dir: str


@dataclass(frozen=True)
class ConfigProbe:
    eval_name: str
    runner_types: tuple[str, ...]
    fullsend: tuple[FullsendTarget, ...]
    dataset_path: str


# Runs inside the harness interpreter: loads the merged config exactly as
# execute.py will (so a config the harness rejects fails here, before any
# spend) and reports what the orchestration needs to check.
_PROBE_SOURCE = """\
import sys
sys.path.insert(0, sys.argv[2])
import json
from agent_eval.config import EvalConfig
cfg = EvalConfig.from_yaml(sys.argv[1])
runners = [s.runner or cfg.runner for s in cfg.execution.steps] or [cfg.runner]
print(json.dumps({
    "eval_name": cfg.eval_name(),
    "runner_types": [r.type for r in runners],
    "fullsend": sorted(
        {(r.agent, r.fullsend_dir or ".fullsend") for r in runners if r.type == "fullsend"}
    ),
    "dataset_path": str(cfg.resolve_path(cfg.dataset.path)),
}))
"""


def resolve_interpreter(python: str) -> str:
    """Anchor a path-like interpreter to the invocation directory.

    Every harness step runs from a different directory (the probe from a temp
    dir, the pipeline from the strat-creator checkout), so a relative path such
    as ``.venv/bin/python`` would resolve against the wrong one. A bare name is
    resolved once through PATH (and left as given when it is not found).
    ``abspath`` rather than ``resolve``: a venv interpreter
    is a symlink and must keep its own path to find its site-packages.
    """
    separators = [sep for sep in (os.sep, os.altsep) if sep]
    if any(sep in python for sep in separators):
        return os.path.abspath(python)
    # Resolved once here: each step would otherwise repeat the lookup from its own
    # working directory and environment.
    found = shutil.which(python)
    return os.path.abspath(found) if found else python


def probe_config(
    python: str,
    harness: Path,
    overlay: Path,
    env: Mapping[str, str],
    stderr_log: Path | None = None,
) -> ConfigProbe:
    """Load the merged config with the pinned harness and report on it.

    The probe's stderr is arbitrary PR-controlled text, and the error reaches the
    Actions log (which parses ``::`` workflow commands), so it is never put in the
    error: with ``stderr_log`` it is written there instead, for the artifact.

    The strat-creator checkout is PR-controlled, so nothing in it may reach the
    probe's import path: the interpreter runs in isolated mode (``-I``: no current
    directory or script directory on ``sys.path``, ``PYTHON*`` variables ignored),
    from the trusted directory holding the overlay, and the only path added is
    the verified harness checkout.
    """
    probe_env = {k: v for k, v in env.items() if k != "PYTHONPATH"}
    try:
        result = subprocess.run(
            [python, "-I", "-c", _PROBE_SOURCE, str(overlay), str(harness.resolve())],
            cwd=overlay.parent,
            env=probe_env,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        raise HostRunnerError(
            f"cannot run the harness interpreter {python}: {exc.strerror}"
        ) from None
    if result.returncode != 0:
        where = ""
        if stderr_log is not None:
            stderr_log.parent.mkdir(parents=True, exist_ok=True)
            stderr_log.write_text(result.stderr.strip()[-4000:] + "\n")
            where = f"; its stderr is in {stderr_log}"
        raise HostRunnerError(
            f"the harness rejected the eval config (probe exit {result.returncode}){where}"
        )
    try:
        data = json.loads(result.stdout.strip().splitlines()[-1])
        return ConfigProbe(
            eval_name=str(data["eval_name"]),
            runner_types=tuple(str(t) for t in data["runner_types"]),
            fullsend=tuple(FullsendTarget(str(a), str(d)) for a, d in data["fullsend"]),
            dataset_path=str(data["dataset_path"]),
        )
    except (IndexError, KeyError, TypeError, ValueError) as exc:
        raise HostRunnerError(f"unreadable config probe output ({type(exc).__name__})") from None


def registered_fullsend_agents(fullsend_dir: Path) -> set[str]:
    """Agent names ``<fullsend_dir>/config.yaml`` registers (lower-cased).

    An entry matches by ``name`` or by its source file name without extension
    or ``#`` fragment, the way the harness matches ``runner.agent``; a disabled
    entry does not count.
    """
    config = fullsend_dir / "config.yaml"
    if not config.is_file():
        return set()
    data = yaml.safe_load(config.read_text()) or {}
    agents = data.get("agents") if isinstance(data, dict) else None
    names: set[str] = set()
    for entry in agents if isinstance(agents, list) else []:
        if not isinstance(entry, dict) or entry.get("enabled") is False:
            continue
        name = entry.get("name")
        if isinstance(name, str) and name:
            names.add(name.lower())
        source = entry.get("source")
        if isinstance(source, str) and source:
            names.add(Path(source.split("#", 1)[0]).stem.lower())
    return names


def check_fullsend_agents(strat_creator: Path, targets: Sequence[FullsendTarget]) -> None:
    """Fail closed when the merged config names a fullsend agent the checkout lacks."""
    if not targets:
        raise HostRunnerError(
            "the merged eval config does not use the fullsend runner; "
            "the public lane runs the suite through fullsend only"
        )
    root = strat_creator.resolve()
    for target in targets:
        fullsend_dir = root / target.fullsend_dir
        if target.agent.lower() not in registered_fullsend_agents(fullsend_dir):
            raise HostRunnerError(
                f"fullsend agent {target.agent!r} is not registered in "
                f"{target.fullsend_dir}/config.yaml of the strat-creator checkout. "
                "The fullsend runner executes the suite through an agent package "
                "that strat-creator must ship (see epic-creator's "
                ".fullsend/epic-creator/epic-creator-eval.yaml); pass --fullsend-agent "
                "to name a different one."
            )


def check_fullsend_runners(runner_types: Sequence[str]) -> None:
    """Fail closed unless every effective execution-step runner is fullsend.

    A step left on any other runner would execute evaluated skills on this host
    (outside a fullsend sandbox, and sharing ``/tmp`` between concurrent cases).
    """
    host_side = sorted({t for t in runner_types if t != "fullsend"})
    if host_side:
        raise HostRunnerError(
            f"the merged eval config runs step(s) with runner(s) {', '.join(host_side)}; "
            "the public lane runs the suite through fullsend only"
        )


def child_env(base: Mapping[str, str], runs_root: Path, harness: Path) -> dict[str, str]:
    """The environment for harness subprocesses.

    Credentials scrubbed, runs dir set, and the verified harness checkout first on
    ``PYTHONPATH`` — so the steps import the ``agent_eval`` that ``check_harness``
    pinned, not one that happens to be installed in the interpreter's environment.
    """
    env = {
        k: v
        for k, v in base.items()
        if k not in _SCRUBBED_ENV_KEYS and not k.startswith(_SCRUBBED_ENV_PREFIXES)
    }
    env["AGENT_EVAL_RUNS_DIR"] = str(runs_root)
    inherited = env.get("PYTHONPATH")
    env["PYTHONPATH"] = (
        f"{harness.resolve()}{os.pathsep}{inherited}" if inherited else str(harness.resolve())
    )
    return env


def ensure_new_run_dir(run_dir: Path) -> None:
    if run_dir.exists() or run_dir.is_symlink():
        raise HostRunnerError(
            f"run directory already exists: {run_dir}; refusing to mix two runs in it"
        )


# ── Pipeline ───────────────────────────────────────────────────────────

CommandRunner = Callable[..., tuple[int, str]]


def run_command(
    cmd: Sequence[str], *, cwd: Path, env: Mapping[str, str], capture: bool = False
) -> tuple[int, str]:
    """Run one harness step; stream its output unless ``capture`` (stdout only)."""
    print(f"+ {shlex.join(cmd)}", flush=True)
    try:
        if capture:
            result = subprocess.run(
                list(cmd), cwd=cwd, env=dict(env), stdout=subprocess.PIPE, text=True, check=False
            )
            return result.returncode, result.stdout or ""
        return subprocess.run(list(cmd), cwd=cwd, env=dict(env), check=False).returncode, ""
    except OSError as exc:
        # An interpreter that cannot start is a failed step, not a traceback.
        print(f"ERROR: cannot start the step: {exc.strerror}", file=sys.stderr, flush=True)
        return 127, ""


@dataclass
class Plan:
    python: str
    scripts: Path
    strat_creator: Path
    overlay: Path
    run_id: str
    run_dir: Path
    selection: Selection
    parallelism: int
    env: dict[str, str]
    baseline_id: str | None = None


@dataclass
class PipelineResult:
    exit_code: int
    judged: bool
    steps: dict[str, int] = field(default_factory=dict)
    note: str = ""
    judge_failures: list[str] = field(default_factory=list)


def has_case_results(run_dir: Path) -> bool:
    """True when at least one case wrote ``cases/<id>/run_result.json``."""
    cases = run_dir / "cases"
    if cases.is_symlink() or not cases.is_dir():
        return False
    return any(
        (c / "run_result.json").is_file() and not (c / "run_result.json").is_symlink()
        for c in cases.iterdir()
        if c.is_dir() and not c.is_symlink()
    )


def _first_failure(*codes: int) -> int:
    return next((c for c in codes if c != 0), 0)


def parse_workspace(stdout: str) -> str | None:
    """The workspace directory ``workspace.py --json`` reported, or None if unusable.

    The whole output is tried first (the harness may pretty-print), then its last
    line (a banner may precede the JSON). It must be an existing directory: the
    value goes straight into the next steps' argv.
    """
    text = stdout.strip()
    lines = text.splitlines()
    for candidate in (text, lines[-1] if len(lines) > 1 else ""):
        try:
            data = json.loads(candidate)
        except ValueError:
            continue
        workspace = data.get("workspace") if isinstance(data, dict) else None
        if isinstance(workspace, str) and workspace and Path(workspace).is_dir():
            return workspace
    return None


_MAX_REPORTED_FAILURES = 50


def find_silent_judge_failures(summary: Path) -> list[str]:
    """Judges that produced no verdict although the scoring step succeeded.

    The 2026-08-11 failure mode: an agent judge erroring on every sample (zero turns,
    zero cost) leaves ``n/a`` in ``summary.yaml`` while every step exits zero. Flags
    any value of ``n/a``, any mapping carrying a truthy ``error``, and any mapping
    whose ``errors`` count reaches its ``samples`` count. The summary's schema is
    not pinned here, so this is a heuristic over the whole document; names come
    from a PR-controlled config and are reduced to ``[A-Za-z0-9._-]``.
    """
    if summary.is_symlink() or not summary.is_file():
        return ["summary.yaml: missing"]
    try:
        data = yaml.safe_load(summary.read_text())
    except (OSError, yaml.YAMLError):
        return ["summary.yaml: unreadable"]
    found: list[str] = []

    def walk(node: object, path: str) -> None:
        if len(found) >= _MAX_REPORTED_FAILURES:
            return
        label = re.sub(r"[^A-Za-z0-9._-]", "_", path)[:200] or "summary"
        if isinstance(node, Mapping):
            samples, errors = node.get("samples"), node.get("errors")
            if node.get("error") or (
                isinstance(samples, int)
                and isinstance(errors, int)
                and not isinstance(samples, bool)
                and samples > 0
                and errors >= samples
            ):
                found.append(label)
            for key, value in node.items():
                walk(value, f"{path}.{key}" if path else str(key))
        elif isinstance(node, list):
            for index, value in enumerate(node):
                walk(value, f"{path}[{index}]")
        elif isinstance(node, str) and node.strip().lower() == "n/a":
            found.append(label)

    walk(data, "")
    return found


def run_pipeline(plan: Plan, run_cmd: CommandRunner = run_command) -> PipelineResult:
    """workspace → execute → collect → score judges → report, with epic's semantics."""
    py, scripts, cfg, run_id = plan.python, plan.scripts, str(plan.overlay), plan.run_id

    def step(name: str, args: list[str], capture: bool = False) -> tuple[int, str]:
        print(f"--- {name} ---", flush=True)
        rc, out = run_cmd(
            [py, str(scripts / f"{name}.py"), *args],
            cwd=plan.strat_creator,
            env=plan.env,
            capture=capture,
        )
        return rc, out

    steps: dict[str, int] = {}
    ws_args = ["--config", cfg, "--run-id", run_id, "--json"]
    if plan.selection.mode != "full":
        ws_args += ["--cases", *plan.selection.cases]
    steps["workspace"], out = step("workspace", ws_args, capture=True)
    workspace = parse_workspace(out) if steps["workspace"] == 0 else None
    if not workspace:
        if out.strip():
            print(f"workspace.py stdout: {one_line(out.strip()[-2000:])}", flush=True)
        reason = (
            f"workspace.py exited {steps['workspace']}"
            if steps["workspace"]
            else "workspace.py reported no usable workspace directory"
        )
        return PipelineResult(
            exit_code=steps["workspace"] or 1,
            judged=False,
            steps=steps,
            note=f"{reason}; nothing ran",
        )

    # No --skill: execution.steps in the config drives the per-step targets.
    steps["execute"], _ = step(
        "execute",
        [
            "--config",
            cfg,
            "--workspace",
            workspace,
            "--run-id",
            run_id,
            "--parallelism",
            str(plan.parallelism),
        ],
    )
    # Whether the run is empty is decided from what *execution* wrote, before
    # collection: a collector that writes result files must not be able to turn an
    # empty run into a judged one.
    empty = not has_case_results(plan.run_dir)
    # Collect even after a failed execution: partial runs are still judged, and
    # an empty one is still worth its diagnostics.
    steps["collect"], _ = step(
        "collect", ["--config", cfg, "--workspace", workspace, "--run-id", run_id]
    )
    if empty:
        return PipelineResult(
            exit_code=_first_failure(steps["execute"], steps["collect"]) or EMPTY_RUN_EXIT,
            judged=False,
            steps=steps,
            note="no case wrote run_result.json; collected for diagnostics, not judged",
        )
    if steps["collect"]:
        return PipelineResult(
            exit_code=_first_failure(steps["execute"], steps["collect"]),
            judged=False,
            steps=steps,
            note="collect failed; its results are incomplete, so the run was not judged",
        )

    print("--- score (judges) ---", flush=True)
    steps["judges"], _ = run_cmd(
        [
            py,
            str(scripts / "score.py"),
            "judges",
            "--run-id",
            run_id,
            "--config",
            cfg,
            "--parallelism",
            str(plan.parallelism),
        ],
        cwd=plan.strat_creator,
        env=plan.env,
        capture=False,
    )
    report_args = ["--run-id", run_id, "--config", cfg]
    if plan.baseline_id:
        report_args += ["--baseline", plan.baseline_id]
    steps["report"], _ = step("report", report_args)
    # Judge failures that left every step green are only visible in the summary.
    failures = (
        find_silent_judge_failures(plan.run_dir / "summary.yaml") if steps["report"] == 0 else []
    )
    notes = []
    if steps["judges"]:
        notes.append("threshold FAIL or judge error")
    if failures:
        notes.append(
            f"{len(failures)} judge result(s) have no verdict (n/a or errored on every "
            f"sample); see judge_failures in {PROVENANCE_NAME} — a green run is not a "
            "healthy one"
        )
    return PipelineResult(
        exit_code=_first_failure(
            steps["execute"], steps["collect"], steps["judges"], steps["report"]
        ),
        judged=True,
        steps=steps,
        note="; ".join(notes),
        judge_failures=failures,
    )


def write_provenance(run_dir: Path, fields: Mapping[str, object]) -> Path:
    run_dir.mkdir(parents=True, exist_ok=True)
    path = run_dir / PROVENANCE_NAME
    path.write_text("".join(f"{k}: {v}\n" for k, v in fields.items()))
    return path


# ── CLI ────────────────────────────────────────────────────────────────


def _positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not an integer: {value!r}") from None
    if number < 1:
        raise argparse.ArgumentTypeError(f"must be a positive integer: {value!r}")
    return number


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m strat_creator_eval.host_runner",
        description="Run the strat-creator eval on this host through fullsend.",
    )
    parser.add_argument(
        "--strat-creator", type=Path, help="strat-creator checkout at the revision under test"
    )
    parser.add_argument(
        "--harness", type=Path, help=f"agent-eval-harness checkout ({PINNED_HARNESS_VERSION})"
    )
    parser.add_argument(
        "--dataset",
        type=Path,
        default=None,
        help=f"dataset directory (default: this repository's {DEFAULT_DATASET_RELPATH})",
    )
    parser.add_argument(
        "--config",
        default=DEFAULT_CONFIG,
        help=f"eval config, relative to the strat-creator checkout (default: {DEFAULT_CONFIG})",
    )
    which = parser.add_mutually_exclusive_group()
    which.add_argument(
        "--quick-mode", action="store_true", help="run the first case of the dataset only"
    )
    which.add_argument(
        "--cases",
        nargs="*",
        default=None,
        metavar="ID",
        help="run these cases (directory names, or their unique key prefix)",
    )
    parser.add_argument(
        "--parallelism",
        type=_positive_int,
        default=DEFAULT_PARALLELISM,
        help=f"max cases executing concurrently (default: {DEFAULT_PARALLELISM})",
    )
    parser.add_argument(
        "--baseline-run",
        type=Path,
        default=None,
        help="downloaded artifact of a previous run, compared against in the report",
    )
    parser.add_argument("--run-id", default=None, help="run id (default: derived)")
    parser.add_argument(
        "--runs-dir",
        type=Path,
        default=None,
        help="results root (default: $AGENT_EVAL_RUNS_DIR, else <strat-creator>/eval/runs)",
    )
    parser.add_argument(
        "--fullsend-agent",
        default=DEFAULT_FULLSEND_AGENT,
        help="fullsend agent for a synthesized profile (default: %(default)s)",
    )
    parser.add_argument(
        "--python",
        default=sys.executable,
        help="interpreter of the harness environment (default: this one)",
    )
    parser.add_argument("--run-url", default=None, help="URL recorded in provenance.txt")
    parser.add_argument(
        "--fullsend-version",
        default=None,
        help="fullsend version recorded in provenance.txt (the workflow passes "
        "$(fullsend --version))",
    )
    parser.add_argument(
        "--expected-harness-sha", default=PINNED_HARNESS_SHA, help=argparse.SUPPRESS
    )
    parser.add_argument(
        "--validate-only",
        action="store_true",
        help="validate and exit before creating a run directory or running any pipeline step "
        "(with both checkouts: full offline preflight, including the config probe)",
    )
    return parser


def main(argv: Sequence[str] | None = None, *, run_cmd: CommandRunner = run_command) -> int:
    args = build_parser().parse_args(argv)
    env = dict(os.environ)
    try:
        return _main(args, env, run_cmd)
    except (HostRunnerError, baseline_mod.BaselineError) as exc:
        print(f"ERROR: {one_line(str(exc))}", file=sys.stderr, flush=True)
        return VALIDATION_EXIT


def _main(args: argparse.Namespace, env: dict[str, str], run_cmd: CommandRunner) -> int:
    # 1. Selection — nothing but this repository's dataset is needed, so the
    #    workflow can run it before any credential step.
    dataset = inspect_dataset(args.dataset or default_dataset())
    selection = resolve_selection(dataset.cases, quick_mode=args.quick_mode, cases=args.cases)
    run_id = validate_run_id(args.run_id or default_run_id(dataset.version, env))
    # Fully validated here (missing, ambiguous, symlinked), not after the checkouts.
    located = baseline_mod.locate_run(args.baseline_run) if args.baseline_run else None
    print(
        f"Selection: {selection.mode}, {len(selection.cases)} of {len(dataset.cases)} "
        f"case(s) from {dataset.version}; run id {run_id}",
        flush=True,
    )
    for case in selection.cases:
        print(f"  {case}", flush=True)
    if args.validate_only and (args.strat_creator is None) != (args.harness is None):
        # Exactly one checkout given is never intentional: quietly downgrading
        # to selection-only would turn the workflow's gate back into a partial
        # one whose failures surface only after authentication.
        missing = "--harness" if args.strat_creator is not None else "--strat-creator"
        raise HostRunnerError(
            f"--validate-only needs both checkouts or neither ({missing} is missing)"
        )
    if args.validate_only and args.strat_creator is None:
        # Selection and baseline only: without checkouts there is nothing
        # else to validate. The workflow's gate passes both checkouts, so it
        # gets the full preflight below instead.
        print(
            "Validation passed (--validate-only: nothing run; selection and "
            "baseline validated, no checkouts given so the config and agent "
            "registration were not probed)",
            flush=True,
        )
        return 0

    # 2. Checkouts.
    if args.strat_creator is None or args.harness is None:
        raise HostRunnerError("--strat-creator and --harness are required to run")
    strat_creator = args.strat_creator.resolve()
    base_config = check_strat_creator(strat_creator, args.config)
    scripts, harness_sha = check_harness(args.harness, args.expected_harness_sha)
    strat_creator_sha = git_head(strat_creator) or "unknown"

    runs_root = (
        args.runs_dir
        or (Path(env["AGENT_EVAL_RUNS_DIR"]) if env.get("AGENT_EVAL_RUNS_DIR") else None)
        or strat_creator / "eval" / "runs"
    )
    runs_root = runs_root.resolve()
    harness_env = child_env(env, runs_root, args.harness)
    python = resolve_interpreter(args.python)

    with tempfile.TemporaryDirectory(prefix="strat-creator-eval-profile-") as tmp:
        # 3. Config: overlay, then let the pinned harness load the merged result.
        overlay, profile_source = write_overlay(
            strat_creator, base_config, dataset.path, args.fullsend_agent, Path(tmp)
        )
        probe = probe_config(
            python,
            args.harness,
            overlay,
            harness_env,
            stderr_log=runs_root / f"{run_id}.config-probe-stderr.txt",
        )
        if Path(probe.dataset_path).resolve() != dataset.path:
            # The configured path is PR-controlled text; do not echo it.
            raise HostRunnerError(
                f"the merged config does not read its dataset from {dataset.path}"
            )
        check_fullsend_runners(probe.runner_types)
        check_fullsend_agents(strat_creator, probe.fullsend)
        parallelism = effective_parallelism(args.parallelism, len(selection.cases))

        if args.validate_only:
            # The full pre-credential preflight: dataset selection, baseline
            # artifact, checkout compatibility, harness pin, merged-config
            # shape (probed with the pinned harness), fullsend-only runners,
            # and agent registration. Nothing has been spent and no
            # credentials are needed for any of it.
            print(
                "Validation passed (--validate-only: nothing run; selection, "
                "baseline, config shape, and fullsend agent registration all "
                "verified)",
                flush=True,
            )
            return 0

        # 4. Run directory and baseline — the last checks before spend.
        eval_runs_dir = runs_root / validate_eval_name(probe.eval_name)
        run_dir = eval_runs_dir / run_id
        ensure_new_run_dir(run_dir)
        baseline_id = None
        if located is not None:
            baseline_id = baseline_mod.stage(located, eval_runs_dir, run_id)
            print(f"Baseline: {baseline_id} (from {located})", flush=True)

        print(
            f"Running {run_id} with {profile_source} fullsend profile, "
            f"parallelism {parallelism}; results under {runs_root}",
            flush=True,
        )
        plan = Plan(
            python=python,
            scripts=scripts,
            strat_creator=strat_creator,
            overlay=overlay,
            run_id=run_id,
            run_dir=run_dir,
            selection=selection,
            parallelism=parallelism,
            env=harness_env,
            baseline_id=baseline_id,
        )
        result = PipelineResult(exit_code=1, judged=False, note="interrupted")
        try:
            result = run_pipeline(plan, run_cmd)
        finally:
            if baseline_id is not None:
                # Keep the uploaded runs dir to this run alone, so its artifact
                # can itself serve as the next --baseline-run.
                baseline_mod.unstage(eval_runs_dir, baseline_id)
            run_dir.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(overlay, run_dir / PROFILE_COPY_NAME)
            write_provenance(
                run_dir,
                {
                    "run_id": run_id,
                    "run_url": args.run_url or default_run_url(env),
                    "strat_creator_sha": strat_creator_sha,
                    "harness_version": PINNED_HARNESS_VERSION,
                    "harness_sha": harness_sha,
                    "dataset_version": dataset.version,
                    "dataset_manifest_sha256": dataset.manifest_sha256 or "none",
                    "config": args.config,
                    "fullsend_profile": profile_source,
                    "fullsend_agents": " ".join(t.agent for t in probe.fullsend),
                    "selection": selection.mode,
                    "cases": " ".join(selection.cases),
                    "parallelism_requested": args.parallelism,
                    "parallelism_effective": parallelism,
                    "judges_parallelism": parallelism,
                    "fullsend_version": one_line(args.fullsend_version or "unknown"),
                    "baseline_run": baseline_id or "none",
                    "judged": str(result.judged).lower(),
                    "judge_failures": " ".join(result.judge_failures) or "none",
                    "steps": " ".join(f"{k}={v}" for k, v in result.steps.items()),
                    "exit_code": result.exit_code,
                },
            )
    if result.note:
        print(f"NOTE: {result.note}", flush=True)
    print(f"--- Eval complete: {run_id} (exit {result.exit_code}) ---", flush=True)
    return result.exit_code


if __name__ == "__main__":
    sys.exit(main())
