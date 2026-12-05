# Comments: RHAIRFE-9017

## automation bot — 2026-07-16

automation bot Split child 1 of 6: Inference Pool Observability Correlation Across Components

```
---
rfe_id: [internal reference]
title: Inference Pool Observability Correlation Across Components
priority: Major
status: Draft
size: M
parent_key: [internal reference]
original_labels: null
---
## Summary

Operators running inference workloads on Red Hat AI cannot perform root-cause analysis without manually collecting and cross-referencing logs from individual inference engines, GPU operators, gateways, and model runtimes. When an inference request degrades (e.g., an engine stalls and traffic is rescheduled), there is no unified view connecting a latency spike metric to the specific vLLM log entry to the routing decision that triggered failover. Operators need a correlation capability linking metrics, traces, and logs across inference pool components so they can diagnose issues in minutes rather than hours.

**Split from**: RHAIRFE-9017 (via [internal reference])

## Problem Statement

Red Hat AI's monitoring stack exposes infrastructure-level metrics (GPU utilization, pod status, request counts) but provides no correlation linking metrics, traces, and logs across inference service components. When an inference pool experiences latency spikes or request rescheduling, operators must SSH into individual pods, pull logs from each component (vLLM, inference pool router, GPU operator), and manually correlate timestamps to identify the root cause.

Current workaround: manual log aggregation across pods with manual timestamp correlation, which takes hours and is error-prone.

## Affected Customers

| Customer/Partner | Segment | Deployment Pattern |
| --- | --- | --- |
| ITConsulting001 | Enterprise | Multi-tenant LLM-as-a-Service + Model-as-a-Service |
| Broad | Any RHOAI customer running inference at scale | Single or multi-tenant |

## Business Justification

ITConsulting001 articulated concrete gaps in correlated observability during discovery sessions: operators cannot debug inference pool failover without manually collecting logs from each pod. This gap affects all RHOAI customers running inference at scale, regardless of tenancy model. Correlated observability is table-stakes for operating AI inference workloads at production scale — without it, operators spend hours on root-cause analysis that should take minutes.

## User Scenarios

1. **Inference Pool Failover Root-Cause:** As a platform operator, I need to navigate from a latency spike metric alert on an inference endpoint to the correlated vLLM logs (showing the stall reason), routing decision logs (showing rescheduling), and GPU metrics (showing the degraded engine's state) in a single view, so I can diagnose the root cause without manually collecting logs from each pod.

2. **Platform Team SLA Breach Investigation:** As a platform operator, when a latency or throughput SLA is breached (e.g., TTFT > 2s), I need to trace from the SLA metric breach to model runtime logs to the underlying GPU condition using a correlated view, so I can identify and resolve the root cause efficiently.

## Acceptance Criteria

- [ ] A correlation capability is deployable as part of the Red Hat AI Monitoring Stack (not a separate manual deployment)
- [ ] Given a latency spike metric on an inference endpoint, an operator can navigate to correlated vLLM logs, routing decision logs, and GPU operator events without manual log collection
- [ ] Published documentation covers configuring and using signal correlation for AI inference workloads

## Success Criteria

- Operator mean-time-to-root-cause for inference pool issues is reduced from hours (manual log aggregation) to minutes (correlated view navigation)

## Scope

### In Scope
- Correlation capability deployment as a managed component of the RHOAI monitoring stack
- Metric-to-log-to-trace correlation rules for inference pool components (vLLM, routing, GPU operator)
- Documentation for configuring and using inference workload correlation

### Out of Scope
- Multi-tenant signal isolation (separate RFE: [internal reference])
- Session/call ID to token correlation via AI gateway (separate RFE)
- Agentic request end-to-end tracing (separate RFE)
- Pre-built AI-powered correlation rules for guardrail validation, OOM detection, etc. (separate RFE)
- GPU-to-model causal chain debugging for GPU resource exhaustion scenarios (separate RFE)

```

## automation bot — 2026-07-16

automation bot Split child 2 of 6: Multi-Tenant Observability Signal Isolation for Inference Deployments

```
---
rfe_id: [internal reference]
title: Multi-Tenant Observability Signal Isolation for Inference Deployments
priority: Major
status: Draft
size: S
parent_key: [internal reference]
original_labels: null
---
## Summary

In multi-tenant inference deployments (LLM-as-a-Service, Model-as-a-Service), there is no mechanism ensuring that observability signals respect tenant boundaries. Platform teams need full-stack visibility for root-cause analysis, while tenants should see only their own request-level signals. Without tenant-scoped observability, platform operators cannot provide self-service monitoring to tenants without risking cross-tenant data exposure.

**Split from**: RHAIRFE-9017 (via [internal reference])

## Problem Statement

Multi-tenant inference deployments on Red Hat AI lack observability isolation between tenants. When multiple tenants share inference infrastructure, all observability signals (logs, metrics, traces) are visible to anyone with monitoring access. There is no enforcement ensuring that Tenant A cannot see Tenant B's request-level logs, metrics, or traces. This blocks platform teams from offering self-service observability to tenants and creates a security/compliance gap for enterprise multi-tenant AI platforms.

Current workaround: platform teams either restrict all observability access (tenants get no self-service visibility) or accept the risk of cross-tenant signal exposure.

## Affected Customers

| Customer/Partner | Segment | Deployment Pattern |
| --- | --- | --- |
| ITConsulting001 | Enterprise | Multi-tenant LLM-as-a-Service + Model-as-a-Service |
| Broad | Any RHOAI customer operating multi-tenant inference | Multi-tenant |

## Business Justification

ITConsulting001 identified the absence of tenant-scoped observability as a gap blocking their multi-tenant LLM-as-a-Service and Model-as-a-Service operations. Multi-tenant observability isolation is a security and compliance requirement for enterprise AI platforms — without it, platform operators cannot safely provide tenants with self-service access to their own inference metrics and logs.

## Acceptance Criteria

- [ ] In a multi-tenant deployment, observability signal visibility respects tenant boundaries: tenants see only their own request-level signals (logs, metrics, traces)
- [ ] Platform teams retain full-stack visibility across all tenants for root-cause analysis

## Success Criteria

- Multi-tenant observability isolation passes security review: no cross-tenant signal leakage

## Scope

### In Scope
- Tenant-scoped access enforcement for observability signals (logs, metrics, traces)
- Platform team full-stack visibility alongside tenant-scoped views

### Out of Scope
- Cross-component signal correlation engine (separate RFE: [internal reference])
- Session/call ID to token correlation via AI gateway (separate RFE)
- Agentic request end-to-end tracing (separate RFE)

```

## automation bot — 2026-07-16

automation bot Split child 3 of 6: GPU-to-Model-to-Client Causal Chain Observability

```
---
rfe_id: [internal reference]
title: GPU-to-Model-to-Client Causal Chain Observability
priority: Major
status: Draft
size: S
parent_key: RHAIRFE-9017
original_labels: null
---
## Summary

When a GPU approaches resource exhaustion (e.g., KV cache full, decode capacity exceeded) and a vision-language model or inference engine begins rejecting or queuing traffic, operators have no way to trace the causal chain from the GPU resource condition through model runtime behavior to client-visible metric degradation. Debugging requires manually joining GPU operator metrics, vLLM-level KV cache metrics, and client-facing latency/rejection metrics across different metric sources with different label dimensions.

**Split from**: RHAIRFE-9017

## Problem Statement

Red Hat AI operators running GPU-intensive inference workloads (especially vision-language models) face a specific debugging challenge when GPU resources are exhausted. The causal chain -- GPU memory/KV cache full, model runtime begins rejecting requests, clients see elevated error rates or latency -- spans three distinct metric/log sources (NVIDIA DCGM Exporter, vLLM runtime, inference endpoint metrics) with no correlation between them. Operators must manually query each source, align timestamps, and infer causality.

This is distinct from general inference pool debugging because it specifically involves cross-stack metric joining between GPU operator infrastructure metrics and application-level model runtime metrics -- two systems with different label dimensions and no shared identifiers.

Current workaround: operators manually query DCGM Exporter for GPU memory metrics, separately query vLLM for KV cache and rejection metrics, and separately query inference endpoint metrics, then manually correlate by timestamp.

## Affected Customers

| Customer/Partner | Segment | Deployment Pattern |
| --- | --- | --- |
| Telco002 | Telecom | VLM-based inference workloads with GPU resource constraints |
| Broad | Any RHOAI customer running GPU-intensive inference | Single/multi-tenant |

## Business Justification

Telco002 articulated this specific gap during discovery sessions: when a VLM rejects traffic due to GPU resource exhaustion, tracing the causal chain from GPU condition to model behavior to client impact requires manual cross-system investigation. For telecom workloads with strict availability requirements, this debugging gap directly impacts service restoration time. The GPU-to-model causal chain is a distinct observability need from general inference pool debugging because it requires joining metrics across the GPU operator boundary.

## User Scenarios

1. **GPU Exhaustion Root-Cause:** As a platform operator, when client-facing metrics show request rejections from a VLM endpoint, I need to see the causal chain: GPU memory/KV cache exceeded capacity, causing the model runtime to begin rejecting requests, resulting in the client-visible error rate spike -- all in a single correlated view, so I can determine whether the root cause is GPU capacity, model configuration, or traffic volume.

## Acceptance Criteria

- [ ] Given a GPU resource exhaustion event (e.g., KV cache > 90%), the system shows the causal chain from GPU condition to model runtime behavior (rejection, queuing) to client-facing metric degradation
- [ ] The correlation joins GPU operator metrics (DCGM Exporter) with model runtime metrics (vLLM KV cache, rejection counts) and inference endpoint metrics despite different label dimensions
- [ ] The causal chain is navigable from any entry point: starting from the client-visible rejection, from the model runtime rejection log, or from the GPU resource metric

## Success Criteria

- Operators can trace GPU-to-client causal chains without manually querying three separate metric/log sources
- Time to identify GPU resource exhaustion as root cause is reduced from manual cross-system investigation to single-view navigation

```

## automation bot — 2026-07-16

automation bot Split child 4 of 6: Session-to-Token Cost Attribution via AI Gateway

```
---
rfe_id: [internal reference]
title: Session-to-Token Cost Attribution via AI Gateway
priority: Major
status: Draft
size: S
parent_key: RHAIRFE-9017
original_labels: null
---
## Summary

For workloads with external session identifiers (call ID, party ID, session ID), operators and business stakeholders cannot correlate those identifiers with internal token consumption metrics, model invocations, and latency data at the AI gateway layer. This prevents per-session cost attribution, usage auditing, and session-level performance analysis.

**Split from**: RHAIRFE-9017

## Problem Statement

Customers with session-based inference workloads (e.g., telecom call processing, customer service conversations) assign external identifiers to each session or interaction. These identifiers do not propagate through the Red Hat AI inference stack into observability signals. When a business stakeholder asks "how many tokens did session X consume?" or "what was the end-to-end latency for call Y?", there is no way to answer without manual log analysis.

The AI gateway currently handles API format translation and credential injection but does not propagate arbitrary customer-defined headers (session IDs, call IDs) into the OTLP trace context or log metadata. This means external identifiers are lost at the gateway boundary and cannot be used to query or filter observability data.

Current workaround: customers maintain separate logging systems that attempt to correlate external session IDs with AI inference calls by timestamp, which is fragile and does not scale.

## Affected Customers

| Customer/Partner | Segment | Deployment Pattern |
| --- | --- | --- |
| Telco002 | Telecom | Session-based inference (call processing, party ID correlation) |
| Broad | Any customer with session-based or request-tagged inference workloads | Single/multi-tenant |

## Business Justification

Telco002 requires per-session cost attribution for their telecom inference workloads: correlating call IDs and party IDs with token consumption is essential for billing and usage auditing. Without this capability, they cannot accurately attribute AI inference costs to individual sessions or customers. This is a concrete gap articulated during discovery sessions with supporting transcript evidence.

## User Scenarios

1. **Per-Session Cost Attribution:** As a business operations manager, I need to query token consumption, model invocations, and latency metrics for a specific call ID or session ID, so I can attribute AI inference costs to individual customer interactions for billing and usage reporting.

2. **Session-Level Performance Debugging:** As a platform operator, when a specific session experiences poor inference performance, I need to query all model invocations, token counts, and latency metrics tied to that session's external identifier, so I can diagnose session-specific issues without searching across all traffic.

## Acceptance Criteria

- [ ] Given an external session/request identifier (e.g., call ID, party ID), the system can correlate it to internal token consumption records, model invocations, and latency metrics
- [ ] External identifiers are propagated through the AI gateway into observability signals (traces, logs, or metrics metadata)
- [ ] Per-session cost attribution queries return accurate, complete results for all inference requests within a session

## Success Criteria

- Customers with session-based workloads can perform per-session cost attribution without maintaining separate logging systems
- External session identifiers are queryable in the observability stack with sub-minute query response times

```

## automation bot — 2026-07-16

automation bot Split child 5 of 6: Agentic Request End-to-End Tracing with Prompt Persistence

```
---
rfe_id: [internal reference]
title: Agentic Request End-to-End Tracing with Prompt Persistence
priority: Major
status: Draft
size: M
parent_key: RHAIRFE-9017
original_labels: null
---
## Summary

Teams building and debugging agentic AI workloads (multi-turn model interactions with tool use) have no way to trace the end-to-end flow of an agent task through the inference stack. There is no persistence of prompts, context, model responses, or tool calls that would enable post-hoc debugging of why an agent took a specific decision path. Operators must reconstruct agent behavior from fragmented logs across multiple components.

**Split from**: RHAIRFE-9017

## Problem Statement

Agentic AI workloads involve multi-turn model interactions where an agent sends a prompt, receives a response, makes tool calls, sends follow-up prompts with additional context, and so on across multiple hops. When an agent produces an unexpected or incorrect result, there is no mechanism to replay or inspect the decision path: what prompt was sent at each turn, what context was attached, what the model responded, what tool calls were made, and what the token cost and latency were at each hop.

This is fundamentally different from single-request observability (covered by metric-log correlation) because it requires:
- Distributed tracing across multiple model invocations within a single agent task
- Persistence of prompt and context content (or version IDs) at each turn for post-hoc review
- Ordered sequencing of the multi-turn interaction chain

Current workaround: developers add custom logging to their agent code and manually reconstruct decision paths from application logs. This is fragile, inconsistent, and does not leverage the platform's observability infrastructure.

## Affected Customers

| Customer/Partner | Segment | Deployment Pattern |
| --- | --- | --- |
| Telco002 | Telecom | Agentic workloads with multi-turn model interactions |
| Broad | Any RHOAI customer building agentic AI applications | Single/multi-tenant |

## Business Justification

Telco002 requires end-to-end tracing for agentic workloads to debug model and agent decisions in their telecom applications. As agentic AI patterns become the dominant deployment model (agents orchestrating multiple model calls with tool use), the ability to trace and debug agent decision paths becomes critical for production reliability. Without platform-level agentic tracing, every customer must build custom debugging infrastructure, creating fragmented, inconsistent approaches that do not scale.

## User Scenarios

1. **Agent Decision Path Debugging:** As a developer operating an agentic AI application, when an agent produces an unexpected result, I need to see the ordered sequence of prompts sent, context attached, model responses received, and tool calls made at each turn, so I can identify which turn in the multi-step interaction led to the incorrect outcome.

2. **Agent Performance Analysis:** As a platform operator, I need to see token counts and latency per hop in an agent task's execution, so I can identify performance bottlenecks (e.g., a specific tool call adding excessive latency, or a prompt generating unexpectedly high token counts).

## Acceptance Criteria

- [ ] Given an agent task ID, the system returns an ordered sequence of: prompt sent, context attached, model response, tool calls, and subsequent prompts for each turn in the interaction
- [ ] Token counts and latency are recorded per hop in the agent task execution
- [ ] Prompt and context content is persisted (full content or version IDs, depending on retention policy) for post-hoc review
- [ ] The trace is sufficient to debug why an agent took a specific decision path

## Success Criteria

- Developers can reconstruct an agent's complete decision path from platform observability data without relying on custom application-level logging
- Mean time to diagnose agentic workload issues is reduced through structured multi-turn trace data

```

## automation bot — 2026-07-16

automation bot Split child 6 of 6: Pre-Built AI-Powered Observability Correlation Rules

```
---
rfe_id: [internal reference]
title: Pre-Built AI-Powered Observability Correlation Rules
priority: Major
status: Draft
size: S
parent_key: RHAIRFE-9017
original_labels: null
---
## Summary

Even with a correlation engine in place, operators must manually formulate and execute correlation queries for common observability questions about AI workloads. There are no pre-built correlation rules addressing the most frequent AI-specific diagnostic questions: Did guardrails fire correctly? Is my model running out of memory? What was the total cost of an agent task? Pre-built rules would enable operators to answer these questions immediately rather than constructing ad-hoc queries.

**Split from**: RHAIRFE-9017

## Problem Statement

When operators need to answer common AI observability questions, they must understand the topology of RHOAI components and manually construct correlation queries across the right signal sources. For example:
- "Did guardrails fire correctly?" requires correlating request input data with guardrail controller events (TrustyAI/NeMo Guardrails) -- operators need to know which components to query and how to join them
- "Is my model OOMing?" requires correlating GPU metrics (DCGM Exporter) with vLLM logs and GPU operator logs -- a three-source join that operators must construct manually
- "What was the end-to-end cost of this agent task?" requires aggregating token counts and latency across all model invocations in a trace

These are predictable, high-frequency questions that every AI platform operator asks. Without pre-built rules, each operator must rediscover the same correlation patterns, leading to inconsistent debugging practices and wasted time.

## Affected Customers

| Customer/Partner | Segment | Deployment Pattern |
| --- | --- | --- |
| Broad | Any RHOAI customer operating AI workloads | Single/multi-tenant |

## Business Justification

Pre-built correlation rules represent the difference between a correlation engine that experts can use (requires knowledge of component topology) and one that any operator can use (answers common questions out of the box). This is a usability and time-to-value investment: operators should not need to understand the internal RHOAI component topology to answer the most common diagnostic questions. The value scales with the number of RHOAI deployments -- each deployment benefits from shared, validated correlation patterns rather than ad-hoc per-operator query construction.

## User Scenarios

1. **Guardrail Validation Check:** As a compliance officer, when a guardrail event is logged, I need to see which request input triggered it and whether the guardrail correctly identified the policy violation, so I can audit guardrail effectiveness without manually tracing through request logs and guardrail controller events.

2. **OOM Diagnosis:** As a platform operator, when I suspect a model is experiencing memory pressure, I need a single query that shows whether GPU metrics indicate memory exhaustion, what vLLM logs say about memory allocation, and what the GPU operator reports, so I can confirm or rule out OOM without manually querying three systems.

3. **Agent Task Cost Rollup:** As a business operations manager, I need to see the total token consumption, compute time, and latency for a complete agent task (across all its model invocations), so I can understand the cost of agentic workloads without manually aggregating across individual trace spans.

## Acceptance Criteria

- [ ] Pre-built correlation rules are available for common AI observability questions including: guardrail validation (request input to guardrail event), memory pressure diagnosis (GPU metrics to vLLM logs to GPU operator logs), and agent task cost aggregation (token counts and latency across trace spans)
- [ ] Operators can invoke pre-built rules without needing to understand RHOAI component topology or construct manual correlation queries
- [ ] Pre-built rules produce results that include all relevant correlated signals for the diagnostic question being asked

## Success Criteria

- Operators can answer the most common AI diagnostic questions (guardrail validation, OOM diagnosis, cost rollup) using pre-built rules rather than ad-hoc queries
- Time to answer common diagnostic questions is reduced from manual multi-source investigation to single-query invocation

```

## automation bot — 2026-07-16

*automation bot* This RFE has been flagged for human review:

Feasibility review flags scope as too large for a single strategy feature and recommends splitting; child RFEs may already exist but the parent RFE as written bundles separable capabilities.

## automation bot — 2026-07-16

*automation bot* This RFE has been automatically transitioned to Approved status based on passing rubric scoring and technical feasibility checks. Approval does not constitute a commitment to customers until this RFE is prioritized into a product release by product management.