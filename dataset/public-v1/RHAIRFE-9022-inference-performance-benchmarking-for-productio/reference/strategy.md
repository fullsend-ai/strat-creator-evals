---
strat_id: RHAISTRAT-9022
title: Inference Performance Benchmarking for Production-Ready LLM Deployments
source_rfe: RHAIRFE-9022
jira_key: RHAISTRAT-9022
priority: Undefined
status: Refined
---
## Business Need (from RFE)
## Problem Statement

Current RHOAI evaluation workflows focus on accuracy assessments (e.g., using lm-evaluation-harness) but lack tools for inference performance benchmarking under varying load conditions. AI engineers need to systematically evaluate the throughput, latency, resource requirements, and cost implications of deploying LLMs before committing to production configurations. Without native inference performance benchmarking capabilities, teams resort to fragmented, ad-hoc performance validation approaches that slow production readiness and increase deployment risk.

### Business Justification

Customers are actively seeking this capability. Fintech001 conducted successful testing with GuideLLM and reported a strongly positive experience, preferring it over their own homegrown benchmarking solutions. Fintech001 plans to deploy GuideLLM more broadly based on these results. This validates direct enterprise demand for integrated inference performance benchmarking in RHOAI.

More broadly, inference performance benchmarking is a key need for customers evaluating and comparing different generative AI models. The ability to systematically measure and optimize AI application performance leads to more efficient solutions and faster production deployments, directly impacting customer success and retention.

## Proposed Solution/Rationale

RHOAI users need a native, integrated capability to run inference performance benchmarks against deployed models as part of their evaluation workflow. GuideLLM is the open-source framework that addresses this need and has already been validated by enterprise customers -- Fintech001 tested GuideLLM, preferred it over their own homegrown benchmarking solutions, and plans broader deployment based on their positive experience. Adding inference performance benchmarking as a first-class evaluation capability within the GenAI Evaluation Stack fulfills a key goal of the Evaluation Stack platform.

### Declarative Benchmark Execution

Performance benchmarking jobs should follow the established pattern for batch job evaluation in RHOAI (similar to LMEvalJob):

- Declarative Job Definition: Users define benchmark runs declaratively, specifying the model deployment target, load profiles (e.g., sweep, throughput, concurrent, constant, poisson), duration, and data inputs.
- Operator Orchestration: Benchmark jobs are managed by the TrustyAI Operator, enabling orchestration of asynchronous, resource-intensive batch processing workloads. Engineering should determine the appropriate CRD design -- whether to introduce a new CRD, extend an existing Evaluation Job CRD, or use the EvalHub provider model.

### GuideLLM Data Inputs (Datasets)

For enterprise cloud-native deployment, the integration must support multiple methods of data access, similar to existing frameworks like LMEval. The integrated platform will support the following dataset input sources for GuideLLM jobs:

- Hugging Face (HF) Directly: Datasets can be sourced directly from the Hugging Face Hub or local directories that conform to the Hugging Face dataset library format.
- Mounted Storage (PVCs/OCI): Data can be sourced from volumes mounted via PersistentVolumeClaims (PVCs). This is a method supported by the existing evaluation infrastructure (e.g., LMEval). While OCI (Open Container Initiative) will be used for persisting evaluation traces and model artifacts, mounting volumes where OCI artifacts reside to enable data access.
- Object Storage (S3) or URL Location: Similar to LMEval, which can pull model data from S3, the platform will support sourcing datasets from S3-compatible object storage. GuideLLM also natively supports pulling files from a URL location.
- Synthetic Data Generation: GuideLLM allows performance evaluation using synthetic data configurations (e.g., defining `prompt_tokens` and `output_tokens`) to create controlled stress tests.

## Technical Details and Cloud-Native Considerations

The solution should leverage the platform’s existing cloud-native capabilities:

- Job Orchestration and Resource Management: Concurrent benchmark jobs with resource isolation and horizontal scaling capabilities for batch processing, following established Kubernetes-native patterns.
- Model Endpoint Targeting: GuideLLM benchmarks OpenAI-compatible HTTP servers such as vLLM. The platform must securely resolve and use cluster-internal service URLs for models deployed via InferenceServices.
- Telemetry and Observability: GuideLLM generates performance metrics (Tokens per Second, TTFT, ITL). These results should be exported as structured data for consumption by the RHOAI observability system, supporting data-driven decisions. Engineering should determine the appropriate integration path for metrics export (e.g., structured JSON, Prometheus integration, or OpenTelemetry).

### Unified API Access

Performance benchmarking should be accessible through the same mechanisms as other evaluation backends in the Evaluation Stack:

- Users can trigger benchmark runs via the platform's supported access methods (Python SDK from interactive notebooks, REST API endpoints, Llama Stack clients) -- using the same interfaces available for other integrated evaluation frameworks.
- Results are returned as structured JSON objects following a standardized schema, ensuring programmatic consumption regardless of the underlying evaluation provider.
- Planned unified API capabilities (e.g., MLFlow integration for experiment tracking) should extend to inference performance benchmarks as well.

## Acceptance Criteria

RHOAI users can run inference performance benchmarks against their deployed models and get actionable performance data:

- Integrated Deployment: Inference performance benchmarking via GuideLLM is deployed and functional within the RHOAI environment via the TrustyAI Operator.
- Access: Users can trigger benchmark runs via the Evaluation Stack's supported access methods (Python SDK from notebooks, REST API, Llama Stack clients).
- Performance Metrics: The system generates and reports core inference metrics required for model optimization: Tokens per Second (Throughput), Time to First Token (TTFT), Inter-token Latency (ITL), End-to-End Request Latency (e2e_latency), RPS Profiles/Sweeps (Requests Per Second testing).
- Structured Results: Performance outcomes are returned as structured JSON objects.
- Model Coverage: Benchmarking works for models deployed via the platform's serving runtimes, including quantized configurations (INT4, INT8, FP8), since GuideLLM benchmarks via the OpenAI-compatible API and is transparent to model configuration.
- Comprehensive documentation and tutorials covering key benchmarking capabilities.

## Strategy (AI Generated by Agentic SDLC Pipeline)
<!-- DO NOT manually modify this section. It is generated and maintained by the pipeline. -->
<!-- Use the Staff Engineer Input section below to provide corrections or guidance. -->

### TL;DR

Integrate GuideLLM as an inference performance benchmarking provider within the EvalHub evaluation stack, managed by the TrustyAI Operator. Users trigger benchmark runs declaratively or via the EvalHub REST API, targeting deployed InferenceService endpoints. Results (TPS, TTFT, ITL, e2e latency) are reported as structured JSON and tracked via MLflow experiments.

**Components**: eval-hub, lm-evaluation-harness (GuideLLM adapter image), trustyai-service-operator, llama-stack-distribution

### Technical Approach

This strategy leverages the existing EvalHub provider architecture to integrate GuideLLM as an inference performance benchmarking capability. EvalHub (architecture context: eval-hub.md) already supports pluggable evaluation providers declared in YAML configuration files — it ships with lm-evaluation-harness (167 benchmarks), LightEval (26 benchmarks), and GuideLLM (7 benchmarks) as provider configurations. The GuideLLM provider configuration already exists in `config/providers/guidellm.yaml` with 7 benchmark profiles (sweep, throughput, concurrent, constant, poisson, sync, and custom).

**EvalHub Provider Model (Primary Path)**: GuideLLM integration follows the established EvalHub provider pattern. The GuideLLM adapter runs as a Kubernetes batch Job created by EvalHub's K8s runtime. When a user submits a benchmark request via `POST /api/v1/evaluations/jobs`, EvalHub constructs a Job with the GuideLLM adapter container, mounts the job specification as a ConfigMap, injects model endpoint credentials, and the adapter executes the benchmark. Results are reported back via the `/api/v1/evaluations/jobs/{id}/events` callback and logged to MLflow.

**Removed RFE Context — CRD Path**: The removed implementation details from RHAIRFE-9022 proposed a `GuideLLMJob` CRD managed by the TrustyAI Operator, similar to `LMEvalJob`. Given that EvalHub already has GuideLLM as a configured provider, the CRD approach should be evaluated against the EvalHub provider model. If a CRD is still desired (for users who want to create benchmark jobs directly via `kubectl` without the EvalHub API), it can be added to the TrustyAI Operator alongside the existing `LMEvalJob` controller.

**Removed RFE Context — Llama Stack Integration**: The removed context also proposed a Llama Stack provider for GuideLLM. This aligns with the evaluation stack architecture where Llama Stack's `/v1/eval/*` endpoints delegate to providers. A Llama Stack GuideLLM provider would call the EvalHub API to trigger GuideLLM benchmarks, providing access from Llama Stack clients and notebooks.

**GuideLLM Data Inputs**: The RFE specifies four data input sources:
1. HuggingFace Hub datasets — GuideLLM supports directly
2. Mounted storage (PVCs/OCI) — EvalHub's init container (`eval-hub-init`) already supports S3 test data download; PVC mounting can be added to the Job spec
3. S3/URL locations — GuideLLM natively supports file URLs
4. Synthetic data — GuideLLM supports `prompt_tokens`/`output_tokens` configuration for synthetic workload generation

**Model Endpoint Targeting**: GuideLLM benchmarks OpenAI-compatible HTTP servers (vLLM, OVMS, MLServer). The benchmark job resolves cluster-internal InferenceService URLs from the EvalHub job specification. The model endpoint URL follows the pattern `http://{isvc-name}-predictor.{namespace}.svc.cluster.local:8000/v1/completions` for vLLM-based InferenceServices.

**Telemetry and Results**: GuideLLM generates performance metrics (Tokens per Second, Time to First Token, Inter-Token Latency, End-to-End Request Latency, RPS profiles). The adapter formats results as structured JSON and reports them through EvalHub's event callback mechanism. Results are stored in the EvalHub database (PostgreSQL) and logged to MLflow for experiment tracking. Collections can group benchmarks with pass/fail criteria.

### Affected Components

| Component | Change | Owner Team |
|-----------|--------|------------|
| eval-hub | GuideLLM provider configuration already exists; validate and extend with additional benchmark profiles, data input options (PVC, HuggingFace), and structured result schema | Responsible AI / TrustyAI |
| GuideLLM adapter image | Build and ship a GuideLLM adapter container image for Konflux pipeline; implement the EvalHub adapter interface for job execution, result reporting, and MLflow logging | Responsible AI / TrustyAI |
| trustyai-service-operator | If CRD path is chosen: add GuideLLMJob controller (or extend existing evaluation CRD); configure EvalHub CR to include GuideLLM provider | Responsible AI / TrustyAI |
| llama-stack-distribution | Add GuideLLM evaluation provider to Llama Stack's `config.yaml`; implement provider that calls EvalHub API | Llama Stack Core |

### Impacted Teams

| Team | Components Owned | Involvement |
|------|-----------------|-------------|
| Responsible AI / TrustyAI | eval-hub, trustyai-service-operator, lm-evaluation-harness | Primary: GuideLLM adapter, provider configuration, CRD decision |
| Llama Stack Core | llama-stack-distribution | Support: Llama Stack GuideLLM provider (P1) |
| Model Serving | kserve, vllm-cpu, vllm-gaudi | Validation: confirm InferenceService endpoints work with GuideLLM benchmarking |
| QE | Cross-cutting | Validation: end-to-end benchmarking against deployed models with various load profiles |

### High Level Requirements

- [P0] GuideLLM benchmarks execute via EvalHub provider API (`POST /api/v1/evaluations/jobs`)
- [P0] Core inference metrics reported: Tokens per Second, TTFT, ITL, e2e latency
- [P0] Results returned as structured JSON
- [P0] Results tracked via MLflow experiment runs
- [P0] Support for sweep, throughput, concurrent, constant, and poisson load profiles
- [P0] Model endpoint targeting via cluster-internal InferenceService URLs
- [P1] Support HuggingFace datasets, S3/URL, and synthetic data inputs
- [P1] PVC-mounted data input support
- [P1] Access via Python SDK from notebooks
- [P1] Llama Stack GuideLLM evaluation provider
- [P2] RPS sweep profiles with automated result comparison
- [P2] GuideLLMJob CRD for kubectl-native job submission

### Dependencies

| Dependency | Type | Status | Impact if Blocked |
|------------|------|--------|-------------------|
| EvalHub GuideLLM provider configuration | Internal | Exists (config/providers/guidellm.yaml) | Provider config exists; adapter image and integration need implementation |
| GuideLLM open-source framework | External | Exists (open-source) | Core benchmarking engine; proven at Fintech001 |
| Model InferenceService deployment | Internal | Exists | Benchmark targets must be deployed and accessible via OpenAI-compatible API |
| MLflow experiment tracking | Internal | Exists (RHOAI 3.4) | Blocks result persistence and tracking |
| EvalHub PostgreSQL database | Internal | Exists | Blocks job state persistence |
| Konflux pipeline for GuideLLM adapter image | Internal | Needed | Blocks containerized execution |

### Non-Functional Requirements

- **Performance**: GuideLLM is a load generation tool — it intentionally saturates model endpoints. The adapter must enforce job-level resource limits to prevent the benchmark itself from consuming excessive cluster resources. No specific resource consumption targets in the RFE — see Open Questions.
- **Security**: Benchmark jobs are authenticated via EvalHub's Kubernetes TokenReview and SubjectAccessReview mechanism (architecture context: eval-hub.md). Model endpoint credentials are injected via Kubernetes Secrets mounted in the Job pod. The adapter runs as non-root (UID 1000) with dropped capabilities and RuntimeDefault seccomp (architecture context: eval-hub.md, container security).
- **Backwards Compatibility**: New additive capability; no existing evaluation workflows are modified.
- **FIPS Compliance**: GuideLLM adapter image must be built on UBI9 with FIPS-compliant crypto. GuideLLM itself is a Python application using `requests` for HTTP — system OpenSSL handles TLS.

### Out-of-Scope

- Automated model serving optimization based on benchmark results (benchmarking informs decisions, does not auto-tune)
- Hardware-specific benchmarks (GPU utilization, power consumption) — GuideLLM benchmarks via the API layer, not at the hardware level
- Continuous performance monitoring (this is one-shot benchmarking, not ongoing observability)
- Benchmark result visualization in the RHOAI dashboard — results are viewed via MLflow UI
- Comparison with non-OpenAI-compatible model serving APIs

### Acceptance Criteria (Proposed -- requires PM/Engineering validation)

- Given a user submits a GuideLLM benchmark job via `POST /api/v1/evaluations/jobs` targeting a deployed vLLM InferenceService, when the benchmark completes, then structured JSON results are returned containing TPS, TTFT, ITL, and e2e latency metrics, measured by the job events endpoint returning results with all four metric types.

- Given a user runs a sweep load profile benchmark, when the benchmark completes, then results for each RPS level are reported separately, measured by the MLflow experiment containing distinct runs per RPS sweep point.

- Given a user triggers a benchmark via the Llama Stack `/v1/eval/*` endpoint using the GuideLLM provider, when the evaluation completes, then the same results are available in MLflow as when triggered directly via EvalHub, measured by comparing MLflow experiment content from both access paths.

- GuideLLM benchmarks work for models deployed via InferenceService with quantized configurations (INT4, INT8, FP8), measured by successful completion of benchmarks against at least one quantized model deployment.

### Effort Estimate

**M (Medium, 3-5 sprints)**. Justification: EvalHub already has GuideLLM as a configured provider with 7 benchmark profiles. The primary effort is building the GuideLLM adapter container image (following the established lm-evaluation-harness adapter pattern), implementing the EvalHub adapter interface, and validating against deployed InferenceServices. The Llama Stack provider is P1 and follows the existing evaluation provider pattern. No new CRDs are required for the primary path. Cross-team coordination is primarily within Responsible AI / TrustyAI team, with validation support from Model Serving.

### Risks

| Risk | Impact | Mitigation |
|------|--------|------------|
| GuideLLM benchmark jobs consume excessive cluster resources during load generation | Benchmark affects production workloads on shared clusters | Enforce resource limits and requests on benchmark Job pods; add documentation recommending dedicated namespaces or node selectors for performance benchmarking |
| GuideLLM results vary significantly between runs due to cluster load variability | Users cannot trust benchmark results for production decisions | Document that benchmarks should be run on idle or dedicated infrastructure; implement result averaging across multiple runs in the adapter |
| Fintech001 validated GuideLLM standalone — EvalHub integration may introduce overhead or behavioral differences | Customer expectations not met by integrated solution | Validate that EvalHub-orchestrated GuideLLM produces identical results to standalone GuideLLM; engage Fintech001 for feedback on integrated version |
| GuideLLM open-source project may have breaking changes | Adapter breaks on updates | Pin GuideLLM version in the adapter image; track upstream releases and validate before bumping |

### Assumptions

- EvalHub's GuideLLM provider configuration (`config/providers/guidellm.yaml`) is functional and tested — **needs validation**
- GuideLLM can benchmark models via cluster-internal URLs without TLS issues — **needs validation**
- Fintech001's positive experience with standalone GuideLLM will translate to the integrated EvalHub version — **needs validation**
- The GuideLLM adapter image can be built on UBI9 with Python 3.12 — **needs validation**

### Open Questions

| Question | Why It Matters | Owner |
|----------|---------------|-------|
| Should GuideLLM be accessible via a dedicated CRD (GuideLLMJob) or exclusively through the EvalHub API? | Determines whether TrustyAI Operator needs a new controller; CRD provides kubectl-native access but adds maintenance | PM / Engineering |
| What resource limits should be enforced on GuideLLM benchmark pods? | Load generation can consume significant CPU and memory; needs sizing guidance | Engineering / Performance |
| Should benchmark results be exported to Prometheus for integration with RHOAI observability dashboards? | Determines whether results are MLflow-only or also available in Prometheus/Grafana | PM / Engineering |
| What is the expected benchmark job concurrency per cluster? | Determines resource planning and potential for benchmark interference | PM / Performance |

### Supporting Documentation

- Source RFE: RHAIRFE-9022
- Architecture context: `eval-hub.md` (EvalHub provider architecture, GuideLLM provider config, K8s Job orchestration, MLflow integration)
- Architecture context: `lm-evaluation-harness.md` (adapter pattern, EvalHub SDK integration)
- Architecture context: `trustyai-service-operator.md` (EvalHub CR, LMEvalJob controller pattern)
- Architecture context: `kserve.md` (InferenceService, serving runtimes)
- Customer validation reference (Fintech001, SME, 2026-03-08)
- GuideLLM upstream: [https://github.com/neuralmagic/guidellm](https://github.com/neuralmagic/guidellm)
- Design doc: _To be created_
- ADR: _To be created if needed_

### Prerequisites & Process Gates

| Prerequisite | Status | Notes |
|-------------|--------|-------|
| Architecture Review | _Pending human review_ | EvalHub provider vs. CRD path decision |
| ODH/RHOAI Build Onboarding | _Pending human review_ | GuideLLM adapter image needs Konflux pipeline |
| Licence Validation | _Pending human review_ | GuideLLM license (Apache 2.0) needs confirmation |
| Accelerator/Package Support | _Pending human review_ | Benchmark targets may require GPU-served models |
| Documentation Support | _Pending human review_ | Benchmarking tutorials and best practices |
| UXD Support | _Pending human review_ | N/A — results viewed via MLflow UI |
| Performance Team Support | _Pending human review_ | Validate benchmark accuracy and resource consumption |

## Staff Engineer Input

<!-- HIGH-PRIORITY: Content here is used as primary guidance during strategy refinement. -->

<!-- Add technical corrections, architectural direction, component preferences, or domain expertise. -->

<!-- Write it using declarative, cumulative form; policy and statement that shall always be valid in any iteration of the STRAT Refinement -->

<!-- This input takes priority over architecture context and removed-context when they conflict. -->

<!-- After review: address findings below, then remove the needs_attention label from Jira. -->
