"""Checks for the dataset build step in .gitlab-ci.yml's before_script.

strat-creator keeps one eval config and one dataset per work type, and the
runner lists its cases from the config's own ``dataset.path``. So the build
step has to write the cases there, and has to ask build_dataset.py for the
type the config belongs to. A mismatch builds nothing the eval can see. The
path is computed by python embedded in the CI file, so these tests run that
source rather than a paraphrase of it.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

CI_FILE = Path(__file__).resolve().parent.parent / ".gitlab-ci.yml"


def _build_block() -> str:
    before_script = yaml.safe_load(CI_FILE.read_text())["strat-creator-eval"]["before_script"]
    # The checkout block names the builder too, to check that it exists.
    return next(block for block in before_script if "clone_data_repo()" in block)


def _dataset_out(tmp_path: Path, config: str, text: str) -> str:
    """Run the embedded python exactly as bash hands it to python3."""
    src = re.search(r'DATASET_OUT="\$\(python3 -c "\n(.*?)\n" "workspace/', _build_block(), re.S)
    assert src, "the DATASET_OUT python was not found in the build block"
    path = tmp_path / "workspace" / config
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    result = subprocess.run(
        [sys.executable, "-c", src.group(1), f"workspace/{config}"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


@pytest.mark.parametrize(
    ("config", "text", "expected"),
    [
        (
            "eval/strat-refine.yaml",
            "dataset:\n  path: dataset/cases\n",
            "workspace/eval/dataset/cases",
        ),
        (
            "eval/strat-refine-initiative.yaml",
            "dataset:\n  path: dataset/initiative-cases\n",
            "workspace/eval/dataset/initiative-cases",
        ),
        ("eval/strat-refine.yaml", "name: no-dataset-key\n", "workspace/eval/dataset/cases"),
    ],
)
def test_cases_go_where_the_eval_config_reads_them(tmp_path, config, text, expected):
    assert _dataset_out(tmp_path, config, text) == expected


def test_build_writes_to_the_computed_directory():
    block = _build_block()
    assert '--out "${DATASET_OUT}"' in block
    assert "--out workspace/eval/dataset/cases" not in block


def test_type_is_passed_only_when_set():
    """A blank STRAT_TYPE must leave build_dataset.py on its default type."""
    block = _build_block()
    guarded = re.search(
        r'if \[ -n "\$\{STRAT_TYPE\}" \]; then\n'
        r'\s*BUILD_ARGS\+=\(--type "\$\{STRAT_TYPE\}"\)\n'
        r"\s*fi",
        block,
    )
    assert guarded
    assert block.count("--type") == 1
    assert block.index("BUILD_ARGS=(") < guarded.start() < block.index('"${BUILD_ARGS[@]}"')


def test_an_empty_dataset_stops_the_job_before_the_eval():
    block = _build_block()
    built = block.index('"${BUILD_ARGS[@]}"')
    check = block.index('if [ "${CASE_COUNT}" -eq 0 ]; then')
    assert built < check
    assert "exit 1" in block[check:]


def test_the_form_offers_the_type():
    variables = yaml.safe_load(CI_FILE.read_text())["variables"]
    assert variables["STRAT_TYPE"]["value"] == ""


# The checks above read the block; these run it. bash runs the block as the
# job does (errexit + pipefail), with git, base64 and build_dataset.py stubbed:
# the builder records its argv and makes STUB_CASES case directories.
_STUB_BUILDER = """\
import json, os, sys
args = sys.argv[1:]
with open(os.environ["ARGV_LOG"], "w") as f:
    json.dump(args, f)
out = args[args.index("--out") + 1]
cases = int(os.environ["STUB_CASES"])
if cases >= 0:
    os.makedirs(out, exist_ok=True)
for i in range(cases):
    os.makedirs(os.path.join(out, f"case-{i}"))
"""


def _run_block(
    tmp_path: Path, *, strat_type="", eval_config="", cases=2, dataset_path=None, dataset_link=None
):
    eval_dir = tmp_path / "workspace" / "eval"
    (eval_dir / "scripts").mkdir(parents=True)
    if dataset_link:
        (eval_dir / "dataset").symlink_to(dataset_link, target_is_directory=True)
    (eval_dir / "scripts" / "build_dataset.py").write_text(_STUB_BUILDER)
    (eval_dir / "strat-refine.yaml").write_text("dataset:\n  path: dataset/cases\n")
    initiative = dataset_path or "dataset/initiative-cases"
    (eval_dir / "strat-refine-initiative.yaml").write_text(f"dataset:\n  path: {initiative}\n")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    stubs = {
        # The last argument of the clone is its destination.
        "git": 'for d in "$@"; do :; done; mkdir -p "$d/$STRAT_DATA_SUBDIR"; touch "$GIT_LOG"',
        "base64": "cat >/dev/null",
        "python3": f'exec "{sys.executable}" "$@"',
    }
    for name, body in stubs.items():
        (bin_dir / name).write_text(f"#!/bin/bash\n{body}\n")
        (bin_dir / name).chmod(0o755)
    env = {
        "PATH": f"{bin_dir}:/usr/bin:/bin",
        "STRAT_DATA_REPO": "https://example.com/data.git",
        "CI_JOB_TOKEN": "stub",
        "STRAT_DATA_SUBDIR": "initiative-strategy" if strat_type else "RHAISTRAT",
        "STRAT_TYPE": strat_type,
        "EVAL_CONFIG": eval_config,
        "STUB_CASES": str(cases),
        "ARGV_LOG": str(tmp_path / "argv.json"),
        "GIT_LOG": str(tmp_path / "cloned"),
    }
    result = subprocess.run(
        ["bash", "-eo", "pipefail", "-c", _build_block()],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
    )
    argv_log = tmp_path / "argv.json"
    argv = json.loads(argv_log.read_text()) if argv_log.exists() else None
    return result, argv, (tmp_path / "cloned").exists()


def test_an_initiative_run_asks_for_its_type_and_its_directory(tmp_path):
    result, argv, _ = _run_block(
        tmp_path, strat_type="initiative-strategy", eval_config="eval/strat-refine-initiative.yaml"
    )
    assert result.returncode == 0, result.stderr
    assert argv[argv.index("--type") + 1] == "initiative-strategy"
    assert argv[argv.index("--out") + 1] == "workspace/eval/dataset/initiative-cases"
    # BSD wc pads the count; GNU wc does not.
    assert "Dataset cases: 2 in workspace/eval/dataset/initiative-cases" in " ".join(
        result.stdout.split()
    )


def test_a_blank_type_runs_the_builder_as_before(tmp_path):
    result, argv, _ = _run_block(tmp_path)
    assert result.returncode == 0, result.stderr
    assert "--type" not in argv
    assert argv[argv.index("--out") + 1] == "workspace/eval/dataset/cases"


@pytest.mark.parametrize("cases", [0, -1], ids=["empty-directory", "no-directory"])
def test_no_cases_stops_the_job_with_the_reason(tmp_path, cases):
    result, _, _ = _run_block(tmp_path, cases=cases)
    assert result.returncode == 1
    assert "no cases were built" in result.stderr


def test_a_type_with_the_default_config_stops_before_the_clone(tmp_path):
    result, argv, cloned = _run_block(tmp_path, strat_type="initiative-strategy")
    assert result.returncode == 1
    assert "EVAL_CONFIG is still the default" in result.stderr
    assert argv is None
    assert not cloned


def test_another_config_with_a_blank_type_stops_before_the_clone(tmp_path):
    result, argv, cloned = _run_block(tmp_path, eval_config="eval/strat-refine-initiative.yaml")
    assert result.returncode == 1
    assert "needs its STRAT_TYPE" in result.stderr
    assert argv is None
    assert not cloned


def test_a_dataset_path_through_a_symlink_out_of_the_workspace_stops_before_the_clone(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    result, argv, cloned = _run_block(
        tmp_path,
        strat_type="initiative-strategy",
        eval_config="eval/strat-refine-initiative.yaml",
        dataset_link=outside,
    )
    assert result.returncode == 1
    assert "leaves the workspace" in result.stderr
    assert argv is None
    assert not cloned
    assert not any(outside.iterdir())


@pytest.mark.parametrize("dataset_path", ["/tmp/elsewhere", "../../outside", "dataset/../../../x"])
def test_a_dataset_path_outside_the_workspace_stops_before_the_clone(tmp_path, dataset_path):
    result, argv, cloned = _run_block(
        tmp_path,
        strat_type="initiative-strategy",
        eval_config="eval/strat-refine-initiative.yaml",
        dataset_path=dataset_path,
    )
    assert result.returncode == 1
    assert "leaves the workspace" in result.stderr
    assert argv is None
    assert not cloned
