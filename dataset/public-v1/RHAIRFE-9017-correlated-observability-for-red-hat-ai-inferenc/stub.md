---
strat_id: STRAT-9017
title: Correlated Observability for Red Hat AI Inference Workloads (Metrics, Traces,
  Logs)
source_rfe: RHAIRFE-9017
jira_key: null
priority: Major
status: Draft
workflow: null
latest_diff: null
---
## Business Need (from RFE)
## Problem Statement

Red Hat AI's default monitoring stack exposes infrastructure-level metrics (GPU utilization, pod status, request counts) but provides no correlation engine linking metrics, traces, and logs across inference service components. Application owners cannot perform root-cause analysis without manually collecting and cross-referencing logs from individual inference engines, GPU operators, gateways, and model runtimes.

**Current state:** When an inference request degrades (e.g., 15-minute stall on one engine, 5-second completion on failover), operators must SSH into individual pods, pull logs from each component (vLLM, inference pool, GPU operator), and manually correlate timestamps. There is no unified view connecting:

- A degraded latency metric to the specific inference engine log to the GPU resource condition that caused it
- A guardrail firing event back to the request input that triggered it
- An agentic request's end-to-end trace through prompt, context, model response, and token cost

This gap exists for both single-tenant (customer-managed endpoints) and multi-tenant (LLM-as-a-Service) deployment patterns.

## Business Alignment

Named customers ITConsulting001 and Telco002 have articulated concrete gaps in correlated observability during discovery sessions (transcripts linked in Reference Documents).

## Proposed Solution / Rationale

Provide an observability correlation capability within the Red Hat AI monitoring stack that enables:

**Use Case 1 - Inference Pool Root-Cause Analysis (ITConsulting001)**

When metrics indicate request latency spikes or request rescheduling within an inference pool, operators can navigate from the metric alert to correlated logs across all pool members (vLLM instances, routing decisions, GPU operator events) in a single view without manually collecting logs from each pod.

**Use Case 2 - Session/Call ID to Token Correlation (Telco002)**

For workloads with external session identifiers (call ID, party ID), correlate those identifiers with internal token consumption metrics at the AI gateway layer, enabling per-session cost attribution and usage auditing.

**Use Case 3 - GPU to Model to Request Causal Chain (Telco002)**

When a VLM rejects traffic, trace the causal chain from GPU resource exhaustion (KV cache full, decode capacity exceeded) to model runtime behavior (rejection, queuing) to client-visible metric degradation. End-to-end debugging without requiring manual log aggregation.

**Use Case 4 - Agentic Request Tracing (Telco002)**

End-to-end trace of agent to model request to response, with persistence of prompt + context for post-hoc debugging of model/agent decisions. Version IDs or full prompt/context storage depending on retention policy.

**Use Case 5 - AI-Powered Observability Correlation**

Pre-built correlation rules answering:

- Did guardrails fire correctly? (request input to guardrail event)
- Is my model OOMing? (GPU metrics to vLLM logs to GPU operator logs)
- What was end-to-end latency and token cost of an agent task? (aggregated traces + metrics)
- Training time and GPU utilization correlation
- GPU-as-a-Service resource attribution

**Potential implementation path:** Korrel8r (ships with Cluster Observability Operator) provides a correlation engine for OpenShift signals. Integration into the Red Hat AI monitoring stack would leverage existing platform investment.

## Acceptance Criteria

1. Correlation engine is installable as part of the Red Hat AI Monitoring Stack (not a separate manual deployment)
2. Documentation: published guide on configuring and using signal correlation for AI workloads (inference, training, GPU)
3. Given a latency spike metric on an inference endpoint, an operator can navigate to correlated vLLM logs and GPU operator events without manual log collection
4. Given a multi-tenant deployment, log visibility respects tenant boundaries (customer sees only their request-level signals; platform team sees full stack)
5. Given an external session/request identifier, the system can correlate to internal token consumption and model-level metrics
6. Given a GPU resource exhaustion event, the correlation shows the causal chain from GPU condition to model runtime behavior to client-facing metric degradation

## Test Cases

**TC-1: Inference Pool Failover Root-Cause (ITConsulting001 pattern)**

- Precondition: Inference pool with 2+ engines; one engine artificially degraded (injected 15-min processing delay)
- Action: Send inference request; observe rescheduling to healthy engine
- Expected: From the latency spike metric, operator can navigate to: (a) routing decision log showing rescheduling, (b) degraded engine's vLLM logs showing the stall reason, (c) GPU metrics for the degraded engine at time of stall - all in a single correlated view

**TC-2: Multi-Tenant Log Isolation - LLM-as-a-Service**

- Precondition: LLM-as-a-Service tenant with endpoint access
- Action: Tenant queries their observability view
- Expected: Tenant sees request-level logs and endpoint metrics for their workload. Platform-internal logs (inference pool routing, GPU operator) are not exposed.

**TC-3: Multi-Tenant Log Isolation - Model-as-a-Service SLA Breach**

- Precondition: Model-as-a-Service tenant; SLA = TTFT < 2s
- Action: Inject condition causing TTFT > 2s; tenant raises ticket
- Expected: Platform team uses correlated view to trace from SLA metric breach to model runtime logs to GPU condition. Tenant sees only SLA dashboard (no internal logs).

**TC-4: Session-to-Token Correlation (Telco002 pattern)**

- Precondition: AI gateway configured with session ID propagation; active session generating inference requests
- Action: Query correlation for a specific session ID
- Expected: Returns all token consumption records, model invocations, and latency metrics tied to that session ID

**TC-5: GPU to VLM to Client Causal Chain**

- Precondition: VLM serving traffic; GPU nearing capacity (KV cache > 90%)
- Action: GPU hits capacity; VLM begins rejecting requests
- Expected: From the client-visible rejection metric, operator navigates to: VLM rejection log to GPU memory metric showing KV cache full to GPU operator event. Causal chain is explicit.

**TC-6: Agentic End-to-End Trace**

- Precondition: Agent making multi-turn model calls with tool use
- Action: Query trace for a specific agent task ID
- Expected: Returns ordered sequence of: prompt sent, context attached, model response, tool calls, subsequent prompts with token counts and latency per hop. Sufficient to debug why agent took a specific decision path.

## Affected Customers/Partners & Scope

| Customer/Partner | Segment | Deployment Pattern |
| --- | --- | --- |
| ITConsulting001 | Enterprise | Multi-tenant LLM-as-a-Service + Model-as-a-Service |
| Telco002 | Telecom | Session-based inference, agentic workloads |
| Broad | Any RHOAI customer running inference at scale | Single/multi-tenant |

## Alternative Approaches Considered

1. **Manual log aggregation (status quo):** Operators SSH into pods, pull logs, correlate by timestamp manually. Does not scale; prohibitive for multi-tenant isolation.
2. **Third-party APM (Datadog, Dynatrace, Splunk):** Adds cost and vendor lock-in; does not understand RHOAI component topology natively; multi-tenant isolation requires custom configuration.
3. **Custom Grafana dashboards:** Partial solution for metrics-to-metrics correlation; cannot correlate metrics/logs/traces without additional tooling.
4. **Korrel8r (recommended path):** Already ships with Cluster Observability Operator; understands OpenShift resource topology; extensible to AI workload signals.

## Reference Documents/Links

- Korrel8r: Cluster Observability Operator correlation engine
- AI-Powered Observability quickstart (GPU metrics / vLLM logs correlation)
- ITConsulting001 discovery session transcript (inference pool debugging, multi-tenant log isolation requirements)
- Telco002 discovery session transcript (session-to-token correlation, GPU causal chain debugging, agentic tracing requirements)

## Strategy (AI Generated by Agentic SDLC Pipeline)
<!-- DO NOT manually modify this section. It is generated and maintained by the pipeline. -->
<!-- Use the Staff Engineer / SME Input section below to provide corrections or guidance. -->
<!-- To be filled by /strategy-refine -->

## Staff Engineer / SME Input

*Add technical corrections, architectural direction, component preferences, or domain expertise below. Write in declarative, cumulative form — statements that remain valid across refinement iterations. This input takes priority over architecture context when they conflict. After review: address findings, then remove the needs-attention label from Jira.*
