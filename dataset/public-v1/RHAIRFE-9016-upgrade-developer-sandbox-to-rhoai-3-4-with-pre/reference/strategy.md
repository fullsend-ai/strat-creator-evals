---
strat_id: RHAISTRAT-9016
title: Upgrade Developer Sandbox to RHOAI 3.4 with Pre-Configured Feature Experiences
source_rfe: RHAIRFE-9016
jira_key: RHAISTRAT-9016
priority: Major
status: Refined
workflow: null
---
## Business Need (from RFE)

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

### TL;DR

Upgrade the Developer Sandbox cluster from RHOAI 2.25 to RHOAI 3.4, then deploy pre-configured feature experiences — MaaS models accessible via GenAI Studio, pre-run MLflow experiments, pre-populated AI Hub entries, and workbench hardware profiles — so that trial users and field teams can explore flagship 3.x capabilities immediately after login without any manual configuration.

**Components**: rhods-operator (platform upgrade), odh-dashboard (feature UI), models-as-a-service/MaaS (model endpoints), mlflow-operator/mlflow (experiment tracking), model-registry (AI Hub catalog/registry), notebooks (workbench images), GenAI Studio (gen-ai-ui module)

### Technical Approach

This strategy covers two distinct work streams: (1) the platform upgrade from RHOAI 2.25 to 3.4 on the Sandbox cluster, and (2) the post-upgrade configuration of pre-built feature experiences. The upgrade itself is a standard RHOAI version migration; the feature configuration is the substantive engineering work.

**Platform upgrade (RHOAI 2.25 to 3.4).** The RHOAI 3.x series introduces fundamental architectural changes: Gateway API replaces OpenShift Route-based ingress, rhods-operator manages 16 component controllers via an action-based reconciliation pipeline, and Module Federation replaces the monolithic dashboard UI (architecture context: PLATFORM.md). The upgrade path must account for these breaking changes — this is not a simple version bump. The recommended approach is a clean install of RHOAI 3.4 on the Sandbox cluster rather than an in-place upgrade from 2.25, given the 2.25-to-3.4 gap spans the entire 3.x architectural transition (Gateway API, kube-auth-proxy replacing Route-based auth, Module Federation dashboard).

The DataScienceCluster CR must enable the following components: Dashboard, KServe, Model Registry, MLflow Operator, Notebooks, and MaaS. The DSCInitialization CR provisions the Gateway API ingress stack (GatewayClass, Gateway, EnvoyFilter with ext_authz, kube-auth-proxy) in the `openshift-ingress` namespace (architecture context: PLATFORM.md). MaaS, MLflow, and GenAI Studio are all GA in RHOAI 3.4 (confirmed by RFE comment, an SME reviewer, 2026-05-12).

**Multi-tenancy for shared Sandbox environment.** The Sandbox is a shared cluster with 400 new users/month and 145 active weekly users. The multi-tenancy design is critical because Sandbox users share infrastructure but must not interfere with each other's experiences or consume shared resources disproportionately.

For MaaS: The MaaS platform implements multi-tenant access through MaaSAuthPolicy and MaaSSubscription CRDs with Kuadrant/Authorino policy enforcement (architecture context: models-as-a-service.md). Pre-configured MaaSSubscription resources define per-user token rate limits that prevent any single user from exhausting GPU resources. The rate limits must be tuned to allow completion of a full demo session (the RFE acceptance criterion) — this means sufficient token budget for a meaningful GenAI Studio conversation (estimated 2,000-4,000 tokens per session) without throttling during normal use.

For MLflow: MLflow supports workspace isolation via the `kubernetes-namespaced` auth plugin, where each Kubernetes namespace maps to an MLflow workspace (architecture context: mlflow.md). In the Sandbox, pre-run experiment results should be visible to all users in a shared namespace, while user-created experiments are isolated per user namespace.

For Notebooks: Kubeflow Notebook Controllers manage per-user workbench pods as StatefulSets in user data science namespaces (architecture context: notebooks.md). Each user gets their own namespace with resource quotas applied at the namespace level. HardwareProfile CRDs define available compute configurations.

**Pre-configured MaaS and GenAI Studio experience.** Deploy 2-3 models as MaaS endpoints accessible through GenAI Studio (AI Playground). The model selection depends on available GPU allocation in the Sandbox cluster (RFE open question), but should include at least one chat-capable model for the GenAI Studio conversation experience. Models are served via KServe LLMInferenceService, with MaaSModelRef CRDs mapping them to the MaaS control plane. MaaSAuthPolicy CRDs grant access to all authenticated Sandbox users. The GenAI Studio (gen-ai-ui module on port 8143) connects to OGX (formerly Llama Stack) Distribution for model interaction, vector stores, and file uploads (architecture context: odh-dashboard.md).

Tool calling capabilities (web search, file search/RAG) require pre-registered MCP servers and pre-configured vector stores. The model-metadata-collection component manages MCP server catalogs with three tiers: Red Hat, partner, and community (architecture context: model-metadata-collection.md). Pre-register relevant MCP servers so users can view and copy endpoint details from AI Asset Endpoints.

The Tier management UI must be hidden from non-admin Sandbox users. The MaaS UI module (maas-ui on port 8243) exposes tier management via `/api/v1/tiers/*` endpoints with admin-only access gated by SubjectAccessReview (architecture context: odh-dashboard.md). Ensure the dashboard's OdhDashboardConfig feature flags disable tier management visibility for non-admin users.

**Pre-configured MLflow experience.** Deploy an MLflow instance via the MLflow Operator and seed it with pre-run experiment results. The MLflow Operator manages MLflow tracking server lifecycle on OpenShift via Helm-based reconciliation (architecture context: PLATFORM.md). Create at least one experiment with completed runs containing metrics, parameters, and artifacts so users landing on the MLflow UI see a populated experiment tracking experience rather than an empty state. The mlflow-ui module (port 8343) renders experiment data in the dashboard (architecture context: odh-dashboard.md).

**Pre-configured AI Hub experience.** Populate the Model Registry and Model Catalog with pre-deployed model entries. The Model Registry (model-registry) stores registered models, model versions, and artifacts (architecture context: model-registry.md). The Model Catalog Server aggregates metadata from YAML catalogs and HuggingFace sources (architecture context: model-registry.md). Pre-register the deployed MaaS models with their endpoints, status, and metadata so users see populated model entries in AI Hub. The model-registry-ui module (port 8043) renders model browsing, registration, and management (architecture context: odh-dashboard.md).

**Pre-configured workbench experience.** Create HardwareProfile CRDs with Sandbox-appropriate compute configurations (CPU-only profiles, since GPU allocation is shared). Pre-populate at least one quickstart guide accessible via the dashboard to help new users orient themselves. The Notebooks component produces workbench images (JupyterLab, Code-Server, RStudio) with ML framework packages (architecture context: notebooks.md).

### Affected Components

| **Component** | **Change** | **Owner Team** |
| --- | --- | --- |
| rhods-operator | Upgrade from 2.25 to 3.4; configure DSCInitialization and DataScienceCluster CRs for Sandbox | Platform / Operator |
| odh-dashboard | Configure OdhDashboardConfig for Sandbox feature flags; hide tier management for non-admin users | Dashboard |
| models-as-a-service (MaaS) | Deploy MaaS controller; create Tenant, MaaSModelRef, MaaSAuthPolicy, MaaSSubscription CRs for pre-configured models | MaaS |
| KServe | Deploy LLMInferenceService for pre-configured MaaS models | Serving |
| mlflow-operator | Deploy MLflow instance; seed pre-run experiment data | MLflow |
| model-registry | Pre-register deployed models with endpoints and metadata in Model Registry and Model Catalog | AI Hub |
| notebooks | Configure HardwareProfile CRDs with Sandbox-appropriate profiles | Notebooks |
| GenAI Studio (gen-ai-ui) | No code changes — configure OGX (formerly Llama Stack) Distribution and MCP servers for tool calling | GenAI / TrustyAI |

### Impacted Teams

| **Team** | **Components Owned** | **Involvement** |
| --- | --- | --- |
| Platform / Operator | rhods-operator | Cluster upgrade from 2.25 to 3.4; Gateway API ingress provisioning |
| Developer Sandbox team | Sandbox cluster infrastructure | Cluster access, resource quotas, GPU allocation, user onboarding flow |
| MaaS | models-as-a-service | MaaS CRD configuration; rate limiting tuning for demo sessions |
| Serving | KServe | LLMInferenceService deployment for MaaS models |
| Dashboard | odh-dashboard | Feature flag configuration; quickstart authoring |
| MLflow | mlflow-operator, mlflow | MLflow instance deployment; experiment seeding |
| AI Hub | model-registry, model-metadata-collection | Model Registry population; MCP server catalog configuration |
| UXD | N/A | Quickstart design; validate Sandbox first-use experience |

### High Level Requirements

- [P0] Sandbox cluster is upgraded from RHOAI 2.25 to RHOAI 3.4 (stable release)
- [P0] Users can chat with a pre-configured MaaS model through GenAI Studio immediately after login, with no setup required
- [P0] Users can view pre-deployed models with endpoints, status, and metadata in AI Hub
- [P0] Users can launch MLflow and view pre-run experiment results from the dashboard
- [P0] Users can create a workbench with pre-populated hardware profiles
- [P0] Tier management UI is hidden from non-admin Sandbox users
- [P1] Users can use tool calling capabilities (web search, file search/RAG) in GenAI Studio with pre-registered models
- [P1] Users can view and copy MCP server endpoint details from AI Asset Endpoints
- [P1] MaaS rate-limiting is configured to allow users to complete a full demo session without throttling
- [P1] At least one quickstart is pre-installed and accessible to guide new users
- [P2] OOTB ServingRuntime configured for users to experience model deployment flow with a small CPU-based model (RFE open question)
- [P2] Guided activity path for new users (similar to developers.redhat.com/developer-sandbox/activities) (RFE open question)

### Dependencies

| **Dependency** | **Type** | **Status** | **Impact if Blocked** |
| --- | --- | --- | --- |
| RHOAI 3.4 GA availability | Internal (Release) | Exists | Cannot upgrade Sandbox without a GA release |
| GPU allocation in Sandbox cluster | Internal (Infrastructure) | Needs validation | Determines which models can be deployed and how many; insufficient GPU blocks MaaS/GenAI Studio experience |
| Sandbox cluster admin access | Internal (DevSandbox team) | Exists | Cannot perform upgrade or configuration without cluster access |
| MaaS controller and API readiness in 3.4 | Internal (MaaS team) | Exists (GA in 3.4) | MaaS functionality depends on controller/API being production-ready |
| MLflow Operator readiness in 3.4 | Internal (MLflow team) | Exists (GA in 3.4) | MLflow experience depends on operator being production-ready |
| OGX (formerly Llama Stack) Distribution availability | Internal (GenAI/TrustyAI) | Exists | GenAI Studio requires OGX Distribution for model interaction |
| Kuadrant/Authorino availability on Sandbox cluster | Internal (Infrastructure) | Needs validation | MaaS authentication and rate limiting require Kuadrant/Authorino (architecture context: models-as-a-service.md) |

### Non-Functional Requirements

- **Multi-Tenancy**: Sandbox is a shared cluster with 400 new users/month. MaaS token rate limits must prevent resource exhaustion by any single user while allowing completion of a full demo session (RFE). MLflow workspace isolation via `kubernetes-namespaced` auth plugin ensures per-namespace data separation (architecture context: mlflow.md). Notebook workbenches deploy as per-user StatefulSets with namespace-level resource quotas (architecture context: notebooks.md).
- **Security**: Authentication enforced via the Gateway API ingress chain — GatewayClass, Gateway, EnvoyFilter with ext_authz, kube-auth-proxy for OIDC/OAuth (architecture context: PLATFORM.md). MaaS uses Kuadrant/Authorino for policy enforcement with credential stripping before forwarding to model backends (architecture context: models-as-a-service.md). Sandbox users must not be able to access admin-only APIs (tier management, cluster configuration).
- **Availability**: Pre-configured experiences must be functional end-to-end on the Sandbox cluster (RFE success criteria). The odh-dashboard deploys with 2 replicas with pod anti-affinity across zones (architecture context: odh-dashboard.md). MaaS models served via KServe with configurable HPA-based autoscaling (architecture context: PLATFORM.md).
- **Backwards Compatibility**: The upgrade from 2.25 to 3.4 is a breaking change (Gateway API replaces Routes, Module Federation replaces monolithic dashboard). Any existing Sandbox user data or configurations from 2.25 will not carry forward — this is a clean install, not an in-place migration. Communicate this to users via Sandbox documentation.

### Out-of-Scope

- User-triggered model deployment — shared namespace with no dedicated GPU for individual users (RFE scope)
- Feature Store enablement — deferred to RHOAI 3.5 (RFE scope)
- Pipeline server enablement — requires further discussion on resource quotas (RFE scope)
- Cloud marketplace listing and trial-to-paid conversion path — future discussion (RFE scope)
- Analytics instrumentation — covered in a separate RFE (RFE scope)
- Custom model fine-tuning or training on the Sandbox — resource constraints prohibit
- Multi-cluster Sandbox deployment — single cluster only
- Automated provisioning/teardown of per-user Sandbox environments — existing Sandbox provisioning flow continues

### Acceptance Criteria (Proposed — requires PM/Engineering validation)

- Given a new user logging into the Sandbox,
  when they navigate to the RHOAI dashboard,
  then the dashboard renders on RHOAI 3.4 with GenAI Studio, AI Hub, MLflow, and MaaS visible in the navigation,
  measured by: RHOAI version reported as 3.4 in the dashboard; all four feature areas accessible without errors.

- Given a user in the Sandbox,
  when they open GenAI Studio (AI Playground),
  then at least one pre-configured MaaS model is available for chat with no setup required,
  measured by: model appears in model selector; user can send a message and receive a response within 30 seconds.

- Given a user in the Sandbox using GenAI Studio,
  when they attempt to use tool calling (web search or file search/RAG),
  then pre-registered tool capabilities are available and functional,
  measured by: tool options are visible in the UI; tool invocation returns results.

- Given a user in the Sandbox,
  when they navigate to AI Hub,
  then pre-deployed models are visible with endpoints, status, and metadata,
  measured by: at least 2 models listed with "Available" status, endpoint URLs, and model metadata populated.

- Given a user in the Sandbox,
  when they navigate to AI Asset Endpoints,
  then MCP server endpoint details are visible and copyable,
  measured by: at least one MCP server listed with endpoint URL that can be copied to clipboard.

- Given a user in the Sandbox,
  when they launch MLflow from the dashboard,
  then pre-run experiment results are displayed,
  measured by: at least one experiment with completed runs, metrics, and parameters visible.

- Given a user in the Sandbox,
  when they create a new workbench,
  then pre-populated hardware profiles are available for selection,
  measured by: at least one Sandbox-appropriate hardware profile appears in the hardware profile selector.

- Given a non-admin Sandbox user,
  when they access the MaaS UI,
  then the tier management interface is not visible,
  measured by: tier management navigation items and pages are absent from the rendered UI.

- Given a user completing a demo session in GenAI Studio,
  when they send multiple messages in a conversation,
  then rate limiting does not interrupt the session before a reasonable demo is completed,
  measured by: a user can exchange at least 10 messages without hitting rate limit errors.

- At least one quickstart guide is pre-installed and accessible from the dashboard, measured by: quickstart tile is visible on the dashboard home page and launches without errors.

### Effort Estimate

**M (Medium, 3-5 sprints)** — The platform upgrade is a well-understood operation, but the 2.25-to-3.4 gap is significant due to architectural changes (Gateway API, Module Federation). The post-upgrade configuration involves multiple components but follows established patterns (CRD creation, OdhDashboardConfig, model deployment). The primary complexity is: (1) validating the clean install path from 2.25 to 3.4 on the Sandbox cluster, (2) GPU resource planning for MaaS model deployment, (3) tuning MaaS rate limits for the shared environment, and (4) coordinating with the Developer Sandbox team for cluster access and user onboarding flow changes. Each feature experience (GenAI Studio, MLflow, AI Hub, workbenches) is independently configurable, enabling parallel work streams.

### Risks

| **Risk** | **Impact** | **Mitigation** |
| --- | --- | --- |
| Insufficient GPU allocation in Sandbox cluster for MaaS model deployment | Cannot deploy chat-capable models; GenAI Studio experience broken | Assess current GPU allocation with DevSandbox team before planning; identify minimum viable model set (e.g., one small chat model); negotiate additional GPU quota if needed. |
| RHOAI 3.4 features have rough edges that create poor first impressions | Trial users form negative opinions based on beta-quality experiences | An SME reviewer (2026-05-12) confirmed MaaS and MLflow are GA in 3.4 and GenAI Studio has sufficient stability. Run E2E validation of all pre-configured experiences before opening to users; establish a staged rollout to catch issues early. |
| Kuadrant/Authorino not deployed on Sandbox cluster | MaaS authentication and rate limiting non-functional | Validate Kuadrant/Authorino availability as a prerequisite before upgrade; coordinate installation with platform/infrastructure team if not present. |
| 2.25-to-3.4 upgrade causes unexpected user disruption | Existing Sandbox users lose access or see errors during transition | Schedule upgrade during low-traffic window; communicate maintenance window to users; prepare rollback plan (restore 2.25 from backup if critical issues emerge). |
| MaaS rate limits either too restrictive (users throttled during demos) or too permissive (GPU exhaustion) | Poor demo experience or cluster resource exhaustion | Start with conservative rate limits; monitor usage patterns during first week; iterate based on real user behavior data. |
| Sandbox user onboarding flow incompatible with RHOAI 3.4 auth model | Users cannot log in or are assigned incorrect permissions | Coordinate with DevSandbox team to validate authentication flow against Gateway API + kube-auth-proxy + OIDC model in 3.4 before go-live. |

### Assumptions

- GPU allocation sufficient for 2-3 MaaS model deployments is available or can be obtained for the Sandbox cluster — needs validation
- Kuadrant/Authorino is available or can be installed on the Sandbox cluster — needs validation
- The Developer Sandbox team will provide cluster admin access for the upgrade — confirmed (an SME reviewer actively reviewing the RFE as of 2026-05-11)
- MaaS, MLflow, and GenAI Studio are GA-quality in RHOAI 3.4 — confirmed (an SME reviewer, 2026-05-12: "MaaS, MLFlow are both GA in 3.4. GenAI studio has enough stability to be exposed to sandbox users")
- A clean install of RHOAI 3.4 is acceptable (no in-place upgrade from 2.25 required) — needs validation with DevSandbox team
- Existing Sandbox user data from 2.25 does not need to be preserved across the upgrade — needs validation

### Open Questions

| **Question** | **Why It Matters** | **Owner** |
| --- | --- | --- |
| Which 2-3 models should be deployed, given the GPU allocation available in the Sandbox cluster? | Model selection determines GPU requirements, MaaS configuration, and the quality of the GenAI Studio experience | PM / DevSandbox team |
| What is the current GPU allocation for the Sandbox cluster, and can it be expanded? | Insufficient GPU blocks the entire MaaS/GenAI Studio experience | DevSandbox team / Infrastructure |
| Should an OOTB ServingRuntime be configured for users to experience the model deployment flow with a small CPU-based model? | Would provide a "deploy your own model" experience without GPU, but adds configuration complexity | PM / Serving |
| Should a guided activity path be provided (similar to developers.redhat.com/developer-sandbox/activities)? | Would improve onboarding but requires content creation and UXD design | PM / UXD |
| Is Kuadrant/Authorino currently deployed on the Sandbox cluster? | MaaS rate limiting and authentication depend on it | DevSandbox team |
| What is the timeline expectation for the upgrade? | An SME reviewer (2026-05-11) asked about deadlines; alignment needed between PM, DevSandbox, and Engineering | PM / DevSandbox team |
| Does the existing Sandbox user provisioning flow need changes for the RHOAI 3.4 auth model (Gateway API + kube-auth-proxy)? | Authentication flow changes could break user onboarding if not addressed | DevSandbox team |
| What MaaS token rate limit values allow a complete demo session without throttling? | No rate limit target specified in RFE — needs empirical testing or PM guidance | PM / MaaS / Engineering |

### Supporting Documentation

- Source RFE: RHAIRFE-9016
- Architecture context: PLATFORM.md, odh-dashboard.md, models-as-a-service.md, mlflow.md, model-registry.md, model-metadata-collection.md, notebooks.md (rhoai-3.5-ea.1)
- Overlay applied: 0002 — Go SDK available for MLflow (informational, not directly impacting Sandbox configuration)
- sandbox.redhat.com — current Sandbox entry point
- Design doc: *To be created*
- ADR: *To be created if needed*

### Prerequisites & Process Gates

| **Prerequisite** | **Status** | **Notes** |
| --- | --- | --- |
| Architecture Review | *Pending human review* | Upgrade path from 2.25 to 3.4 needs architectural validation |
| ODH/RHOAI Build Onboarding | *Pending human review* | All components already onboarded in RHOAI 3.4 |
| Licence Validation | *Pending human review* | All components ship with RHOAI 3.4 |
| Accelerator/Package Support | *Pending human review* | GPU allocation for MaaS models needs validation |
| Documentation Support | *Pending human review* | Sandbox-specific documentation and quickstarts needed |
| UXD Support | *Pending human review* | Quickstart design; validate first-use experience |
| Performance Team Support | *Pending human review* | MaaS rate limit tuning; shared cluster resource validation |

## Staff Engineer / SME Input

*Add technical corrections, architectural direction, component preferences, or domain expertise below. Write in declarative, cumulative form — statements that remain valid across refinement iterations. This input takes priority over architecture context when they conflict. After review: address findings, then remove the needs-attention label from Jira.*
