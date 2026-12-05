# RHAIRFE-9006: Environment Card Generation per-eval run in eval-hub

**Priority:** Major

**Status:** Stakeholder review


## Feature Overview

Enable eval-hub to automatically generate standardized Environment Cards for every evaluation run, creating a complete, versioned documentation ecosystem that ensures reproducibility, governance compliance, and evaluation transparency.

**Value Proposition:** Organizations running AI evaluations gain automatic documentation of *how* it was evaluated (Environment Cards) enabling the path to complete reproducibility, fair benchmark comparisons, regulatory compliance (EU AI Act, FedRAMP), and informed deployment decisions. This eliminates the "reproducibility crisis" where evaluation results cannot be trusted without careful reconstruction of undocumented infrastructure and configuration choices.

**Integration:** Environment Cards are automatically generated, versioned, linked to evaluation results (MLflow experiments), and optionally integrated with OCI Model Cards for comprehensive AI system documentation.

## Requirements

### Environment Card Generation

*Note: Much of the hardware information is already collected by the model validation team. This should expand on that metadata and provide a standardized way to store/present it.*

**Objective:** Automatically capture the evaluation infrastructure and configuration context

**Acceptance Criteria:**

- [ ] Generate Environment Card (YAML/JSON) for every evaluation run capturing:
  - Hardware section (compute resources, GPUs, memory, interconnect)
  - Software section (OS, runtime, frameworks, libraries with exact versions)
  - Configuration section (batch size, parallelism, optimizations, eval-specific parameters)
  - Performance section (throughput, latency, resource utilization)
  - Context section (deployment type, isolation level, regulatory compliance)
  - Provenance section (linked EvalCard, Model Card references)
- [ ] Auto-detect infrastructure details from execution environment (Kubernetes, bare metal, cloud)
- [ ] Capture framework-specific configurations for each evaluation provider
- [ ] Support privacy-aware redaction of sensitive fields (costs, specific identifiers)
- [ ] Allow custom field extensions for organization-specific requirements
- [ ] Validate Environment Cards against standard schema before storage

## Background

Refer to [internal reference removed] for a holistic view and background.

### The Evaluation Documentation Gap

Current eval-hub generates evaluation results (metrics, scores) but lacks standardized documentation for:

1. **What was evaluated and how it performed** (missing EvalCards)
2. **Where and how the evaluation was conducted** (missing Environment Cards)

This creates three critical problems identified in AI evaluation research:

**Reproducibility Crisis:** Published results cannot be trusted without careful reconstruction of undocumented infrastructure choices. Different GPU architectures, framework versions, and configurations produce varying results, making it impossible to reproduce evaluations without complete environment documentation.

**Accessibility Crisis:** Evaluation documentation is scattered across MLflow logs, code comments, README files, and tribal knowledge, making it difficult for teams to understand past evaluations.

**Governance Crisis:** Without standardized evaluation reports, organizations struggle with risk assessment, accountability, and regulatory compliance (EU AI Act, FedRAMP, HIPAA).

### The Four-Card Documentation Ecosystem

Complete AI system documentation requires four complementary standards:

- **Model Cards:** Model characteristics and capabilities (established standard)
- **Data Cards:** Training/evaluation dataset documentation (established standard)
- **EvalCards:** Evaluation results and benchmark performance (proposed 2025)
- **Environment Cards:** Infrastructure and configuration context

This feature implements automated generation of **Environment Cards** for eval-hub.
