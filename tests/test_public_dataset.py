"""Structural validation of the shipped public dataset (dataset/public-v1).

The public dataset is a redacted copy of the internal curated anchor set.
These tests pin its shape so that a bad regeneration or an accidental edit
of a released version is caught before merge: the manifest must verify, the
case set must be exactly the 24 public-v1 anchors with the 7-file structure,
and the identifiers must stay inside the synthetic 90xx range (anything else
would mean an internal ticket key leaked into the public copy).
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import yaml

DATASET_DIR = Path(__file__).resolve().parents[1] / "dataset" / "public-v1"

EXPECTED_CASES = {f"RHAIRFE-90{n:02d}" for n in range(1, 25)}

EXPECTED_FILES = {
    "input.yaml",
    "rfe-original.md",
    "rfe-comments.md",
    "stub.md",
    "reference/strategy.md",
    "reference/scores.yaml",
    "annotations.yaml",
}

# Anything key-shaped that is not the case's own synthetic key.
_TICKET_KEY_RE = re.compile(r"\b(?:RHAIRFE|RHAISTRAT|RHAIFIRST|AISDLC|RHOAIENG)-\d+\b")


def _case_dirs() -> list[Path]:
    return sorted(p for p in DATASET_DIR.iterdir() if p.is_dir())


def _case_key(case_dir: Path) -> str:
    return case_dir.name.split("-")[0] + "-" + case_dir.name.split("-")[1]


def test_manifest_verifies() -> None:
    manifest = DATASET_DIR / "MANIFEST.sha256"
    assert manifest.is_file(), "MANIFEST.sha256 is missing"
    entries = 0
    for line in manifest.read_text().splitlines():
        digest, _, path = line.partition("  ")
        file_path = DATASET_DIR / path.removeprefix("./")
        assert file_path.is_file(), f"manifest entry has no file: {path}"
        actual = hashlib.sha256(file_path.read_bytes()).hexdigest()
        assert actual == digest, f"checksum mismatch: {path}"
        entries += 1
    all_files = sum(1 for p in DATASET_DIR.rglob("*") if p.is_file() and p != manifest)
    assert entries == all_files, "manifest does not cover every dataset file"


def test_case_set_and_structure() -> None:
    cases = _case_dirs()
    keys = {_case_key(c) for c in cases}
    assert keys == EXPECTED_CASES, f"case set drifted: {sorted(keys ^ EXPECTED_CASES)}"
    for case in cases:
        files = {str(p.relative_to(case)) for p in case.rglob("*") if p.is_file()}
        assert files == EXPECTED_FILES, f"{case.name}: unexpected file set {sorted(files)}"


def test_identifiers_stay_synthetic() -> None:
    for case in _case_dirs():
        own = _case_key(case)
        for p in case.rglob("*"):
            if not p.is_file():
                continue
            text = p.read_text(errors="replace")
            for match in _TICKET_KEY_RE.finditer(text):
                key = match.group(0)
                prefix, _, number = key.rpartition("-")
                if prefix == "RHAIRFE":
                    assert key == own, f"{p}: foreign RFE key {key}"
                elif prefix == "RHAISTRAT":
                    assert key == f"RHAISTRAT-{own.split('-')[1]}", f"{p}: foreign strat key {key}"
                else:  # RHAIFIRST / AISDLC / RHOAIENG must not appear at all
                    raise AssertionError(f"{p}: internal ticket key {key} in public dataset")


def test_yaml_and_frontmatter_parse() -> None:
    for case in _case_dirs():
        for name in ("input.yaml", "annotations.yaml"):
            yaml.safe_load((case / name).read_text())
        yaml.safe_load((case / "reference" / "scores.yaml").read_text())
        for name in ("stub.md", "reference/strategy.md"):
            text = (case / name).read_text()
            if text.startswith("---"):
                yaml.safe_load(text.split("---")[1])
