## Problem Statement

Platform operators and data scientists running model evaluations on RHOAI have no visibility into evaluation performance while jobs are in progress. Evaluation jobs run as ephemeral K8s Job pods that terminate on completion, so performance data (throughput, latency, resource utilization) is only available -- if at all -- after the job finishes. For long-running evaluations (large models, large datasets), this means operators cannot detect stalled jobs, identify resource bottlenecks, or estimate time-to-completion until the job has already ended.

This lack of real-time observability creates several business problems:

- **Wasted compute costs**: Long-running evaluation jobs that are performing poorly (e.g., throughput degradation due to memory pressure) consume expensive GPU time for hours before anyone notices. Platform operators managing shared GPU clusters need real-time signals to make informed scheduling and resource allocation decisions.
- **Blocked iteration cycles**: Data scientists running comparative evaluations across model variants cannot assess relative performance without waiting for all jobs to complete. Real-time metrics would allow early termination of underperforming runs, accelerating the evaluation-to-deployment cycle.
- **Operational blind spots in production evaluation pipelines**: Organizations building automated evaluation pipelines (e.g., as part of CI/CD for model validation) need programmatic access to evaluation performance metrics for alerting and gating decisions. Without real-time metrics, pipeline failures are detected only after timeout thresholds, increasing mean time to recovery.

The current EvalHub sidecar acts as a reverse proxy for authentication of OCI and EvalHub API calls from within the evaluation container. It has no capability to proxy evaluation performance metrics out of the ephemeral pod to any observable system.

## Requirements

- Real-time evaluation performance metrics -- including throughput (tokens/second, samples/second), latency (batch duration), and resource utilization (memory usage) -- must be observable during job execution, not only after completion.
- Metrics must be available through the platform's existing observability stack (Prometheus) so that operators can use standard tooling (Grafana dashboards, alerting rules) without additional infrastructure.
- The evaluation SDK must provide a mechanism for evaluation code to emit performance metrics with minimal integration effort (e.g., a callback or hook).
- The metrics transport must handle the ephemeral nature of K8s Job pods -- the solution should not depend on external systems being able to scrape the pod directly.
- The existing EvalHub sidecar infrastructure should be leveraged as the metrics egress path, but engineering should determine the specific transport architecture, endpoint design, payload formats, and authentication approach.
- Trace context continuity should be maintained so that evaluation metrics can be correlated with broader platform traces.

## Impact Metrics

- Enables real-time evaluation throughput monitoring during long-running jobs (not just post-completion metrics)
- Reduces wasted GPU compute by enabling early detection of poorly-performing evaluation runs
- Enables GPU utilization correlation with evaluation throughput (when combined with Node Exporter metrics)

## Scope

In scope: Real-time metrics transport from evaluation pods to the platform observability stack via the EvalHub sidecar; SDK-level metrics emission capability; server-side metrics ingestion and Prometheus registration.

**Out of scope:** Node-level GPU metrics (separate concern, available via DCGM Exporter); Prometheus scraping configuration for job pods (not needed with push model).
