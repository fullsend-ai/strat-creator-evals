# Comments: RHAIRFE-9020

## SME (1) — 2025-11-17

cc  we will be working on this very soon and will need someone from your team to get involved in the refinement process at least please.

## SME (1) — 2025-11-18

cc  from a BFF PR support perspective.

## SME (2) — 2025-11-22

**Assessment:** Accepted
**Primary team:** Dashboard (Crimson)
**Impacted teams:** Llama Stack Core, Trusty AI

**High-level plan:**
During refinement, we need to confirm with architects that Trusty AI Guardrails orchestrator is the default on LLS (I can help with that).
If confirmed, check whether TrustyAI is installed by default in RHOAI and that the LLS operator will include it as guardrails/shields. Otherwise, the playground must toggle the feature accordingly (there is an endpoint on LLS to check that).
The playground UI must surface flagged categories clearly and support fallback or refusal.
Users won't be able to bring custom guardrails and models in the MVP (e.g., no custom llama guard).
Before starting, we should run a quick POC using our current LLS setup with TrustyAI to validate input/output shields. Someone from LLS should assist Crimson with BFF integration and the test.

Some useful links:
[https://docs.redhat.com/en/documentation/red_hat_openshift_ai_cloud_service/1/html/monitoring_data_science_models/using-llama-stack-with-trustyai_monitor#using-guardrails-orchestrator-with-llama-stack_monitor](https://docs.redhat.com/en/documentation/red_hat_openshift_ai_cloud_service/1/html/monitoring_data_science_models/using-llama-stack-with-trustyai_monitor#using-guardrails-orchestrator-with-llama-stack_monitor)

## SME (2) — 2025-11-24

Trusty AI Guardrails will be the default, but in future we are going to support Nvidia Nemo guardrails

## SME (1) — 2025-11-24

cc    and , we will be holding a refinement session soon, once a STRAT is created. This is a heads up to get ahead of this ask and see how we can align as early as possible.

We will need a point of contact from each of your teams, so we can streamline comms..

Thanks!

## SME (3) — 2025-12-05

for docs around this features, please include   (writers for the safety team) into the discussions.
