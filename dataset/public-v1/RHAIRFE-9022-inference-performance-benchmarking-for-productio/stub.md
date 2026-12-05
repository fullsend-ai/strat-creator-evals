---
strat_id: STRAT-9022
title: Inference Performance Benchmarking for Production-Ready LLM Deployments
source_rfe: RHAIRFE-9022
jira_key: null
priority: Undefined
status: Draft
workflow: null
latest_diff: null
---
## Business Need (from RFE)
# RHAIRFE-9022: Inference Performance Benchmarking for Production-Ready LLM Deployments

**Priority:** Undefined

**Status:** Stakeholder review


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
<!-- Use the Staff Engineer / SME Input section below to provide corrections or guidance. -->
<!-- To be filled by /strategy-refine -->

## Staff Engineer / SME Input

*Add technical corrections, architectural direction, component preferences, or domain expertise below. Write in declarative, cumulative form — statements that remain valid across refinement iterations. This input takes priority over architecture context when they conflict. After review: address findings, then remove the needs-attention label from Jira.*
