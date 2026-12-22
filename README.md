# strat-creator-eval

GitLab CI project that evaluates [fullsend-ai/strat-creator](https://github.com/fullsend-ai/strat-creator) GitHub pull requests by running [agent-eval-harness](https://github.com/fullsend-ai/agent-eval-harness) inside OpenShell, then posting results back to the GitHub PR.

Same shape as [rfe-creator-eval](https://gitlab.com/redhat/rhel-ai/agentic-ci/rfe-creator-eval), for the strategy pipeline instead of the RFE pipeline. All of the logic lives here; strat-creator itself carries nothing but the trigger workflow.

## How it works

1. A trigger in `fullsend-ai/strat-creator` (`.github/workflows/strat-creator-eval.yml`) fires this GitLab pipeline, passing the PR number and commit SHA
1. The pipeline clones the PR branch, **builds the eval dataset** from the internal `strat-pipeline-data` repo, stages the read-only assets, runs the eval harness inside an OpenShell sandbox, and writes results to `workspace/eval-results/summary.md`
1. The outer CI job posts the results as a GitHub PR comment using GitHub App auth — credentials never enter the sandbox

Evals can also be triggered directly from the GitLab UI (CI/CD → Pipelines → Run Pipeline).

## What the eval measures

strat-creator's `eval/strat-refine.yaml` reproduces the production strategy pipeline as a **two-step run** (`execution.steps`: `refine` → `review`, both `--dry-run`), one case per approved RFE, and scores the refined strategy against the assess-strat rubric — Feasibility / Testability / Scope / Architecture, 0–2 each. Architecture is a grounded **agent judge** that reads the real architecture-context docs. The judge model is held constant so candidates are comparable.

Because it is a multi-step eval there is no top-level `skill:`, so the harness files runs under the config's `name` — `eval/runs/strat-creator-eval/<run-id>`. `runner._read_eval_name` mirrors the harness's own resolution so the `--output` path the runner passes to `execute.py` matches what `score.py` and `report.py` recompute from `--run-id`.

## The dataset is built, not shipped

Unlike rfe-creator's synthetic dataset, `eval/dataset/cases/` is **git-ignored in strat-creator** — it is materialized from real internal RFE→strategy→review triples. Every run therefore builds it:
- `before_script` clones `STRAT_DATA_REPO` into a `umask 077` temp dir, authenticating with `CI_JOB_TOKEN` and falling back to `STRAT_DATA_TOKEN`. The credential is sent as an `Authorization` header rather than embedded in the URL, so it cannot leak through a git error message that echoes the remote
- runs `eval/scripts/build_dataset.py --data-repo <dir>/<STRAT_DATA_SUBDIR>`
- deletes the checkout immediately — only the built cases are mounted into the sandbox, and the credential never enters it

The cases are written where `EVAL_CONFIG` reads them (its `dataset.path`, which must stay inside the workspace), and the job stops before the eval if none were built.

`eval/scripts/stage-assets.sh` (assess-strat rubric + architecture-context) is likewise run host-side. The eval's `before_all` hook then no-ops, so a clone failure surfaces during setup rather than halfway through case 1.

### Exception: the shipped public dataset

`dataset/public-v1/` in this repository is a **redacted, separately-versioned public copy** of the same 24-case curated anchor set, shipped so the eval can eventually run without internal data access (see `dataset/public-v1/README.md` for the redaction scheme). It is **not** what current runs consume: the built-at-runtime flow above is unchanged, and the public copy is consumed only by the public lane runner (`python -m strat_creator_eval.host_runner`, see `host_runner.py`). The "built, not shipped" statement above refers to the *internal* cases used by current runs.

### Initiative strategies

strat-creator keeps one eval config and one dataset per work type. To evaluate Initiative strategies, set three variables together on the Run pipeline form:

| Variable | Value |
|---|---|
| `EVAL_CONFIG` | `eval/strat-refine-initiative.yaml` |
| `STRAT_TYPE` | `initiative-strategy` |
| `STRAT_DATA_SUBDIR` | `initiative-strategy` |

`STRAT_TYPE` and `EVAL_CONFIG` are set together: a `STRAT_TYPE` with the default `EVAL_CONFIG`, or another `EVAL_CONFIG` with a blank `STRAT_TYPE`, stops the job before the data clone. Every Initiative found in that folder becomes a case; there is no curated list yet. A PR comment for such a run still gets its case identifiers redacted rather than pseudonymized, because the comment step reads `eval/dataset/cases`.

## Confidentiality

`fullsend-ai/strat-creator` is **public** and the eval cases are **internal**. The PR comment carries numeric scores, judge verdicts and run metrics — no strategy prose, RFE text, judge rationale, or names.

**Cases are pseudonymized.** A case identifier is not just a ticket key: `build_dataset.py` forms it as `rfe_key` + a slug of the RFE title, so publishing one leaks the title, and the set of them leaks the composition of the dataset. Two layers handle this:

1. `runner._build_summary_prompt` asks for the bare ticket key with the slug removed, so a title never reaches the host.
1. `anonymize.py` replaces every identifier with `case-NN` in `github.py`, after the summary is read and before anything is posted. Anything key-shaped that is not in the dataset is redacted outright. This is the enforcement boundary — the prompt is written into a sandbox running PR-controlled skills, so it cannot be the last word.

The pseudonym → case mapping is written to `workspace/eval-results/case-map.md`, which is in this project's job artifacts and never posted. Numbering comes from the sorted dataset, so runs stay comparable. Full artifacts stay in this project's job artifacts; keep this project private.

**Public dataset exception.** `dataset/public-v1/` ships a redacted public copy of the anchor set under a deliberate release decision (CC-171): internal ticket keys renumbered to a synthetic `RHAIRFE-90xx` range, customer names replaced with sector tokens, persons pseudonymized, internal links and release labels removed. Its case titles were individually assessed as publishable (features of past release cycles that have shipped); everything else about the pseudonymization model above still applies to internal runs and internal case identifiers. The public copy is versioned as a unit and never mutated — see `dataset/public-v1/README.md`.

## Security considerations

### Sandbox protections

The eval runs inside an [OpenShell](https://github.com/NVIDIA/OpenShell) sandbox that provides:

- **Filesystem isolation** (Landlock) — the sandbox cannot read or write host files outside its mount
- **Network egress restrictions** — the sandbox can only reach an allowlist of hosts (Vertex AI, GitHub, GitLab, PyPI, the Anthropic API); everything else is denied
- **Credential isolation** — GitHub App credentials, the GCP service account key, and the strat-pipeline-data token never enter the sandbox

### Residual risks when evaluating untrusted PRs

Even with sandbox protections, evaluating a PR means executing attacker-controlled code and prompts inside the sandbox. Maintainers should understand these risks before triggering an eval:

- **Prompt injection via skill content** — A malicious PR can modify SKILL.md, prompts, hook scripts, or `eval/strat-refine.yaml` that Claude executes inside the sandbox. Claude runs with high autonomy — it can read/write sandbox files, make network calls to allowed domains, and spend inference budget. A crafted prompt could exfiltrate sandbox-visible data to an allowed domain.

- **The dataset is inside the sandbox** — this is the difference from rfe-creator, and the one that matters most here. The built cases are real internal RFE and strategy content, mounted into a sandbox running PR-controlled code. A malicious PR could attempt to route that content to an allowed domain, or into the summary that gets posted to a public PR. Both the eval config and the hook scripts are part of the reviewed diff.

- **Inference cost** — A full 24-case run is two opus steps per case plus a `samples: 3` agent judge, so it is substantially more expensive than the rfe-creator eval. A malicious PR could craft inputs that maximize token usage or trigger expensive retry loops. `execution.max_budget_usd` is a per-step runaway guard, not a total.

- **Network exfiltration surface** — The sandbox allows egress to `*.aiplatform.googleapis.com`, `github.com`, `api.github.com`, `objects.githubusercontent.com`, and `oauth2.googleapis.com`. A compromised subprocess could POST data to these endpoints.

- **GCP access token scope** — The sandbox receives a short-lived (1-hour) GCP access token for Vertex AI inference. If exfiltrated, it could be used for inference on the same GCP project until it expires.

- **PR comment as output channel** — Eval results are posted back to a public PR. The confidentiality constraint in the summary prompt is a guardrail, not an enforcement boundary; `anonymize.py` is the boundary, and it only covers case identifiers. Prose the model was told not to write is still prose it *can* write.

### Current mitigations

- Eval trigger requires write access to the strat-creator repo — only maintainers can initiate runs
- GitHub App credentials and the strat-pipeline-data token never enter the sandbox
- Network egress restricted to an explicit domain allowlist
- GCP access token is short-lived (1-hour TTL) and scoped to a single project
- OpenShell provides filesystem and process isolation
- The summary prompt forbids reproducing case content in the public PR comment
- Case identifiers are replaced with pseudonyms host-side before the comment is posted, so a leaked identifier does not carry the RFE title with it

### Recommendations

- **Review PR diffs before triggering eval** — pay special attention to `eval/strat-refine.yaml`, `eval/scripts/stage-*.sh`, `eval/prompts/*`, SKILL.md files, and `scripts/`
- **Do not trigger evals on PRs from unknown contributors** without first reviewing the code
- **Start with `QUICK_MODE=true`** — one case, minutes instead of hours, and it catches most setup breakage before committing to a full run

## Required CI/CD variables

Set these in GitLab (Settings → CI/CD → Variables):

| Variable | Type | Description |
|---|---|---|
| `AIPCC_CICD_GCP_SERVICE_ACCOUNT_KEY` | File | GCP service account key for Vertex AI |
| `AIPCC_CICD_GCP_PROJECT_ID` | Variable | GCP project ID |
| `GITHUB_APP_ID` | Variable (protected, **not** masked) | GitHub App ID for posting PR comments. A 7-digit value is under GitLab's 8-character masking minimum, so it cannot be masked; protected keeps it off unprotected refs. |
| `eval-pr-importer.private-key.pem` | Secure File | GitHub App PEM key (Settings → CI/CD → Secure Files) |

Optional:

| Variable | Type | Description |
|---|---|---|
| `STRAT_DATA_REPO` | Variable | Override the data repo; defaults to the prod `strat-pipeline-data`. No credentials in the URL |
| `STRAT_DATA_TOKEN` | Variable (masked) | Fallback read token for it; host-side only |
| `MODEL` | Run-pipeline form | Model for every role. Defaults to `claude-opus-4-6`; blank falls back to `strat-refine.yaml`'s pins |

### MODEL sets every role

`strat-refine.yaml` pins three model roles — `skill` (the pipeline under test), `subagent` (its scorer and four prose reviewers) and `judge` (the rubric graders). `MODEL` replaces all three.

That is deliberate: what this variable really controls is **which models the CI Vertex project can reach**, and availability is not a per-role property. On 2026-08-11 the pinned `claude-opus-4-8` judge returned 404 and all four rubric dimensions scored `n/a` — a run that reads as a failing eval but is really no measurement at all.

It therefore **defaults to `claude-opus-4-6`** rather than to blank, so the pipeline works out of the box. Blanking it in the form falls back to `strat-refine.yaml`'s pins and reproduces the 404. Drop the default once this project can reach `claude-opus-4-8`, so `strat-refine.yaml` goes back to being the single source of truth.

Setting only the skill model would not be enough, because `--model` reaches only one of the three. `execute.py` resolves the subagent as `--subagent-model` → `models.subagent` → skill model, and `score.py` resolves the judge as per-judge `model:` → `models.judge` → `$EVAL_JUDGE_MODEL` — with no `--model` in the chain at all. Both fall back to `strat-refine.yaml`, which pins them. So `before_script` patches the config, which is the one place all three roles read from. A per-judge `model:` in `strat-refine.yaml` would still win over the patch; none is set today.

The tradeoff: with `MODEL` set — which is now the default path — the judge grades output from its own model, weaker evidence than an independent grader. Worth it when the alternative is a judge that 404s, but the job log says `judge is not independent this run` so it never surprises you in the report.

### Access to strat-pipeline-data

The dataset clone authenticates with `CI_JOB_TOKEN`, which works because `strat-pipeline-data` lists this project in its inbound allowlist (its Settings → CI/CD → Job token permissions). That is preferable to a stored token — it lives only as long as the job and rotates itself — but it is a setting on the *other* project, so it can be removed without any change here. If it is, the clone 403s and `STRAT_DATA_TOKEN` takes over; set one if you want that safety net. Note the two use different basic-auth usernames (`gitlab-ci-token` vs `oauth2`).

The job token also carries the permissions of whoever started the pipeline. Runs arrive through the GitHub Actions trigger, so that trigger token's owner needs at least Reporter on `strat-pipeline-data`.

## GitHub trigger setup (strat-creator side)

Add these secrets to the strat-creator GitHub repo (Settings → Secrets and variables → Actions):

- `GITLAB_TRIGGER_TOKEN` — a pipeline trigger token from this project
- `GITLAB_TRIGGER_URL` — `https://gitlab.com/api/v4/projects/<project-id>/trigger/pipeline`

## Development

```bash
make format # run ruff format (always run before committing)
make test   # run pytest
make lint   # run ruff linter + format check
```

## Runtime pins

The OpenShell image is pinned to the digest of release **0.5.0** (runtime
**0.1.2**), paired with **agentic-ci 0.5.0** in `uv.lock`. Sandbox jobs export
the frozen lock as install constraints so their dependencies match the tests.
Update the dependency floor, lock and image digest together; an unconstrained
install can select a backend that requires a newer OpenShell runtime. Use release
image tags when resolving digests: per-commit images can be garbage-collected.

The cloned `agent-eval-harness` must be **v1.53.3 or newer** (the default `main`
includes the fix). Older refs drop the Vertex proxy auth switches and cannot
authenticate Claude Code or the LLM judges with the new placeholder credentials.
The Python policy grants read endpoints from agentic-ci's packaged Vertex profile
to preserve its L7 metadata, and token rotation uses the provider's credential key.

Before rolling out a runtime bump, run `make format`, `make lint`, `make test`,
and a `QUICK_MODE=true` pipeline that exercises execution and scoring.
