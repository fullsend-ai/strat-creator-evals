# RHAIRFE-9012: Deployment Optimization Assistant

**Priority:** Critical
**Status:** Stakeholder review
**Target Version:** rhoai-3.5

## Summary

Once an AI Engineer has selected a model to deploy on OpenShift AI, they face a second challenge: determining the optimal deployment configuration to balance cost, latency, and throughput for their specific traffic patterns and hardware. Today, this requires manual experimentation with runtime configurations, accelerator profiles, and autoscaling settings, leading to inefficient GPU utilization and wasted infrastructure spend.

## Problem Statement

Enterprise customers deploying models on OpenShift AI lack tooling to determine the optimal runtime configuration for their workload. After selecting a model, teams must manually experiment with different serving runtimes, accelerator profiles, quantization settings, and autoscaling parameters. Without empirical performance data for their specific hardware and traffic patterns, they default to conservative configurations that waste GPU resources or aggressive configurations that degrade latency. This trial-and-error process can take days and consumes expensive GPU time.

## Affected Customers

- **Primary:** AI Engineers and LLMOps teams at enterprises (e.g., Defense001, Fintech004, Telco001) who need to optimize model deployment for production workloads with cost and performance constraints.
- **Secondary:** Platform Admins responsible for GPU utilization efficiency across the cluster.

## Business Justification

- **Infrastructure Efficiency:** Optimized deployment configurations reduce GPU waste, directly impacting cloud/infrastructure costs for enterprise customers.
- **Time-to-Production:** Reduces the deployment optimization phase from days of manual experimentation to a guided, evidence-based process.
- **Competitive Differentiation:** Positions OpenShift AI as a platform that not only hosts models but actively optimizes their operational efficiency with real performance evidence.

## Acceptance Criteria

- [ ] For a selected model, system generates multiple distinct deployment configurations varying key parameters (e.g., serving runtime, accelerator profile, quantization level, autoscaling strategy).
- [ ] System provides empirical performance evidence for the generated configurations, based on the user's stated workload characteristics and priorities.
- [ ] System reports key performance metrics including time-to-first-token (TTFT), tail latency, throughput (tokens/sec), and GPU utilization for each configuration.
- [ ] System recommends a deployment configuration based on the user's stated priority (e.g., latency vs. cost vs. throughput), with a justification linking the recommendation to the reported metrics.

## Success Criteria

- Users can go from a selected model to an optimized, evidence-backed deployment configuration without manual trial-and-error experimentation.
- Recommended configurations demonstrably improve on naive defaults for the user's stated priority dimension.

## Scope

### In Scope

- Generation of multiple deployment configuration candidates for a given model
- Performance evaluation of candidate configurations against user workload characteristics
- Metric-driven comparison and recommendation with justification

### Out of Scope

- Model selection and recommendation (covered by a separate RFE)
- Ongoing production monitoring and auto-tuning of deployed configurations
