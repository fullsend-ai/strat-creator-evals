# Comments: RHAIRFE-9022

## SME — 2026-03-08

This is becoming more important following successful testing by Fintech001 and their positive experience using GuideLLM over their own home grown solutions.

## automation bot — 2026-04-10

*automation bot* The following technical implementation details were removed from the RFE description during review. This content is better suited for a RHAISTRAT and is preserved here for reference:

## ### Execution via Custom Resource Definition (CRD)

The execution model will follow the established pattern for batch job evaluation in RHOAI, similar to the approach used by the LMEvalJob resource:

- Declarative Job Definition: A Custom Resource Definition (CRD), such as GuideLLMJob, will be introduced or utilize an existing Evaluation Job CRD to define the performance benchmarking execution declaratively.
- Parameter Capture: This CRD will capture all necessary execution parameters, including the model deployment target, load profiles (e.g., sweep, throughput), duration (--max-seconds), and data inputs (--data).
- Operator Orchestration: The CRD will be managed by the TrustyAI Operator, allowing for orchestration of asynchronous, potentially resource-intensive batch processing workloads.

## ### Llama Stack integration

A Llama Stack provider will be created to facilitate the native integration of the GuideLLM framework as an out-of-the-box evaluation capability within the GenAI Evaluation Stack platform.

