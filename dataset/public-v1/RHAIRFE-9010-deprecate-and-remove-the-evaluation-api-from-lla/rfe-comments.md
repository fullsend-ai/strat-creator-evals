# Comments: RHAIRFE-9010

## SME (1) — 2026-03-17

since these providers exist in upstream (but without external contributors), what's the strategy for them? Should we archive them, leave them available for contributions or donate them to some other community?

## SME (2) — 2026-03-17

they will be deprecated and potentially removed from the upstream as well. to keep me honest as well.

## SME (1) — 2026-03-17

just to clarify, my question was about the providers themselves (as published on PyPi, for instance, https://pypi.org/project/llama-stack-provider-lmeval/). If these providers are completely removed from Llama Stack (and definitely from the downstream build), should we continue to support them?

## SME (3) — 2026-03-17

I know we are deprecating fine tuning, I think we still need to confirm this with the community. For sure we can deprecate them for our product.

## SME (4) — 2026-03-17

i think we leave the external providers where they are. we still need to maintain them for potential CVEs on stable releases we ship.

## SME (1) — 2026-03-17

Good point, was thinking of long-term strategy for the components.

## SME (4) — 2026-03-17

Long term, we don't contribute to those upstream (we just keep them where they are) once all stable releases are EOL.

## SME (4) — 2026-03-18

Assessment: Accepted
Primary component: Llama Stack Core
Impacted components: Llama Stack Core
High level architecture plan: Remove the Evaluation API surface (/eval, /eval_tasks, scoring, benchmarks) from the Red Hat Llama Stack distribution since these capabilities are already covered by MLflow (scoring/experiment tracking) and Eval Hub (evaluation orchestration) in the platform. First, add deprecation warnings to all eval endpoints and update distribution manifests to exclude eval providers by default. Then remove the eval-related providers, scoring functions, and benchmark configs from the distribution, update docs to point users to MLflow/Eval Hub, and provide a short migration guide. Verify no regressions in agentic APIs (Responses, RAG, Conversations). This is a distribution-level change — the upstream Llama Stack API definitions remain untouched; we just stop shipping eval in our distro.

## SME (2) — 2026-03-21

[INFO] PM Delivery Confidence: GREEN

Label `confidence-green` applied.

Confidence reasoning: Engineering confidence: High (from SME (4)).

This label reflects engineering-provided confidence from the Llama Stack Core planning sheet.

## automation bot — 2026-04-04

*[automation bot]* This RFE has been flagged for human review:

Deprecation targets replacement by Eval Hub which is EA (not GA) as of RHOAI 3.4; migration path unclear for Garak red-teaming capability
