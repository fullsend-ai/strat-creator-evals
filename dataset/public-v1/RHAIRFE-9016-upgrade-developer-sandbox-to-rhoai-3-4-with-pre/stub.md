---
strat_id: STRAT-9016
title: Upgrade Developer Sandbox to RHOAI 3.4 with Pre-Configured Feature Experiences
source_rfe: RHAIRFE-9016
jira_key: null
priority: Major
status: Draft
workflow: null
latest_diff: null
---
## Business Need (from RFE)
# RHAIRFE-9016 — Upgrade Developer Sandbox to RHOAI 3.4 with Pre-Configured Feature Experiences

**Priority:** Major
**Status:** New

## Summary

The Developer Sandbox needs to be upgraded from RHOAI 2.25 to 3.4 so that trial users encounter a modern, representative experience of the product. The current Sandbox lacks every flagship 3.x capability — MaaS, GenAI Studio, MLFlow, and AI Hub — causing first impressions to misrepresent what RHOAI can do. The upgraded Sandbox must present pre-configured, ready-to-use experiences that let users explore key features immediately without setup, serving as both a feature exploration tool for trial users and a zero-setup demo environment for the field.

## Problem Statement

Today, 400 new users per month and 145 active weekly users land on a Sandbox running RHOAI 2.25 — a version that predates every major 3.x capability. Users cannot try MaaS, GenAI Studio, MLFlow, or AI Hub, which are the product's current differentiators. This means:

- Trial users form first impressions based on a stale product surface, making it impossible to evaluate RHOAI's current value proposition.
- Field teams cannot use the Sandbox for quick customer demos or screen captures without significant manual setup on separate environments.
- TP features (MaaS, GenAI Studio, MLFlow) get no organic external user exposure for validation before GA, limiting the feedback signal available for GA planning.

## Affected Customers

- **Developer Sandbox trial users** — 400 new users/month, 145 active/week. External developers, data scientists, and ML engineers evaluating RHOAI through the free trial at sandbox.redhat.com.
- **Red Hat field teams** — Sales engineers and solution architects who need a quick, shareable demo link for customer presentations with minimal setup.
- **Prospective customers** — Potential buyers whose first product interaction is the Sandbox trial.

## Business Justification

- **Strategic investment in trial-to-conversion funnel**: The Sandbox is the primary self-service entry point for RHOAI. An outdated trial undermines marketing and demand generation investments driving users to sandbox.redhat.com.
- **First impressions and brand perception**: Users forming opinions based on a 2.25 experience cannot see the capabilities that differentiate RHOAI 3.x from competitors (AWS Bedrock, Azure AI Foundry), leading to premature negative conclusions.
- **Field enablement**: The Sandbox is the lowest-friction demo tool available to the field. An upgraded Sandbox with pre-configured experiences eliminates the need for field teams to maintain separate demo environments.
- **TP feature validation**: Exposing MaaS, GenAI Studio, and MLFlow to 400+ new users/month provides statistically significant usage data that is difficult to obtain from production customer clusters alone.

## User Scenarios

1. **As a developer evaluating RHOAI**, I want to log into the Sandbox and immediately chat with an AI model through GenAI Studio, so I can assess whether RHOAI's model serving and playground capabilities meet my needs — without configuring anything.
2. **As a sales engineer preparing a customer demo**, I want to share a sandbox.redhat.com link and walk a prospect through AI Hub, MaaS endpoints, and MLFlow in a live environment, so I can show the product's current capabilities without maintaining a separate demo cluster.
3. **As a data scientist exploring RHOAI**, I want to see pre-deployed models with their endpoints in AI Hub, launch MLFlow to view experiment tracking, and create a workbench — all available out of the box — so I can understand the breadth of the platform in a single trial session.

## Acceptance Criteria

- [ ] Sandbox is running RHOAI 3.4 (stable release)
- [ ] Users can chat with a pre-configured MaaS model through GenAI Studio (AI Playground) immediately after login, with no setup required
- [ ] Users can use tool calling capabilities (web search, file search/RAG) in GenAI Studio with pre-registered models
- [ ] Users can view pre-deployed models with endpoints, status, and metadata in AI Hub (Model Catalog, Registry, Deployments)
- [ ] Users can view and copy MCP server endpoint details from AI Asset Endpoints
- [ ] Users can launch MLFlow and view pre-run experiment results from the dashboard
- [ ] Users can create a workbench with pre-populated hardware profiles
- [ ] At least one quickstart is pre-installed and accessible to guide new users
- [ ] MaaS rate-limiting is configured to allow users to complete a full demo session without throttling
- [ ] Tier management UI is not visible to non-admin Sandbox users

## Success Criteria

- Sandbox users can explore all flagship 3.x features (MaaS, GenAI Studio, MLFlow, AI Hub) within a single trial session without any manual configuration.
- Field teams can use the Sandbox link as a self-service demo tool for customer presentations.
- All pre-configured experiences are functional end-to-end on the Sandbox cluster.

## Scope

### In Scope

- Upgrading the Sandbox cluster from RHOAI 2.25 to 3.4
- Enabling and configuring MaaS, GenAI Studio, MLFlow, and AI Hub features
- Deploying pre-configured models, experiments, and hardware profiles
- Setting appropriate resource quotas and rate limits for the shared Sandbox environment
- E2E validation of all pre-configured experiences

### Out of Scope

- User-triggered model deployment (shared namespace, no dedicated GPU for individual users)
- Feature Store enablement (deferred to 3.5)
- Pipeline server enablement (requires further discussion on resource quotas)
- Cloud marketplace listing and trial-to-paid conversion path (future discussion)
- Analytics instrumentation (covered in a separate RFE)

## Open Questions

- Which 3 models should be deployed, given the GPU allocation available in the Sandbox cluster?
- Should an OOTB ServingRuntime be configured for users to experience the model deployment flow with a small CPU-based model?
- Should a guided activity path be provided (similar to developers.redhat.com/developer-sandbox/activities)?

## Strategy (AI Generated by Agentic SDLC Pipeline)
<!-- DO NOT manually modify this section. It is generated and maintained by the pipeline. -->
<!-- Use the Staff Engineer / SME Input section below to provide corrections or guidance. -->
<!-- To be filled by /strategy-refine -->

## Staff Engineer / SME Input

*Add technical corrections, architectural direction, component preferences, or domain expertise below. Write in declarative, cumulative form — statements that remain valid across refinement iterations. This input takes priority over architecture context when they conflict. After review: address findings, then remove the needs-attention label from Jira.*
