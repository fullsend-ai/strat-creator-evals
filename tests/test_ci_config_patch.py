"""Tests for the strat-refine.yaml patch embedded in .gitlab-ci.yml's before_script.

The patch is the only thing standing between the sandbox and an unauthenticated
eval, and it fails silently: a judge with no credentials returns is_error with
zero turns and zero cost, which scores as ``n/a`` rather than as a red job. So
these tests run the *actual* source out of the CI file — unescaped the way bash
unescapes it inside ``python3 -c "..."`` — rather than a paraphrase of it.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

CI_FILE = Path(__file__).resolve().parent.parent / ".gitlab-ci.yml"

# One agent judge (gets its own runner), one LLM judge (must not), one check.
_EVAL_YAML = """\
name: strat-creator-eval
models:
  skill: pinned-skill
  subagent: pinned-subagent
  judge: pinned-judge
execution:
  mode: case
  steps:
    - id: refine
      skill: strategy-refine
dataset:
  path: dataset/cases
judges:
  - name: architecture_score
    type: agent
    agent:
      allowed_tools: [Read, Grep]
      timeout: 420
  - name: feasibility_score
    type: llm
    prompt_file: eval/prompts/feasibility-judge.md
  - name: files_exist
    type: check
"""


def _ci_patch_source() -> str:
    """Extract the before_script python exactly as bash hands it to python3."""
    job = yaml.safe_load(CI_FILE.read_text())["strat-creator-eval"]
    block = next(s for s in job["before_script"] if "runner" in s and "yaml.safe_load" in s)
    src = re.search(r'python3 -c "\n(.*)\n"\s*$', block, re.S).group(1)
    for escaped, literal in (("\\$", "$"), ('\\"', '"'), ("\\`", "`")):
        src = src.replace(escaped, literal)
    return src


def _run_patch(tmp_path: Path, env: dict[str, str] | None = None) -> dict:
    config_path = tmp_path / "workspace" / "eval" / "strat-refine.yaml"
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(_EVAL_YAML)
    result = subprocess.run(
        [sys.executable, "-c", _ci_patch_source()],
        cwd=tmp_path,
        env={"PATH": "/usr/bin:/bin", **(env or {})},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    return yaml.safe_load(config_path.read_text())


# Groups the sandbox cannot reach Vertex without. _SAFE_ENV_KEYS in the harness
# carries ANTHROPIC_VERTEX_PROJECT_ID but none of these, so a runner that loses
# runner.env loses auth, the metadata server, egress and TLS all at once.
_REQUIRED_ENV = (
    "GCP_SA_ACCESS_TOKEN",
    "GCE_METADATA_HOST",
    "HTTPS_PROXY",
    "NODE_EXTRA_CA_CERTS",
    "SSL_CERT_FILE",
)


def test_top_level_runner_env_injected(tmp_path):
    config = _run_patch(tmp_path)
    for key in _REQUIRED_ENV:
        assert config["runner"]["env"][key] == f"${key}"


def test_agent_judge_gets_its_own_runner_env(tmp_path):
    """score.py's _load_agent_judge ignores the eval's runner entirely.

    It builds the judge's runner from ``agent.get("runner") or RunnerConfig()``,
    so without this block the agent judge starts with an empty env.
    """
    config = _run_patch(tmp_path)
    judges = {j["name"]: j for j in config["judges"]}
    env = judges["architecture_score"]["agent"]["runner"]["env"]
    for key in _REQUIRED_ENV:
        assert env[key] == f"${key}"
    assert env == config["runner"]["env"]


def test_agent_judge_runner_env_is_a_distinct_object(tmp_path):
    """Sharing one dict makes yaml.dump emit an anchor/alias pair instead."""
    dumped = tmp_path / "workspace" / "eval" / "strat-refine.yaml"
    _run_patch(tmp_path)
    text = dumped.read_text()
    assert "&id" not in text
    assert "*id" not in text


def test_patch_preserves_existing_agent_keys(tmp_path):
    config = _run_patch(tmp_path)
    agent = {j["name"]: j for j in config["judges"]}["architecture_score"]["agent"]
    assert agent["allowed_tools"] == ["Read", "Grep"]
    assert agent["timeout"] == 420


@pytest.mark.parametrize("name", ["feasibility_score", "files_exist"])
def test_non_agent_judges_are_untouched(tmp_path, name):
    """LLM and check judges run in-process and inherit os.environ already."""
    judge = {j["name"]: j for j in _run_patch(tmp_path)["judges"]}[name]
    assert "agent" not in judge


def test_model_replaces_all_three_roles(tmp_path):
    config = _run_patch(tmp_path, {"MODEL": "claude-opus-4-6"})
    assert config["models"] == {
        "skill": "claude-opus-4-6",
        "subagent": "claude-opus-4-6",
        "judge": "claude-opus-4-6",
    }


@pytest.mark.parametrize("env", [{}, {"MODEL": ""}, {"MODEL": "   "}])
def test_blank_model_leaves_pins_alone(tmp_path, env):
    config = _run_patch(tmp_path, env)
    assert config["models"]["judge"] == "pinned-judge"


def test_quick_mode_coexists_with_the_env_patches(tmp_path):
    config = _run_patch(tmp_path, {"MODEL": "claude-opus-4-6", "QUICK_MODE": "true"})
    assert config["execution"]["timeout"] == 1800
    assert config["execution"]["max_budget_usd"] == 10.0
    assert config["execution"]["steps"][0]["skill"] == "strategy-refine"
    assert config["models"]["judge"] == "claude-opus-4-6"
    judges = {j["name"]: j for j in config["judges"]}
    assert judges["architecture_score"]["agent"]["runner"]["env"]["GCP_SA_ACCESS_TOKEN"]


def test_patch_handles_a_config_with_no_judges(tmp_path):
    config_path = tmp_path / "workspace" / "eval" / "strat-refine.yaml"
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text("name: strat-creator-eval\n")
    result = subprocess.run(
        [sys.executable, "-c", _ci_patch_source()],
        cwd=tmp_path,
        env={"PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert yaml.safe_load(config_path.read_text())["runner"]["env"]


def test_ci_reraises_process_failure_after_posting_results():
    job = yaml.safe_load(CI_FILE.read_text())["strat-creator-eval"]
    posting = next(i for i, line in enumerate(job["script"]) if "post-github-results" in line)
    reraised = next(
        i for i, line in enumerate(job["script"]) if 'exit "$(cat .eval-exit-code)"' in line
    )

    assert reraised > posting
