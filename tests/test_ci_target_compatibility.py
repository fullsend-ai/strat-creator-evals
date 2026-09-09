"""Checks for actionable failures when the target predates eval support."""

from pathlib import Path

import yaml

CI_FILE = Path(__file__).resolve().parent.parent / ".gitlab-ci.yml"


def test_missing_dataset_builder_is_reported_before_data_clone():
    before_script = yaml.safe_load(CI_FILE.read_text())["strat-creator-eval"]["before_script"]
    checkout_index = next(
        i for i, block in enumerate(before_script) if "git clone --depth 1" in block
    )
    data_clone_index = next(
        i for i, block in enumerate(before_script) if "clone_data_repo()" in block
    )
    checkout = before_script[checkout_index]

    assert checkout_index < data_clone_index
    assert "[ ! -f workspace/eval/scripts/build_dataset.py ]" in checkout
    assert "target revision is not compatible with this eval pipeline" in checkout
    assert "The required eval dataset builder was not found" in checkout
    assert "Update the target branch to include the expected eval assets" in checkout
