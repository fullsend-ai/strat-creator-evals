---
strat_id: RHAISTRAT-9017
title: Correlated Observability for Red Hat AI Inference Workloads (Metrics, Traces,
  Logs)
source_rfe: RHAIRFE-9017
jira_key: RHAISTRAT-9017
priority: Major
status: Refined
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

### TL;DR

Integrate Korrel8r (shipped with Cluster Observability Operator) into the RHOAI monitoring stack to provide cross-signal correlation for AI inference workloads. This strategy delivers correlation rules that link Prometheus metrics, Tempo traces, and Loki logs across the inference request path (Gateway, EPP, vLLM, GPU operator), extends trace context propagation through the AI gateway for session ID and agentic request tracing, and enforces tenant-scoped observability access for multi-tenant deployments. The approach leverages the existing RHOAI Monitoring controller (Monitoring CRD) as the deployment surface and existing OTLP infrastructure (data-science-collector on port 4317) as the telemetry backbone.

**Components**: rhods-operator (Monitoring controller), odh-model-controller, KServe (OTel reconciler), llm-d EPP/Router, vLLM, ai-gateway-payload-processing, TrustyAI Service Operator (GORCH), Korrel8r (COO)

### Technical Approach

#### Korrel8r Integration via the Monitoring Controller

The RHOAI Monitoring controller (Monitoring CRD, `services.platform.opendatahub.io/v1alpha1`) already deploys Prometheus (MonitoringStack CR), Tempo (TempoMonolithic or TempoStack), and OpenTelemetry Collector (data-science-collector on port 4317). Korrel8r integration extends this controller to deploy Korrel8r configuration as a managed resource. Korrel8r ships with the Cluster Observability Operator and understands OpenShift resource topology natively, making it the natural correlation engine for RHOAI. Per the platform's external operator policy (architecture context overlay 0008), RHOAI must not auto-install COO, OpenTelemetry Operator, Tempo Operator, or Loki Operator. These remain cluster admin prerequisites. The Monitoring controller must surface missing prerequisites on DSC/DSCI status conditions so operators see clear errors rather than silent degradation.

The Monitoring controller deploys RHOAI-specific Korrel8r correlation rules that encode the AI inference component topology. These rules define how signals from different sources (Prometheus metrics, Tempo traces, Loki logs) relate to each other through shared identifiers: pod names, namespace labels, trace IDs, and RHOAI-specific labels (inference service name, inference pool name, model name). The rules are shipped as ConfigMap resources in the `redhat-ods-monitoring` namespace, loaded by Korrel8r at startup.

#### Correlation Rule Design for Inference Workloads

The correlation rules address the five use cases from the RFE by encoding the RHOAI inference request path topology. The inference request path in RHOAI 3.5 follows: Client -> Platform Gateway (Envoy) -> ext-proc -> EPP (llm-d-inference-scheduler, port 9090 metrics) -> vLLM (port 8000 metrics). For disaggregated prefill/decode, the path adds: EPP -> routing sidecar -> prefill vLLM -> KV transfer -> decode vLLM.

**Use Case 1 (ITConsulting001 - Inference Pool Root-Cause):** Rules correlate latency spike metrics from the EPP (metric namespace `llm_d_epp`) with vLLM logs (queried by pod name and timestamp window) and GPU metrics from DCGM Exporter (joined via node and GPU UUID labels). The correlation key is the pod name of the vLLM instance, which appears in EPP scheduling decision metrics, vLLM pod logs, and DCGM Exporter metrics. odh-model-controller already creates ServiceMonitor and PodMonitor resources for each InferenceService, so Prometheus scrape targets are automatically registered.

**Use Case 2 (Telco002 - Session/Call ID Correlation):** Requires extending the ai-gateway-payload-processing ext_proc service to propagate customer-defined headers (session IDs, call IDs) into the OTLP trace context as span attributes. Currently, the AI gateway handles API format translation and credential injection but drops arbitrary headers at the gateway boundary. The extension adds a configurable header-to-span-attribute mapping so external identifiers flow into Tempo traces and can be queried. Korrel8r rules then correlate traces tagged with a session ID to the associated token consumption metrics and model invocation logs.

**Use Case 3 (Telco002 - GPU Causal Chain):** Rules encode the three-source join between DCGM Exporter metrics (GPU memory, KV cache utilization by GPU UUID), vLLM runtime metrics (KV cache percentage, rejection counts on port 8000), and inference endpoint metrics (client-facing latency and error rates). The join requires label mapping because these three systems use different label dimensions: DCGM uses GPU UUID and node, vLLM uses pod name and namespace, and endpoint metrics use service and route. The correlation rules define the mapping through the Kubernetes pod-to-node relationship and the InferenceService-to-pod ownership chain.

**Use Case 4 (Telco002 - Agentic Tracing):** Leverages the existing OTLP trace infrastructure. The llm-d EPP and llmisvc-controller already export traces to the data-science-collector on port 4317 with span attributes under the `llm_d.epp.*` namespace. Agentic workloads using the agents-operator (Kagenti) create distributed traces across multi-turn model interactions. The correlation rules link parent-child trace spans across agent hops, enabling end-to-end trace reconstruction. Prompt and context persistence requires a trace attribute recording policy in Tempo that retains span attributes containing prompt metadata (version IDs or content hashes, depending on retention policy configured by the operator).

**Use Case 5 (Pre-Built Correlation Rules):** Delivered as named rule sets in the Korrel8r configuration. Each rule set encodes a common diagnostic question and its signal sources. For example, the "guardrail-validation" rule set correlates NeMo Guardrails events (from the GORCH controller's observability signals) with the originating request trace. The "gpu-oom-diagnosis" rule set correlates DCGM Exporter memory metrics with vLLM logs containing allocation failure messages and GPU operator events. These are static rules shipped with the monitoring stack, not AI-powered inference.

#### Multi-Tenant Signal Isolation

Multi-tenant observability isolation builds on existing OpenShift and COO mechanisms rather than implementing custom access control. Tenant isolation is enforced at the query layer: Prometheus namespace-scoped access via RBAC, Loki tenant ID labels aligned to Kubernetes namespaces, and Tempo trace access scoped by namespace label on spans. The Monitoring controller configures Korrel8r with tenant-aware query policies that filter correlation results based on the requesting user's namespace RBAC bindings. Platform operators with cluster-wide monitoring access see full-stack correlation; tenants see only signals from their own namespaces.

For MaaS (Model-as-a-Service) deployments, signal isolation aligns with the MaaS tenant model: each tenant's ExternalModel requests are tagged with a tenant identifier that propagates through the ai-gateway-payload-processing ext_proc pipeline into trace attributes and log metadata. Korrel8r tenant-aware rules filter correlation results to the requesting tenant's signals.

#### Trace Context Propagation Standardization

Several RHOAI components already export OTLP traces (EPP, llmisvc-controller, model-serving-api, EvalHub, GORCH), but trace context propagation across the full inference request path is not standardized. The strategy requires ensuring W3C Trace Context headers propagate through: (1) the Platform Gateway Envoy proxy, (2) the ai-gateway-payload-processing ext_proc service, (3) the EPP ext_proc pipeline, and (4) into the vLLM model server. The EPP already supports OTLP export with configurable sampling (`OTEL_TRACES_SAMPLER_ARG`, default 10%). The gap is in the AI gateway ext_proc, which does not currently have documented OTLP support, and in vLLM, where the OpenTelemetry SDK is installed (`opentelemetry-sdk>=1.39.1`) but trace context header propagation from incoming requests to outgoing metrics/logs needs validation.

### Affected Components

| Component | Owner Team | What Changes |
|-----------|-----------|-------------|
| **rhods-operator** (Monitoring controller) | Platform/Monitoring | Deploy Korrel8r config, correlation rules as managed resources; surface COO prerequisite status |
| **odh-model-controller** | Model Runtimes | Ensure ServiceMonitor/PodMonitor labels include inference service and pool identifiers for correlation joins |
| **ai-gateway-payload-processing** | AI Gateway | Propagate configurable customer headers into OTLP span attributes; ensure W3C Trace Context passthrough |
| **KServe** (OTel reconciler) | KServe/Serving | Validate OTel sidecar injection includes correlation-compatible span attributes |
| **llm-d EPP/Router** | KServe/llm-d | Ensure span attributes include inference pool name, scheduling decision metadata for correlation |
| **vLLM** | RHAII/Model Runtimes | Validate OTLP trace context propagation from incoming requests to metrics and log labels |
| **TrustyAI Service Operator** (GORCH) | TrustyAI | Ensure guardrail events include trace ID linkage for guardrail-validation correlation rules |

### Impacted Teams

- **Platform/Monitoring** (rhods-operator, Monitoring CRD): Owns Korrel8r integration, correlation rule deployment, prerequisite surfacing
- **KServe/llm-d** (KServe, EPP, Router): Validates trace context propagation and span attribute completeness across the LLM serving path
- **Model Runtimes** (odh-model-controller, vLLM): Ensures monitoring resource labels and vLLM trace support enable cross-component correlation
- **AI Gateway** (ai-gateway-payload-processing): Extends ext_proc for session ID header propagation and trace context passthrough
- **TrustyAI** (TrustyAI Service Operator, GORCH): Adds trace ID linkage to guardrail events
- **Documentation** (RHOAI docs): Publishes guide on configuring and using signal correlation for AI workloads

### High Level Requirements

- [P0] Korrel8r correlation rules deployed as managed resources by the Monitoring controller for inference pool component topology (metrics, traces, logs)
- [P0] Trace context (W3C Trace Context headers) propagates end-to-end through the inference request path: Gateway -> EPP -> vLLM
- [P0] Given a latency spike metric, an operator can navigate to correlated vLLM logs and GPU operator events via Korrel8r without manual log collection
- [P0] Missing COO/OpenTelemetry/Tempo/Loki prerequisites surfaced on DSC/DSCI status conditions
- [P1] Multi-tenant signal isolation: tenants see only their own namespace-scoped signals; platform operators see full stack
- [P1] GPU-to-model-to-client causal chain correlation rules joining DCGM Exporter, vLLM, and endpoint metrics across label dimensions
- [P1] AI gateway propagates configurable customer-defined headers (session ID, call ID) into OTLP span attributes for session-level correlation
- [P1] Published documentation covering correlation setup, prerequisite installation, and usage for AI inference workloads
- [P2] Pre-built named correlation rule sets for common diagnostic questions (guardrail validation, OOM diagnosis, agent task cost rollup)
- [P2] Agentic request end-to-end trace reconstruction across multi-turn model interactions with prompt metadata persistence
- [P2] Disaggregated prefill/decode path correlation rules covering routing sidecar and KV transfer hops

### Dependencies

- **Cluster Observability Operator (COO)** (external, required): Provides Korrel8r. Cannot be auto-installed by RHOAI (overlay 0008). Must be installed by cluster admin as prerequisite.
- **OpenTelemetry Operator** (external, required): Manages OpenTelemetryCollector CRs deployed by the Monitoring controller. Prerequisite for trace collection.
- **Tempo Operator** (external, required): Manages TempoMonolithic/TempoStack CRs for distributed trace storage. Prerequisite for trace-based correlation.
- **Loki Operator** (external, required): Manages LokiStack for log aggregation. Required for log-based correlation rules. Currently exists but not explicitly required by RHOAI monitoring.
- **NVIDIA GPU Operator / DCGM Exporter** (external, exists): Provides GPU-level metrics. Required for GPU causal chain correlation (Use Cases 3 and 5). Already deployed on GPU-enabled clusters.
- **agents-operator (Kagenti)** (internal, exists): Provides agent identity and tracing infrastructure for agentic workloads. P2 dependency for Use Case 4.
- **Kuadrant/Authorino** (internal, exists): Provides tenant identity for multi-tenant signal isolation. Already used by MaaS and LLMInferenceService paths.

### Non-Functional Requirements

- **Trace Sampling**: EPP default sampling rate is 10% (`OTEL_TRACES_SAMPLER_ARG=0.1`) (architecture context: llm-d-inference-scheduler). Correlation rule effectiveness depends on sampling capturing relevant spans. Sampling rate impact on correlation coverage needs engineering validation -- flagged in Open Questions.
- **Security**: Korrel8r correlation queries must respect the requesting user's Kubernetes RBAC bindings for namespace-scoped signal access (RFE: multi-tenant isolation acceptance criterion). kube-rbac-proxy (architecture context: PLATFORM.md) is the standard authentication sidecar pattern for RHOAI services.
- **Backwards Compatibility**: Correlation rules are additive -- they do not modify existing metric, trace, or log formats. Components that already export OTLP traces (EPP, llmisvc-controller, GORCH) continue to function without Korrel8r. If COO is not installed, the Monitoring controller deploys all other resources normally and surfaces the missing dependency on status conditions.
- **Scalability**: Correlation queries are executed on-demand by operators, not as continuous processing pipelines. Korrel8r delegates to the underlying Prometheus, Tempo, and Loki backends for actual data retrieval. Scalability of correlation is bounded by the scalability of these backends, which are cluster admin-managed.
- **Availability**: Korrel8r is a query-time service, not a data-path service. Its unavailability degrades observability investigation capability but does not impact inference workload availability or data collection.

### Out-of-Scope

- Auto-installation or lifecycle management of COO, OpenTelemetry Operator, Tempo Operator, or Loki Operator (per overlay 0008, these are cluster admin prerequisites)
- Custom observability UI within odh-dashboard (correlation is accessed through existing OpenShift Console observability views where Korrel8r integrates natively)
- Real-time alerting based on correlation results (correlation is a diagnostic tool, not an alerting engine; PrometheusRules remain the alerting mechanism)
- Training workload observability (this strategy covers inference workloads only; training correlation is a separate concern)
- vLLM internal profiling or debug instrumentation beyond standard OTLP trace export
- Custom Grafana dashboard development (Perses dashboards are the platform's dashboard mechanism; pre-built dashboards may follow as a separate effort)
- Log format standardization across all RHOAI components (correlation rules work with existing log formats; structured logging improvements are independent efforts)

### Acceptance Criteria (Proposed -- requires PM/Engineering validation)

1. Given a RHOAI cluster with COO, OpenTelemetry, Tempo, and Loki installed,
   when the Monitoring CRD is reconciled,
   then Korrel8r correlation rules for RHOAI inference components are deployed to the `redhat-ods-monitoring` namespace as managed ConfigMap resources,
   measured by the presence of RHOAI-specific rule ConfigMaps and successful Korrel8r rule loading (no error logs on startup).

2. Given a latency spike metric on an inference endpoint served by an InferencePool,
   when a platform operator queries the correlated signals via Korrel8r,
   then the operator receives correlated vLLM pod logs (stall/error reason), EPP scheduling decision metrics, and GPU operator events (DCGM Exporter) for the affected time window,
   measured by all three signal types appearing in the correlation result without manual log collection.

3. Given COO is not installed on the cluster,
   when the Monitoring controller reconciles the Monitoring CR,
   then the DSC/DSCI status conditions include a clear "prerequisite missing" message identifying COO as required for correlation features,
   measured by the status condition being queryable via `oc get dsci -o jsonpath`.

4. Given a multi-tenant LLM-as-a-Service deployment with two tenants in separate namespaces,
   when Tenant A queries correlated observability signals,
   then Tenant A sees only signals from their own namespace (request-level logs, endpoint metrics, traces),
   measured by zero signals from Tenant B's namespace appearing in Tenant A's correlation results.

5. Given an inference request routed through the full LLM serving path (Gateway -> EPP -> vLLM),
   when the request completes,
   then a distributed trace with W3C Trace Context spans from each hop is queryable in Tempo,
   measured by a single trace ID linking spans from the Gateway, EPP, and vLLM components.

6. Given an AI gateway configured with session ID header propagation and a request carrying a custom session identifier header,
   when the request is processed through the inference stack,
   then the session identifier appears as a span attribute on the OTLP trace in Tempo,
   measured by querying Tempo for traces filtered by the session identifier span attribute.

7. Given a GPU resource exhaustion event (KV cache exceeding capacity on a vLLM instance),
   when an operator queries the GPU causal chain correlation,
   then the result shows the causal chain from DCGM Exporter GPU memory metric to vLLM KV cache rejection log to client-facing error rate metric,
   measured by all three signal sources linked in a single correlation result.

8. Correlation rule deployment does not require manual Korrel8r configuration by the cluster admin beyond installing the COO prerequisite,
   measured by correlation rules being automatically deployed when the Monitoring CRD is reconciled.

### Effort Estimate

**XL (10-14 sprints)**. This strategy spans 7 components across 5 teams with significant cross-team coordination requirements. The work breaks down into: Monitoring controller Korrel8r integration and correlation rule design (3-4 sprints), trace context propagation validation and gap remediation across the inference path (2-3 sprints), AI gateway session ID propagation extension (1-2 sprints), multi-tenant signal isolation configuration and testing (1-2 sprints), pre-built correlation rule sets and documentation (2-3 sprints). The largest risk to the estimate is the trace context propagation work, which depends on validating and potentially modifying the AI gateway ext_proc and vLLM OTLP integration -- components owned by different teams with independent release cadences.

Note: The RFE was flagged by feasibility review as too large for a single strategy and was split into 6 child RFEs. If the child RFEs are prioritized individually, this parent strategy serves as the architectural blueprint and the effort distributes across the child strategies. If delivered as a single effort, the XL estimate applies.

### Risks

- **COO prerequisite adoption**: Customers may not have COO installed, limiting correlation feature availability. -- *Mitigation*: Surface missing prerequisites on DSC/DSCI status conditions with actionable installation guidance referencing the ODH-ADR-0007 GitOps repository. Ensure all other monitoring features function independently without COO.
- **Trace context propagation gaps**: The ai-gateway-payload-processing ext_proc does not currently have documented OTLP support. W3C Trace Context passthrough may require non-trivial changes. -- *Mitigation*: Prototype trace context passthrough in the ext_proc pipeline early (sprint 1) to validate feasibility before committing to the session ID propagation work.
- **Cross-team coordination overhead**: Seven components across five teams creates scheduling and dependency risks. -- *Mitigation*: Sequence work so the Monitoring controller Korrel8r integration (Platform/Monitoring team, no cross-team dependency) is completed first, providing the rule framework before other teams contribute span attributes and label consistency changes.
- **Label dimension mismatch in GPU correlation**: DCGM Exporter, vLLM, and inference endpoint metrics use different label dimensions (GPU UUID vs. pod name vs. service name). Korrel8r join rules depend on reliable Kubernetes ownership chain resolution. -- *Mitigation*: Validate the pod-to-node-to-GPU join path on a reference cluster with DCGM Exporter before finalizing correlation rule design. Fall back to timestamp-window-based correlation if label joins are unreliable.
- **Scope creep from parent RFE**: This strategy addresses the full parent RFE (RHAIRFE-9017) which was split into 6 child RFEs. Attempting to deliver all use cases in a single release may exceed the XL estimate. -- *Mitigation*: Prioritize P0 requirements (basic correlation rules, trace context propagation, prerequisite surfacing) for the initial release. Defer P2 items (pre-built rule sets, agentic tracing, disaggregated P/D rules) to follow-on releases aligned with child RFE prioritization.
- **EPP sampling rate impact**: Default 10% trace sampling may cause correlation queries to miss relevant spans, producing incomplete correlation results. -- *Mitigation*: Document sampling rate guidance for correlation use cases. Implement correlation rule validation that reports when expected signals are absent due to sampling, enabling operators to adjust sampling rates for diagnostic sessions.

### Assumptions

- Cluster Observability Operator (COO) is available and installable on all supported OCP versions (4.19+) -- needs validation
- Korrel8r supports custom correlation rule configuration via ConfigMaps or equivalent mechanism -- needs validation
- W3C Trace Context headers are preserved by the Platform Gateway (Envoy) when routing to ext_proc services -- needs validation
- vLLM's installed OpenTelemetry SDK (`opentelemetry-sdk>=1.39.1`) supports trace context propagation from incoming HTTP headers to outgoing OTLP spans -- needs validation
- DCGM Exporter metrics include GPU UUID labels that can be joined to Kubernetes pod/node relationships -- confirmed (standard DCGM Exporter behavior)
- The Monitoring controller's existing reconciliation pattern supports deploying additional ConfigMap resources for Korrel8r rules without architectural changes -- needs validation
- Loki is available as a log aggregation backend. If Loki is not installed, log-based correlation rules degrade gracefully (metrics and traces still correlate) -- needs validation

### Open Questions

- **What is the minimum COO version required for Korrel8r custom rule support?** *(Owner: Platform/Monitoring)* -- Determines OCP version compatibility matrix and prerequisite documentation.
- **Does the AI gateway ext_proc pipeline preserve W3C Trace Context headers on request passthrough?** *(Owner: AI Gateway)* -- If not, trace context propagation work for the gateway is required before session ID correlation is feasible.
- **What trace sampling rate is acceptable for correlation use cases?** *(Owner: Platform/Monitoring + Engineering)* -- The default 10% EPP sampling rate may produce incomplete correlation results. No sampling target for correlation coverage is specified in the RFE or architecture context.
- **What is the retention policy for prompt/context content in agentic traces?** *(Owner: PM + Security)* -- Use Case 4 requires persisting prompt metadata. Full content vs. version IDs vs. content hashes has security and storage implications that need PM and security team input.
- **Should Loki be added as an explicit RHOAI monitoring prerequisite?** *(Owner: Platform/Monitoring + PM)* -- Currently, Loki is not an explicit RHOAI prerequisite. Log-based correlation rules require Loki. If Loki is not mandated, log-based correlation degrades gracefully but reduces correlation coverage.
- **How do correlation rules handle disaggregated prefill/decode deployments?** *(Owner: KServe/llm-d)* -- The prefill/decode path adds routing sidecar and KV transfer hops. Correlation rules need to account for the expanded topology, which may require additional span attributes from the routing sidecar.

### Supporting Documentation

- Source RFE: RHAIRFE-9017
- Architecture context: PLATFORM.md (RHOAI 3.5-ea.2), rhods-operator.md (Monitoring controller), kserve.md (OTel reconciler), llm-d-inference-scheduler.md (EPP metrics/tracing), odh-model-controller.md (ServiceMonitor creation), ai-gateway-payload-processing.md (ext_proc pipeline)
- Architecture overlay 0008: No external operator auto-install policy (COO, OTel, Tempo, Loki as prerequisites)
- Architecture overlay 0011: KServe/llm-d architecture (EPP metrics surface, request flow topology)
- Architecture overlay 0014: Model runtimes team architecture (odh-model-controller monitoring layer)
- Korrel8r documentation: Cluster Observability Operator correlation engine
- Design doc: _To be created_
- ADR: _To be created if needed_

### Prerequisites & Process Gates

- **Architecture Review**: _Pending human review_
- **ODH/RHOAI Build Onboarding**: _Pending human review_
- **Licence Validation**: _Pending human review_
- **Accelerator/Package Support**: _Pending human review_
- **Documentation Support**: _Pending human review_
- **UXD Support**: _Pending human review_
- **Performance Team Support**: _Pending human review_

## Staff Engineer / SME Input

*Add technical corrections, architectural direction, component preferences, or domain expertise below. Write in declarative, cumulative form — statements that remain valid across refinement iterations. This input takes priority over architecture context when they conflict. After review: address findings, then remove the needs-attention label from Jira.*