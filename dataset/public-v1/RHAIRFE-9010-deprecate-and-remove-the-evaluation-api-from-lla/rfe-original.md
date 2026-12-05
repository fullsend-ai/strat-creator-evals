# RHAIRFE-9010: Deprecate and remove the Evaluation API from Llama Stack distribution

**Priority:** Major
**Status:** Approved

## Problem

Users of the Red Hat AI platform encounter two separate, overlapping evaluation surfaces: the Llama Stack Evaluation API (/eval, /eval_tasks, scoring, benchmarks) and the platform-level evaluation capabilities provided by MLflow and Eval Hub. This fragmentation creates confusion about which evaluation path to use, leads to inconsistent workflows when teams adopt different tools for the same tasks, and makes it harder for new users to onboard because there is no single, clear evaluation story. The Llama Stack Eval API cannot match the breadth of the platform-native evaluation tools, yet its presence implies it is the recommended path for Llama Stack users — undermining adoption of the more capable platform evaluation capabilities.

## Goal / Overview

Provide users with a single, clear evaluation path by deprecating the Evaluation API (including /eval/run_eval, eval task registration, scoring, and benchmark endpoints) from the Red Hat Llama Stack distribution and directing them to the platform's purpose-built evaluation capabilities:

- **MLflow** — a first-party experiment tracking and evaluation framework that provides scoring functions, metric computation, dataset versioning, model comparison, and experiment management natively within the platform
- **Eval Hub** — a first-party evaluation control plane that provides centralized evaluation orchestration, benchmark management, and reporting across all AI workloads on the platform

Together, MLflow handles the scoring and experiment-level evaluation primitives while Eval Hub serves as the overarching evaluation control plane — providing a unified evaluation experience that eliminates the current fragmentation.

This consolidation also sharpens Llama Stack's focus on **agentic APIs** — the OpenAI-compatible Responses API, RAG APIs (file_search, vector_stores), the Conversations API, and other supplementary APIs that power agent workflows — so that users have a clear mental model: Llama Stack is the agentic runtime layer, while evaluation is a platform concern handled by purpose-built components.

## Acceptance Criteria

1. Users see clear deprecation notices when invoking Evaluation API endpoints in the Llama Stack distribution
2. Documentation directs users to MLflow for scoring/experiment tracking and Eval Hub for evaluation orchestration as the supported evaluation path
3. Migration guide is provided so current Eval API consumers can transition to platform evaluation capabilities
4. Eval-related providers, scoring functions, and benchmark configuration are removed from the default distribution manifest
5. No regression in agentic API functionality (Responses, RAG, Conversations)
