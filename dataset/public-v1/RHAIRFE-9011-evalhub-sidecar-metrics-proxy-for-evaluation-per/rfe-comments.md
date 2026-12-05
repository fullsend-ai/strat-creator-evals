# Comments: RHAIRFE-9011

## SME — 2026-04-04

automation bot The following technical implementation details were removed from the RFE description during review. This content is better suited for a RHAISTRAT and is preserved here for reference:

## ### Sidecar Changes

- Expose a local push endpoint (on localhost only, not externally accessible) that accepts `text/plain` (Prometheus exposition format) or `application/json` metric payloads from the evaluation process.
- Authenticate outbound metric pushes to the EvalHub Server's `/jobs/{id}/metrics` endpoint using the pod's projected Service Account token (automatically available in K8s Job pods).
- Forward OTEL trace context headers received from the evaluation process to maintain trace continuity.

## ### EvalHub Server Changes

- Extend `/jobs/{id}/metrics` endpoint to receive sidecar-pushed metrics and register them with the Prometheus metrics registry under the job's label set.

## ### SDK Changes

- Add a `MetricsPushCallback` that pushes evaluation performance metrics (tokens/second, samples/second, batch duration, memory usage) to `http://localhost:{SIDECAR_PORT}/metrics/push` at configurable intervals.
