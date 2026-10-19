"""Splitting cases across sandboxes, and merging what they produce back.

Sharding works here because the harness's output layout is per-case
directories: ``collect.py`` writes ``<run>/cases/<case_id>/…`` and
``score.py`` finds cases by scanning ``<run>/cases``. Shards therefore
produce disjoint subtrees that union without conflict, and scoring a merged
run is indistinguishable from scoring a serial one.

The one file that is not per-case is ``run_result.json``, the run-level
aggregate ``execute.py`` writes. score.py reads it for execution metadata, so
it has to be recombined rather than picked from one shard — that is what
:func:`merge_run_results` does.

Everything in this module is pure: no subprocess, no sandbox. That is
deliberate, because the merge arithmetic is the part worth testing and the
subprocess orchestration is the part that can only be tested by running it.
"""

from __future__ import annotations

import json
import os
import shutil
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

# Fields that are a straight sum across shards.
_SUMMED = ("duration_s", "cost_usd", "num_turns")


def split_cases(cases: Sequence[str], shards: int) -> list[list[str]]:
    """Deal cases round-robin into at most ``shards`` non-empty groups.

    Round-robin rather than contiguous slices: cases are sorted by ticket key,
    so contiguous slicing would put any ordering-correlated cost (an epic whose
    cases are all large, say) entirely on one shard. Round-robin spreads it.

    Never returns empty groups — asking for more shards than cases gives one
    shard per case, so the caller does not provision a sandbox with nothing
    to do.
    """
    if shards < 1:
        raise ValueError("shards must be >= 1")
    width = min(shards, len(cases))
    if width == 0:
        return []
    groups: list[list[str]] = [[] for _ in range(width)]
    for index, case in enumerate(cases):
        groups[index % width].append(case)
    return groups


def plan_shards(cases: Sequence[str] | None, shards: int) -> list[list[str] | None]:
    """Return one case group per sandbox to provision.

    This is the single place the width is decided, so the awkward cases are
    decided once:

    - ``cases is None`` means "every case in the dataset" — the harness's own
      default, where the names were never enumerated. There is nothing to
      split, so it stays one sandbox whatever was asked for.
    - More shards than cases caps at one case per sandbox. A sandbox with no
      cases is provisioning cost and disk for no work.
    - Quick mode needs no special handling: it resolves to one case, so it
      lands on the cap above and runs in a single sandbox.

    Never returns an empty list, so the caller always has a primary sandbox to
    score in — ``split_cases([], n)`` returns ``[]``, and reaching that would
    leave ``sandboxes[0]`` with nothing to index.
    """
    if shards < 1:
        raise ValueError("shards must be >= 1")
    if not cases or shards == 1:
        return [list(cases) if cases else None]
    return list(split_cases(cases, shards))


def reject_symlinks(root: Path) -> None:
    """Refuse a downloaded tree that contains a symlink, including at its root.

    This runs on the HOST, over a tree the in-sandbox agent wrote. The agent is
    executing PR-controlled skills and is in scope as an adversary — agentic-ci
    makes the same assumption when it rebuilds a downloaded run directory
    (``backends/openshell/__init__.py`` ``_reclaim_run_dir``).

    Without this, ``shutil.copytree``'s default ``symlinks=False`` *follows* a
    link and copies the bytes at its target, with the host's privileges and the
    host's filesystem. The merged tree then goes to two places that make that
    fatal: ``workspace/eval-results/``, published as a job artifact, and back
    into the primary sandbox, where judges and the summary step run with network
    egress. An absolute link is enough — the target needs no relationship to the
    project directory, so relocating a secret does not help; a link to
    ``/proc/self/environ`` would lift the whole job environment, CI_JOB_TOKEN
    included.

    The root check is not redundant with the walk, and the distinction is the
    whole reason this takes a tree rather than a case directory. ``Path.is_dir``
    follows links, so a symlinked ``cases/<id>`` passes a directory filter;
    ``rglob`` never yields the root it was called on, so a walk starting there
    sees only the target's own (regular) contents and finds nothing to reject;
    and ``copytree`` resolves its *source* root unconditionally — ``symlinks=True``
    governs only links met during the walk. All three follow the link, so
    ``cases/exfil -> /tmp/secure_files`` lands the key in the merged run with
    every individual guard behaving as documented.

    ``os.walk`` defaults to ``followlinks=False``, so a symlinked directory is
    reported and not descended into.

    Rejecting rather than skipping, because a symlink here is not something a
    well-behaved eval produces, and a silent drop is how the matching hole in
    this pipeline stayed open: see the ``|| echo`` guards removed in the same
    change.
    """
    if root.is_symlink():
        raise ValueError(
            f"{root.name!r} is itself a symlink (-> {os.readlink(root)}); refusing to "
            "read agent-written output whose root would be dereferenced"
        )
    for dirpath, dirnames, filenames in os.walk(root):
        for name in sorted(dirnames) + sorted(filenames):
            entry = os.path.join(dirpath, name)
            if os.path.islink(entry):
                raise ValueError(
                    f"{os.path.relpath(entry, root)} under {root.name!r} is a symlink "
                    f"(-> {os.readlink(entry)}); refusing to merge agent-written output "
                    "that could be dereferenced into the artifact"
                )


def merge_case_dirs(shard_runs: Sequence[Path], destination: Path) -> list[str]:
    """Copy every shard's ``cases/<case_id>`` into one run directory.

    Returns the case IDs merged, in sorted order. A case present in more than
    one shard is a bug in the split rather than something to resolve here, so
    it raises instead of silently letting one shard win.

    ``symlinks=True`` belt-and-braces the reject_symlinks() check above: the
    check is what fails the run, but should a future path reach copytree without
    it, links are copied as links rather than resolved.
    """
    cases_dest = destination / "cases"
    cases_dest.mkdir(parents=True, exist_ok=True)

    merged: list[str] = []
    for shard_run in shard_runs:
        shard_cases = shard_run / "cases"
        # is_dir() follows links, so check before trusting it.
        if shard_cases.is_symlink():
            raise ValueError(
                f"{shard_run.name!r} has a symlinked cases/ directory "
                f"(-> {os.readlink(shard_cases)}); refusing to merge it"
            )
        if not shard_cases.is_dir():
            continue
        for case_dir in sorted(d for d in shard_cases.iterdir() if d.is_dir()):
            target = cases_dest / case_dir.name
            if target.exists():
                raise ValueError(f"case {case_dir.name!r} was produced by more than one shard")
            reject_symlinks(case_dir)
            shutil.copytree(case_dir, target, symlinks=True)
            merged.append(case_dir.name)
    return sorted(merged)


def merge_run_results(shard_results: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Combine per-shard ``run_result.json`` payloads into one.

    Costs, durations, turns and token counts add up. ``per_case`` is a mapping
    of case_id to record, so shards union into it, and ``num_cases`` is
    recounted from that rather than summed — a shard whose own count disagrees
    with its case list cannot corrupt the total.

    ``wall_clock_s`` is the **maximum**, not the sum: the shards ran
    concurrently, so summing would report the serial time the sharding exists
    to avoid and make every future comparison meaningless.

    The exit code is the worst across shards — one shard failing has to fail
    the run, or sharding would launder failures into green.
    """
    live = [r for r in shard_results if r]
    if not live:
        return {}

    merged: dict[str, Any] = dict(live[0])

    for field in _SUMMED:
        values = _numbers(live, field)
        merged[field] = round(sum(values), 2) if values else None

    wall_clocks = _numbers(live, "wall_clock_s")
    merged["wall_clock_s"] = max(wall_clocks) if wall_clocks else None

    # per_case is a MAPPING of case_id -> record, not a list. execute.py builds
    # it as `case_results = {}` keyed by case id, and score.py reads it as
    # `meta.get("per_case", {}).get(case_id, {})`. Merging it as a list makes
    # every lookup fail with `'list' object has no attribute 'get'`. The eval
    # job deliberately does not re-raise the eval's exit code, so preserve the
    # mapping here rather than relying on job status to expose the error.
    per_case: dict[str, Any] = {}
    for result in live:
        entries = result.get("per_case")
        if isinstance(entries, dict):
            per_case.update(entries)
    merged["per_case"] = per_case
    merged["num_cases"] = len(per_case)

    merged["token_usage"] = _merge_counters(r.get("token_usage") for r in live)
    merged["per_model_turns"] = _merge_counters(r.get("per_model_turns") for r in live)
    merged["per_model_usage"] = _merge_nested_counters(r.get("per_model_usage") for r in live)

    exits = [r["exit_code"] for r in live if isinstance(r.get("exit_code"), int)]
    if exits:
        merged["exit_code"] = max(exits)

    merged["shards"] = len(live)
    return merged


def _numbers(results: Sequence[dict[str, Any]], field: str) -> list[float]:
    """Every numeric value of ``field`` across the shards that reported one."""
    return [r[field] for r in results if isinstance(r.get(field), int | float)]


def _merge_counters(dicts: Any) -> dict[str, Any] | None:
    """Sum flat ``{name: number}`` mappings, ignoring absent ones."""
    total: dict[str, Any] = {}
    for entry in dicts:
        if not isinstance(entry, dict):
            continue
        for key, value in entry.items():
            if isinstance(value, int | float):
                total[key] = total.get(key, 0) + value
    return total or None


def _merge_nested_counters(dicts: Any) -> dict[str, Any] | None:
    """Sum ``{model: {name: number}}`` mappings, ignoring absent ones."""
    total: dict[str, dict[str, Any]] = {}
    for entry in dicts:
        if not isinstance(entry, dict):
            continue
        for model, counters in entry.items():
            if not isinstance(counters, dict):
                continue
            bucket = total.setdefault(model, {})
            for key, value in counters.items():
                if isinstance(value, int | float):
                    bucket[key] = bucket.get(key, 0) + value
    return total or None


def load_run_result(run_dir: Path) -> dict[str, Any]:
    """Read a shard's run_result.json, or {} if it never wrote one."""
    path = run_dir / "run_result.json"
    if not path.is_file():
        return {}
    try:
        loaded = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return {}
    return loaded if isinstance(loaded, dict) else {}
