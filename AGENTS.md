# strat-creator-eval

## Project Overview

`strat-creator-eval` is a GitLab CI project that evaluates pull requests of
`fullsend-ai/strat-creator` (GitHub) using `agent-eval-harness` inside OpenShell.

It is the sibling of `rfe-creator-eval` and deliberately mirrors it. **All of the
logic lives here.** `strat-creator` carries exactly one file for this integration —
`.github/workflows/strat-creator-eval.yml` — and nothing else should be added there.

The pipeline is triggered by GitHub Actions in the strat-creator repo, runs the eval
inside an OpenShell sandbox, and posts results back to the GitHub PR via a post-step
script that runs *outside* the sandbox. GitHub App credentials never enter OpenShell.

## Architecture

```
Maintainer triggers workflow_dispatch (PR number) in strat-creator
        ↓
GitHub Actions → GitLab pipeline trigger API
        ↓
[Outer CI]
  Clone strat-creator @ PR SHA → workspace/
  Build eval/dataset/cases/ from strat-pipeline-data (host-side, creds never in sandbox)
  Stage eval/.assets/ (assess-strat + architecture-context) host-side
  Clone agent-eval-harness → workspace/.eval-harness/
  Patch workspace/eval/strat-refine.yaml with runner.env (auth, proxy, TLS)
        ↓
[OpenShell sandbox — no GitHub credentials, no data-repo token]
  Install anthropic[vertex] and the harness per shard for its Python ABI
  runner.py orchestrates 6 steps via direct script invocation:
    1. workspace.py — prepare workspace
    2. execute.py  — run the refine → review pipeline (execution.steps, NO --skill)
    3. collect.py  — collect artifacts
    4. score.py    — rubric judges incl. the grounded architecture agent judge
    5. report.py   — generate report
    6. claude --print generates eval-results/summary.md (scores only — public PR)
  runner.py downloads sandbox artifacts
        ↓
[Outer CI] post-github-results (strat_creator_eval.github)
  → GitHub PR comment (uses GitHub App auth)
```

## Differences from rfe-creator-eval

These are the places where copying rfe-creator-eval verbatim would be wrong:

1. **Multi-step, no skill.** strat's `eval/strat-refine.yaml` uses `execution.mode: case` with
   `execution.steps` (`refine` → `strategy-refine`, `review` → `strategy-review`).
   There is no top-level `skill:`, so `execute.py` must be invoked **without**
   `--skill` (the two are mutually exclusive), and the run cannot be named after a
   skill. `runner._read_eval_name` mirrors `EvalConfig.eval_name()` from the harness
   so the `--output` path the runner computes (`eval/runs/strat-creator-eval/<run-id>`)
   matches what `score.py` and `report.py` recompute from `--run-id`. If those drift,
   scoring silently reads an empty directory.
1. **The dataset must be built.** `eval/dataset/cases/`, `eval/.assets/` and
   `eval/runs/` are all git-ignored in strat-creator. `before_script` clones
   `STRAT_DATA_REPO` (`redhat/rhel-ai/agentic-ci/strat-pipeline-data`) and runs
   `eval/scripts/build_dataset.py`, then deletes the checkout.
   `eval/scripts/stage-assets.sh` runs host-side too. The clone authenticates
   with `CI_JOB_TOKEN` — strat-pipeline-data allowlists this project for it —
   and falls back to `STRAT_DATA_TOKEN` if that allowlist entry goes away.
1. **Config lives under `eval/`.** `EVAL_CONFIG` defaults to `eval/strat-refine.yaml`, and
   `dataset.path` resolves against the **config's directory**, not the workdir — see
   `cli._discover_quick_cases`.
1. **Quick mode is one case, not two,** and does not lower effort. A strat case is
   already two opus steps plus a `samples: 3` agent judge, and reducing effort would
   change what the quality judges are measuring.
1. **The summary is confidentiality-constrained and cases are pseudonymized.** The
   target repo is public and the cases are real internal RFEs, so even a case
   identifier cannot be published as-is — see below.
1. **Threshold FAIL and process failure are separate.** `run_eval` does not put a
   threshold breach in its exit code, so a completed evaluation can report FAIL
   while its job stays green. Provisioning or execution failures return nonzero;
   CI records that status, posts the fallback result, then re-raises it.
1. **No `generate-jira-cases`.** There is no real-Jira mode here.

## Confidentiality

`fullsend-ai/strat-creator` is a **public** repository. The eval dataset is real
internal RFE and strategy content. Therefore:

- `runner._build_summary_prompt` restricts the PR comment to numeric scores, judge
  verdicts and run metrics. Do not relax that constraint, and do not add strategy
  excerpts, judge rationale or reviewer prose to the summary format.
- **Case identifiers are themselves confidential.** `build_dataset.py` forms a case ID
  as `rfe_key` + `slugify(title)`, so it carries the RFE title. Two layers:
  the prompt asks for the bare key with the slug removed, and `anonymize.py` maps every
  identifier to `case-NN` in `github.py` before the comment is posted, redacting
  anything key-shaped it cannot map. The prompt is a guardrail generated inside a
  sandbox running PR-controlled skills; `anonymize.py` is the boundary — keep it
  host-side and keep it last. The mapping goes to `workspace/eval-results/case-map.md`
  (job artifacts, never posted). Pseudonym numbering comes from the sorted dataset, not
  from the summary, so a subset run labels cases the same way a full run does.
- Full run artifacts stay in this project's GitLab job artifacts. Keep this project
  private.
- **Public dataset exception.** `dataset/public-v1/` is a redacted public copy of the
  anchor set shipped under a deliberate release decision (CC-171) — synthetic keys,
  sector-token customer pseudonyms, pseudonymized persons, no internal links or release
  labels. Its titles were assessed as publishable (shipped features of past release
  cycles). Everything else in this Confidentiality section still governs internal
  runs and internal case identifiers; see `dataset/public-v1/README.md`.
- `print_config` redacts userinfo from `STRAT_DATA_REPO` — GitLab cannot mask a value
  containing `/`, so a URL with an embedded token would otherwise print in full.

## Credential Rules

| Variable | Enters sandbox via | Reason |
|---|---|---|
| `GITHUB_PR_NUMBER` | `_CI_ENV_VARS` (runner.py) | Labels results (read-only context) |
| `GITHUB_REPO` | `_CI_ENV_VARS` | Labels results (read-only context) |
| `GITHUB_SHA` | `_CI_ENV_VARS` | Labels results (read-only context) |
| `GITHUB_HEAD_REF` | `_CI_ENV_VARS` | Labels results (read-only context) |
| `GCP_SA_ACCESS_TOKEN` | `runner.env` (strat-refine.yaml patch) | Vertex AI auth for subprocess |
| `ANTHROPIC_VERTEX_PROJECT_ID` | `runner.env` | Vertex AI project for subprocess |
| `HTTP_PROXY` / `HTTPS_PROXY` | `runner.env` | Sandbox routes traffic through proxy |
| `NODE_EXTRA_CA_CERTS` / `SSL_CERT_FILE` | `runner.env` | TLS for sandbox proxy's custom CA |
| `GIT_SSL_CAINFO` | `runner.env` | Git TLS inside the sandbox |
| `GITHUB_APP_ID` | **NEVER** | GitHub App auth from outer CI only |
| `eval-pr-importer.private-key.pem` | **NEVER** | GitHub App PEM (Secure File), outer CI only |
| `CI_JOB_TOKEN` | **NEVER** | Clones the data repo host-side in `before_script` |
| `STRAT_DATA_TOKEN` | **NEVER** | Fallback for the above; read only host-side |

**Two env var paths into the sandbox:**

- `_CI_ENV_VARS` in `runner.py` — sets vars on the parent sandbox process via
  `create_backend(extra_env=...)`. Only read-only GitHub context goes here.
- `runner.env` in strat-refine.yaml — injected by the CI `before_script` Python patch.
  Bypasses the eval harness `_SAFE_ENV_KEYS` filter so the `claude --print`
  subprocess gets auth, proxy, and TLS vars.

The patch writes that env to **two** places, and both are required. `score.py`'s
`_load_agent_judge` does not reuse the eval's runner — it builds the judge's
runner from `agent.get("runner") or RunnerConfig()`, so a native `agent:` judge
with no `agent.runner` block gets a default whose `env` is empty and falls back
to `_SAFE_ENV_KEYS`, which has no Vertex token, no metadata host, no proxy and
no CA bundle. The `before_script` therefore also writes the same dict to
`judges[*].agent.runner.env` for every judge with an `agent:` mapping. LLM and
check judges need nothing: they run in-process and already inherit `os.environ`.
That asymmetry is what made the 2026-08-11 run look healthy — the three LLM
judges scored while `architecture_score` errored out three samples for three,
at zero turns and zero cost. `tests/test_ci_config_patch.py` used to run the
real embedded source and guard both paths; it was retired with the other
GitLab-CI invariant tests when the public lane landed (#3), so a change to
that patch now has no automated guard.

## Repository Structure

```
src/strat_creator_eval/
  cli.py        — CLI entry point. Parses args, normalizes AIPCC env vars,
                  discovers quick-mode cases, validates workdir exists.
  runner.py     — Eval pipeline orchestrator. Sets up the OpenShell sandbox,
                  runs all 6 eval steps, downloads artifacts, returns exit code.
  github.py     — Posts eval results to a GitHub PR comment. Uses GitHub App
                  auth; runs OUTSIDE OpenShell. Entry point: post-github-results.
  anonymize.py  — Replaces case identifiers with case-NN pseudonyms. Called by
                  github.py immediately before posting; the last thing between
                  an internal RFE key and a public comment.
  print_config.py — Echoes every variable that shapes the run to the job log,
                  called first thing in cli.main() (before the workdir check).
  openshell.py  — Name-parameterized Sandbox handles, plus the once-per-job
                  gateway/provider lifecycle. Exists because agentic-ci's own
                  sandbox module hardcodes the name "ci".
  shard.py      — Pure case-splitting and result-merging for sharded runs.
  host_runner.py — Public lane: drives the pinned harness scripts on a GitHub
                  Actions host against dataset/public-v1, with fullsend as the
                  execution runtime. Entry point: python -m strat_creator_eval.host_runner.
  baseline.py   — Locates a downloaded previous run and stages it for
                  report.py --baseline (public lane).

tests/
  test_cli.py    — CLI: quick-case discovery, env normalization, workdir validation.
  test_runner.py — Runner: eval-name resolution, thresholds, summary prompt, env.
  test_github.py — GitHub PR posting (JWT, token exchange, comment lifecycle,
                   pseudonymization of the posted body).
  test_anonymize.py — Case-ID mapping, redaction of unmapped keys, mapping file.
  test_host_runner.py — Public lane: selection contract, profile overlay,
                   fullsend-only enforcement, failure semantics, provenance
                   (dry run).
  test_baseline.py — Baseline artifact location, symlink refusal, staging.
  test_workflows.py — Workflow shape: dispatch-only triggers, least
                   privilege, pinned actions, stop-commands guards,
                   symlink-gated upload, no stored keys, no model override.
```

## Public Lane (`host_runner.py`)

The GitHub Actions lane runs the harness on the host, not inside one OpenShell
sandbox: `workspace.py → execute.py → collect.py → score.py judges → report.py`
from agent-eval-harness **v1.70.0** (`945cf608`, checked against `git rev-parse`).
The workflows live in `.github/workflows/`: `eval.yml` (manual dispatch of the
public-lane evaluation) and `checks.yml` (lint/test/build CI on push and PR).

- **Two validation stages, both before any credential step.** The workflow's
  `Validate inputs` step checks selector exclusivity (`--quick-mode` |
  `--cases` | `full_suite`, exactly one), and the syntax of revision, pr,
  parallelism, and baseline. The `Validate selection` step then runs
  `host_runner --validate-only`, which resolves the selection against the
  dataset, locates the baseline, verifies the checkouts and the harness pin,
  probes the merged config with the pinned harness, and checks the fullsend
  agent registration — the full preflight, before Google authentication.
  Without checkouts, `--validate-only` validates selection and baseline only
  and says so. Parallelism is enforced by the workflow's input validation and
  by `effective_parallelism` at run time; a full run requires an explicit
  `full_suite: true`.
- **Dataset.** `dataset.path` resolves against the root config's directory
  (`EvalConfig.resolve_path`), so the overlay sets an *absolute* path to
  `--dataset` (default `dataset/public-v1`).
- **Profile.** strat-creator's `eval/profiles/fullsend.yaml` if present, else a
  host-side overlay changing only `runner` (`type: fullsend`, `--forge github`)
  and blanking the Jira variables. Never `models.*`.
- **Isolation.** Each case and step is its own `fullsend run`, each in its own
  OpenShell sandbox, so concurrent cases never share `/tmp/strat-assess/review`.
  A step whose runner is anything other than `fullsend` would execute on the
  host, so the merged configuration is refused outright before any spend
  (`check_fullsend_runners` in `host_runner.py`) — there is no host-side
  fallback and no serialized host mode.
- **Prerequisite.** The fullsend runner needs an agent registered in
  strat-creator's `.fullsend/config.yaml` (default name `strat-creator-eval`,
  cf. epic-creator's `epic-creator-eval`). The runner refuses to start without it.
- **Exit codes.** A threshold FAIL is nonzero, returned after the report. An empty
  run is collected but never judged. Validation failures exit 2.

## Required CI/CD Variables

GitHub Actions (public lane, `eval.yml`) — repository secrets and variable
(Settings → Secrets and variables → Actions):

- `FULLSEND_GCP_WIF_PROVIDER` (secret) — the workload identity provider for
  this repository (registered in the fullsend fleet manifest)
- `FULLSEND_GCP_PROJECT_ID` (secret) — the GCP project for Vertex access
- `FULLSEND_GCP_REGION` (variable) — the Vertex region (`global`)

GitLab (legacy lane; Settings → CI/CD → Variables):

- `AIPCC_CICD_GCP_SERVICE_ACCOUNT_KEY` — GCP service account key JSON (File variable)
- `AIPCC_CICD_GCP_PROJECT_ID` — GCP project ID for Vertex AI
- `GITHUB_APP_ID` — GitHub App ID (protected CI/CD variable, not masked: a 7-digit value is under GitLab's 8-character masking minimum)
- `eval-pr-importer.private-key.pem` — GitHub App PEM key (Secure File)

Optional:

- `STRAT_DATA_REPO` — override the data repo (defaults to prod `strat-pipeline-data`)
- `STRAT_DATA_TOKEN` — fallback read token for it (masked), if the `CI_JOB_TOKEN`
  allowlist entry on strat-pipeline-data is ever removed
- `MODEL` — replaces **all three** model roles (`skill`, `subagent`, `judge`) via a
  `before_script` patch of the checkout's strat-refine.yaml. **Defaults to
  `claude-opus-4-6`** in the CI variables block, not to blank: strat-refine.yaml pins the
  judge to `claude-opus-4-8`, which 404s on this Vertex project (2026-08-11 — all
  four rubric dimensions scored `n/a`). Blanking it restores that failure. Remove
  the default once the project can reach the pinned judge.
  It is one variable because what it controls is which models the CI Vertex
  project can reach, and that is not per-role. Patching the config rather than
  passing flags is necessary, not stylistic: `--model` reaches `models.skill`
  only, `execute.py` resolves the subagent as `--subagent-model > models.subagent > skill model`, and `score.py` resolves the judge as
  `per-judge model: > models.judge > $EVAL_JUDGE_MODEL` with no `--model` in the
  chain — so the other two fall back to strat-refine.yaml's pins. Do not add a second
  model variable; the judge/skill split in strat-refine.yaml is inherited from
  model-compare, where the grader is held fixed while the candidate varies. Here
  the code under test varies and the model does not.

## Case-Level Sharding (`SHARDS`)

A full 24-case run takes ~6.2h serialized at ~15.6 min/case, against a job
`timeout` of 2h30m — so the full dataset does not fit in CI at any sane timeout
without sharding.
`SHARDS=N` spreads the cases across N OpenShell sandboxes in the **same**
runner, each running its own cases **one at a time**, then merges and scores
once.

**The default is 12**, measured rather than guessed. The first green 12-wide
run, job 16098404989, took **97 min end to end** on the small runner — 81% of
the 2h30m budget:

| Phase | |
| --- | --- |
| provisioning (12 sandboxes) | 5.8 min |
| execution (2 cases per shard) | 40.6 min |
| setup + merge + **scoring** + report + summary | ~50 min, over half of it scoring |
| teardown (12 deletes, concurrent) | 51s |

It used 46 GB of 306 GB free and hit no Vertex throttling at ~60 concurrent
calls. Note that **scoring, not execution, is now the biggest single block** —
see "Scoring Speed" below. Keep the `value:` in `.gitlab-ci.yml` in sync with the `${SHARDS:-12}`
fallback in the same file — the form default only reliably reaches a `web` run,
and an unset `SHARDS` would silently mean one sandbox, i.e. the 6.2h serial run
the timeout cannot hold.

Quick mode needs no special handling: it resolves to one case, `plan_shards`
caps the width at one sandbox per case, and it costs exactly what it did before.

**One case at a time per sandbox is load-bearing, not conservatism.**
`strategy-review/SKILL.md` opens with `rm -rf /tmp/strat-assess/review`, a
fixed absolute path that the scorer and the four prose reviewers then write
into. Two cases reviewing concurrently in one container delete each other's
results. Separate containers give each case its own `/tmp`, which is why this
shards across sandboxes rather than raising `execute.py --parallelism` — the
harness supports that flag and this eval is `mode: case` with per-case
workspaces, so it would otherwise be the cheaper lever. Fixing the skill to use
a per-case run directory would unlock it; until then, don't.

**How it fits together.** Sharding is safe because the harness's output layout
is per-case directories: `collect.py` writes `<run>/cases/<case_id>/…` and
`score.py` finds cases by scanning `<run>/cases`, so shards produce disjoint
subtrees that union cleanly. The exception is the run-level `run_result.json`,
which `shard.merge_run_results` recombines — sums for cost/duration/tokens/turns,
concatenation for `per_case`, worst-of for the exit code, and **max** for
`wall_clock_s`, since summing it would report the serial time the sharding
exists to remove.

Steps 1-3 (workspace, execute, collect) run per shard; every shard is then
downloaded to the host, merged, and uploaded back into the primary sandbox, and
steps 4-6 (score, regression, report, summary) run once there. `score.py`
already parallelizes judges across cases internally, so scoring is not the
bottleneck and is not sharded.

**What limits the width.** Not openshell — the CLI is name-addressed
throughout. It is the runner:

- **Disk.** podman is forced onto the `vfs` driver in `before_script` (the
  docker executor has no user namespaces), so there is no copy-on-write and
  each sandbox is a full copy of the ~1.5-2 GB image plus a full copy of the
  uploaded workspace. The runner logs free disk per sandbox and GB-per-sandbox
  at the end of provisioning; read those before widening.
- **Vertex concurrency.** A `review` step forks a scorer plus four prose
  reviewers, so N concurrent cases is roughly 5N in-flight calls before the
  `samples: 3` agent judge. Quota exhaustion shows up as flaky judges, not as
  an obvious error.
- **Cost is unchanged, concurrency is not.** `max_budget_usd` is per step;
  sharding multiplies concurrent spend, not the cap.

Provisioning is serial on purpose: parallel creates contend on the same disk
under vfs, and one-at-a-time is what makes the per-sandbox timing readable.

**Read the disk numbers as first-vs-marginal, never as an average.** Measured
on the small runner in job 16095776846: the first sandbox cost **22.5 GB** and
the second **2.1 GB**, against 305 GB free. The first pays for unpacking every
image layer into the store — vfs duplicates the whole filesystem per layer, so
a ~2 GB image lands as ~22 GB — and each one after adds only its writable layer
plus the workspace copy. An average of the two overstates the marginal cost
about sixfold. Provisioning prints both, plus how many more sandboxes would fit.
On those numbers 12 shards is ~46 GB, so **disk is not what limits the width
here** — Vertex concurrency is, at roughly 5 in-flight calls per case.

Each shard streams execute.py to `eval-results/shard-<name>.log` rather than
buffering, and the job artifacts that directory with `when: always`. This is
not tidiness: a run long enough to need sharding is the run most likely to be
killed by the job timeout or a quota storm, and a buffer is lost when the
process dies. The job log gets the last 40 lines per shard when it finishes.

`SHARDS=1` (the default) takes the same code path with one sandbox named `ci`,
which is the name agentic-ci would have used — so the unsharded run is the run
it always was.

## Scoring Speed

Legacy GitLab lane only: `score.py` scores cases concurrently, bounded at
`min(len(case_dirs), os.cpu_count() or 4)` with no override. The public lane
(`host_runner.py` via `eval.yml`) forwards `--parallelism` to the judges step,
so its scoring width is the dispatched value, capped at the case count. Step 4 prints the
resulting width and how long scoring took, because neither is predictable from
the config:

```
scoring width: 12 of 24 cases at a time, sandbox reports 12 CPUs — CPU count is the cap, not the case count
Scoring took 812s
```

`os.cpu_count()` reports the host's cores rather than any cgroup limit, so the
width depends on the machine the runner landed on, not on the runner tag alone.

**Read the two lines together.** If the width already equals the case count,
case-level parallelism is not the bottleneck and there is nothing to gain from
a bigger box — the serial work inside each case is what costs: `score_cases`
runs judges sequentially per case, and a sampled judge runs its samples
sequentially, so `architecture_score` alone is up to its 420s timeout three
times over.

**Levers that need no harness change**, in the order worth trying:

1. A runner with more cores, if and only if the width line says the CPU count
   is the cap.
1. `score.py judges --samples 1` for a cheap run. It is a real trade, not a
   free win: `samples: 3` on the stochastic judges is variance reduction, so a
   1-sample run is faster and noisier and should not be compared against a
   3-sample baseline.

Raising the case-level bound itself needs an upstream change to `score.py` —
the bound is on the wrong axis, since a judge call is almost entirely time
spent waiting on Vertex rather than on this box. Worth proposing once the
measurements above say it is the binding constraint.

## Commands

- `make sync` — Install/update dependencies (`uv sync`)
- `make test` — Run pytest (via `uv run`)
- `make lint` — Run ruff linter, format checker, and mypy (via `uv run`)
- `make format` — Auto-format with ruff

## Before Pushing

Always run `make format` before committing or pushing:

```bash
make format && make lint
```

Failing to format first will cause `ruff format --check` to fail in CI.

## Development Notes

- The runner is always installed from the checkout (`uv pip install --system .`),
  so a pipeline runs the code on the branch it was started from.
- CI jobs run in `quay.io/aipcc/agentic-ci/openshell`, **pinned by digest**
  (`sha256:6890b27e…`, release `0.5.0`, runtime `v0.1.2-rhaiv.0`). `:latest`
  there is a per-commit build of openshell's `main`, not a release channel — see
  the comment on the `image:` key for what floating on it cost us on 2026-08-11.
  Bump the digest deliberately, and read the supervisor commit range first.
- Sandbox image: `quay.io/aipcc/agentic-ci/claude-sandbox:latest`
- Pipeline uses runner tags: `aipcc-small-x86_64`
- Python code follows `ruff` linting with `line-length = 100`
- Network egress: the sandbox allowlist is `DEFAULT_ENDPOINTS` in agentic-ci's
  `backends/openshell/policy.py` — Vertex AI, oauth2, github.com, gitlab.com, PyPI
  and api.anthropic.com. This repo carries no policy file of its own and passes no
  `--policy`. It used to ship `ci/network-policy.json`, which never did anything:
  the pinned agentic-ci (0.2.25) ignores the file and returns the defaults, and
  even on 0.3.x the mechanism reads YAML `endpoints:` in `host:port:access` form
  and **merges** into the defaults. So the file's JSON `allowed_domains` was never
  parsed, and no file there could have *restricted* egress in the first place — the
  API only adds. To grant *extra* egress, add `.agentic-ci/openshell-policy.yml`
  with an `endpoints:` list, as rfe-assessor and rfe-autofixer do, and bump
  agentic-ci past 0.3 so it is read.
- Per-binary egress is a separate mechanism and does work: `_allow_python_network()`
  in runner.py shells out to `openshell policy update --binary … --add-endpoint …`,
  which is what lets score.py's judges reach Vertex AI.
- Sandbox dependencies: each shard installs `anthropic[vertex]` and the local
  harness into `workspace/.python-packages/` using its own `uv` and `python3`.
  Only the `uv` binary receives read-only access to PyPI's package endpoints;
  evaluated Python code receives no additional egress.
- The harness clone must be recent enough for `execution.steps` (harness PR #172)
  and the native `agent:` judge (PR #170). Both are on `main`. Pin the clone for a
  comparison series — harness changes move step semantics and judge behaviour
  independently of the model under test.

## Runtime upgrades

Keep the OpenShell image digest paired with agentic-ci in `uv.lock`; sandbox CI
installs use frozen lock constraints. See README "Runtime pins". The custom
`Sandbox.create` passes agentic-ci's `BASE_POLICY` explicitly and lets the gateway
compose provider credential bindings. Do not restore the removed legacy binding
patch: OpenShell 0.1.2 rejects it. Python judge endpoints come from the packaged
Vertex profile with L7 metadata. The harness clone must be v1.53.3 or newer for
placeholder-token authentication (including native agent judges).
