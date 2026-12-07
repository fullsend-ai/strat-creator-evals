"""Locate and stage a previous run so ``report.py --baseline`` can compare against it.

``report.py`` resolves ``--baseline <id>`` as ``$AGENT_EVAL_RUNS_DIR/<eval-name>/<id>``,
so a baseline only works once a previous run's directory sits next to the new
one. In the public lane that previous run arrives as a downloaded workflow
artifact — an uploaded ``AGENT_EVAL_RUNS_DIR``, i.e. ``<eval-name>/<run-id>/…`` —
which this module finds and copies into place.

The artifact is untrusted input: it was produced by a run of PR-controlled
skills. So nothing in it may be a symlink (a link could point the report, or
the copy, at a host file), and it must contain exactly one run — guessing
between two would compare against whichever happened to sort first.
"""

from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

# The run-id rule the harness enforces (agent_eval.run_location.RUN_ID_PATTERN).
# Leading alphanumeric: an id starting with "-" would read as an option downstream.
RUN_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")

# A run directory is the one holding the run-level result and the judges' summary.
# Per-case directories carry a run_result.json too, but never a summary.yaml.
_RUN_MARKERS = ("run_result.json", "summary.yaml")


class BaselineError(ValueError):
    """The baseline artifact cannot be located or staged safely."""


def reject_symlinks(root: Path) -> None:
    """Raise if ``root`` or anything below it is a symlink."""
    if root.is_symlink():
        raise BaselineError(f"baseline path is a symlink: {root}")
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        for name in (*dirnames, *filenames):
            entry = Path(dirpath) / name
            if entry.is_symlink():
                raise BaselineError(f"baseline artifact contains a symlink: {entry}")


def _is_run_dir(path: Path) -> bool:
    return all((path / marker).is_file() for marker in _RUN_MARKERS)


def locate_run(root: Path) -> Path:
    """Return the single run directory inside a downloaded baseline artifact."""
    if not root.is_dir():
        raise BaselineError(f"baseline directory not found: {root}")
    reject_symlinks(root)
    candidates = [p for p in (root, *root.rglob("*")) if p.is_dir() and _is_run_dir(p)]
    # Keep the outermost: anything nested inside a run is part of that run.
    outermost = [p for p in candidates if not any(c in p.parents for c in candidates)]
    if not outermost:
        raise BaselineError(
            f"no run found under {root}: expected a directory holding {' and '.join(_RUN_MARKERS)}"
        )
    if len(outermost) > 1:
        found = ", ".join(str(p.relative_to(root)) for p in sorted(outermost))
        raise BaselineError(f"more than one run found under {root}: {found}")
    return outermost[0]


def stage(run: Path, eval_runs_dir: Path, current_run_id: str) -> str:
    """Copy ``run`` into ``eval_runs_dir`` (``$AGENT_EVAL_RUNS_DIR/<eval-name>``).

    Returns the baseline id to hand to ``report.py --baseline``. Refuses a run
    whose id is the current run's (the report would compare a run with itself,
    and the copy would occupy the directory the new run needs) and refuses to
    overwrite an existing directory.
    """
    baseline_id = run.name
    if not RUN_ID_RE.fullmatch(baseline_id) or baseline_id in (".", ".."):
        raise BaselineError(f"baseline run id {baseline_id!r} does not match {RUN_ID_RE.pattern}")
    if baseline_id == current_run_id:
        raise BaselineError(f"baseline run id {baseline_id!r} is the current run id")
    dest = eval_runs_dir / baseline_id
    if dest.exists() or dest.is_symlink():
        raise BaselineError(f"baseline destination already exists: {dest}")
    reject_symlinks(run)
    eval_runs_dir.mkdir(parents=True, exist_ok=True)
    shutil.copytree(run, dest, symlinks=True)
    return baseline_id


def unstage(eval_runs_dir: Path, baseline_id: str) -> None:
    """Remove the copy ``stage`` made, once the report has been written.

    The runs directory is uploaded as the run's artifact; leaving the baseline in
    it would put two runs in that artifact, which ``locate_run`` rejects as
    ambiguous when the artifact is used as the next baseline.
    """
    dest = eval_runs_dir / baseline_id
    if dest.is_symlink():
        dest.unlink()
    elif dest.is_dir():
        shutil.rmtree(dest, ignore_errors=True)
