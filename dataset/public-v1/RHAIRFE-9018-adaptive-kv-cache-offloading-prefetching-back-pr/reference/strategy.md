---
strat_id: RHAISTRAT-9018
title: 'Adaptive KV Cache Offloading: Prefetching, Back-Pressure, and Load-vs-Recompute
  in vLLM'
source_rfe: RHAIRFE-9018
jira_key: RHAISTRAT-9018
priority: Major
status: Draft
workflow: null
latest_diff: null
---
## Business Need (from RFE)

# 

## Summary

When vLLM offloads KV cache to secondary tiers (CPU DRAM, local NVMe, shared storage), three performance cliffs emerge under production load: (1) GPU idles waiting for KV data that could have been prefetched earlier, (2) disk/network bandwidth saturation stalls both loads and stores with no feedback to the scheduler, and (3) no dynamic decision on whether to load cached blocks vs. recompute them when storage is overloaded. This RFE proposes three coordinated enhancements to the vLLM offloading path — early prefetching on request arrival, back-pressure signaling with tier prioritization, and an adaptive load-vs-recompute threshold — to eliminate P99 TTFT spikes and throughput collapse under saturated offloading tiers.

---



## Customer Need (WHAT)



### Problem 1: Late prefetching causes GPU idle stalls

When a request enters vLLM's waiting queue, the scheduler only triggers KV cache prefetch (from disk/CPU to GPU) when it actively processes the waiting queue. Under load, the running queue fills the token budget every step, so the waiting queue is never reached — and prefetch for new requests is delayed by seconds. When those requests are eventually scheduled, the GPU stalls waiting for I/O that should have started earlier.

**Observed impact:** Up to **350 ms per stall**, cumulative **32+ seconds of GPU idle** in production benchmarks (vLLM issue #41784). With disk offloading, P99 TTFT degrades significantly because the I/O → GPU transfer pipeline is not overlapped with compute.

### Problem 2: No back-pressure signaling from secondary tiers

vLLM's offloading framework does not expose back-pressure from secondary tiers (disk, shared storage) to the scheduler. When disk bandwidth is saturated — whether from concurrent eviction (PVC Evictor), excessive store operations, or high IOPS — the system continues dispatching load/store jobs that pile up, further degrading bandwidth for actual serving loads.

**Observed impact:** Throughput roof-lines when PVC Evictor is actively deleting (disk bandwidth consumed by deletion I/O); EngineCore deadlocks under SharedStorageOffloadingSpec when staging buffers exhaust (llm-d #457); secondary-tier lookups take unbounded time, forcing requests into long retry loops.

### Problem 3: No dynamic load-vs-recompute decision

There is no mechanism to determine at runtime whether loading cached KV blocks from a saturated tier is faster than simply recomputing them. When disk bandwidth is exhausted, loading 55K tokens from NVMe may take longer than recomputing the prefix on GPU — but vLLM always attempts the load regardless of tier health.

**What customers need:**

1. **Eager prefetching** — begin fetching KV data from secondary tiers (disk, P2P, shared storage) to CPU the moment a request arrives, not when the scheduler processes the waiting queue.
2. **Back-pressure awareness** — the scheduler should detect when offloading tiers are saturated and (a) throttle new store operations, (b) prioritize load operations for scheduled requests, and (c) fall back to recompute when loading is slower.
3. **Adaptive load-vs-recompute threshold** — a profiled or configured threshold that the scheduler uses to decide whether to wait for a slow load or recompute the prefix, accounting for current tier bandwidth utilization.
4. **Tier priority policies** — when multiple secondary tiers are defined, assign priority ordering and route operations to the tier with available bandwidth rather than saturating all tiers equally.

---



## Business Justification (WHY)



### Named customer and field evidence

- **Telco003 (llm-d PoC, 100–200M requests/day):** At this scale, every 350 ms GPU stall per request compounds into massive GPU waste. Eager prefetching directly reduces wasted compute time.
- **Fintech005 (financial services PoC):** KV preemption thrashing RCA identified NVMe-tier performance collapse under eviction pressure — back-pressure feedback would prevent the evictor from degrading serving throughput.
- **Internal Inference Engineering Runtime Team benchmarks:** Observed throughput roof-lining when NVMe evictor triggers; confirmed need for back-pressure detection from pending store/load jobs. Multi-replica scaling experiments show CephFS contention amplifies the problem.
- **Runtime stability thread:** Explicit team consensus that (a) vLLM needs profiled offloading thresholds, (b) prefetching should start at queue entry, and (c) back-pressure detection is critical for llm-d routing decisions.



### Strategic alignment

- **llm-d policy integration:** Load-vs-recompute and back-pressure signals feed directly into llm-d's routing layer — a saturated node can signal the router to direct requests to nodes with available offload bandwidth, enabling cluster-level load balancing.
- **Complements existing KV offload RFEs:** This RFE addresses the *performance intelligence* layer atop the offloading *infrastructure* already tracked in `[kv-cache-offload-local-nvme.md](kv-cache-offload-local-nvme.md)` and `[kv-cache-offload-ns-storage.md](kv-cache-offload-ns-storage.md)`.
- **Upstream influence opportunity:** Several of these features are in early upstream RFC/PR stage. Red Hat engineering can drive design and contribute implementations that shape the upstream interface.



### Upstream readiness

| Feature | Upstream state | Reference |
| --- | --- | --- |
| Early prefetch on request arrival | `on_new_request()` hook merged; PR #42170 and PR #44731 target eager prefetch for waiting-queue requests | [#41784](https://github.com/vllm-project/vllm/issues/41784), [#42170](https://github.com/vllm-project/vllm/pull/42170), [#44731](https://github.com/vllm-project/vllm/pull/44731) |
| Secondary-tier lookup timeout | PR #45765 adds opt-in `lookup_timeout_s`; does not yet implement full back-pressure signaling | [#45765](https://github.com/vllm-project/vllm/pull/45765) |
| Back-pressure API for connectors | Proposed in llm-d #457; not yet implemented in vLLM scheduler | [llm-d #457](https://github.com/llm-d/llm-d-kv-cache/issues/457) |
| LookupResult enum (RETRY/HIT_PENDING) | Merged; provides foundation for deferred-load decisions | [#46363](https://github.com/vllm-project/vllm/pull/46363) |
| Prefix-length threshold for lazy offload | PR #44791 adds static threshold; no dynamic profiling | [#44791](https://github.com/vllm-project/vllm/pull/44791) |
| Tiering lookup delay metrics | PR #47679 adds sync/async histograms for observability | [#47679](https://github.com/vllm-project/vllm/pull/47679) |
| Multi-tier scheduler-orchestrated transfers | PR #46556 adds scheduler-owned policy for multi-node tiering | [#46556](https://github.com/vllm-project/vllm/pull/46556) |
| Multi-tier offloading RFC | RFC #38260 defines the architecture; secondary tier priority not yet addressed | [#38260](https://github.com/vllm-project/vllm/issues/38260) |

---



## Acceptance Criteria



### Phase 1 — Eager Prefetch (3.5)

| # | Criterion |
| --- | --- |
| 1 | KV connector `on_new_request()` triggers secondary-tier prefetch to CPU the moment a request enters the scheduler (not when the waiting queue is processed) |
| 2 | Measurable **P99 TTFT improvement** on disk-offloading workloads (target: ≥50% reduction in GPU idle stall time vs. current behavior) |
| 3 | Prefetch is non-blocking and does not delay the scheduler loop when tiers are slow |
| 4 | Works with both native Offloading Connector and llm-d tiered cache (NVMe + CephFS secondary tiers) |



### Phase 2 — Back-Pressure and Tier Priority (3.5–3.6)

| # | Criterion |
| --- | --- |
| 5 | Connector exposes a back-pressure signal (e.g. pending job count, queue depth, or bandwidth utilization) to the scheduler |
| 6 | Scheduler throttles new store operations when back-pressure exceeds a configurable threshold |
| 7 | Under back-pressure, load operations for imminently-scheduled requests are prioritized over background stores |
| 8 | When multiple secondary tiers are configured, scheduler routes operations to the tier with lowest pressure rather than saturating all equally |
| 9 | PVC Evictor deletion no longer causes measurable throughput regression (target: <5% degradation during active eviction vs. no eviction) |



### Phase 3 — Adaptive Load-vs-Recompute (3.6)

| # | Criterion |
| --- | --- |
| 10 | Configurable threshold (static or profiled) for load-vs-recompute decision, expressed as maximum acceptable load latency before recompute is preferred |
| 11 | Scheduler uses real-time tier bandwidth metrics (from Phase 2 back-pressure signals) to dynamically choose load vs. recompute for each request |
| 12 | When recompute is chosen, the scheduler correctly allocates GPU prefill budget and does not attempt a load from the overloaded tier |
| 13 | Load-vs-recompute decision exposed via metrics for observability and llm-d routing integration |
| 14 | llm-d integration: back-pressure and recompute-rate signals exported to the EPP/router for cluster-level load balancing |

---



## Risks

| Risk | Mitigation |
| --- | --- |
| **Upstream prefetch hooks may change** — the `on_new_request()` interface is recent and may evolve | Engage upstream with tests and usage feedback; maintain compatibility shim if interface changes |
| **Back-pressure heuristic is workload-dependent** — wrong threshold causes premature recompute or continued stalls | Use configurable thresholds with sensible defaults; publish profiling guidance for common hardware (H100 + NVMe, H100 + CephFS) |
| **Load-vs-recompute profiling adds scheduler overhead** — constant monitoring of tier latency may slow scheduling | Amortize metrics collection across steps (not per-block); use exponential moving averages; gate dynamic mode behind opt-in flag |
| **PVC Evictor bandwidth interference may not be solvable in vLLM alone** — may require llm-d or K8s-level changes | Phase 2 mitigates via throttling stores during eviction; also investigate metadata-only deletion and I/O scheduling at the filesystem level |
| **Multi-tier priority may conflict with existing **`eviction_policy`** config** — user confusion about which knob controls what | Clear documentation separating "eviction policy within a tier" from "routing priority across tiers" |

---



## Design Notes



### Prefetch timing (Phase 1)

```
Current flow:
  request arrives → waiting queue → [scheduler processes waiting queue] → prefetch starts → GPU scheduled

Proposed flow:
  request arrives → on_new_request() → prefetch starts immediately → waiting queue → GPU scheduled (data ready)
```

The key insight: prefetch I/O should overlap with the time the request spends in the waiting queue. On a loaded system, requests wait 1–10+ scheduler steps before being scheduled — this is wasted prefetch opportunity.

### Back-pressure detection (Phase 2)

Signals available from the offloading framework:

- **Pending store job count** — how many blocks are queued for write to the secondary tier
- **Pending load job count** — how many blocks are being promoted from secondary → primary
- **Tier response latency** (exponential moving average) — detects when a tier is degraded
- **Disk queue depth** (from OS metrics or connector-reported) — direct bandwidth utilization signal

Policy options when back-pressure detected:

1. **Throttle stores** — stop offloading new blocks to the saturated tier
2. **Prioritize loads** — dedicate available I/O bandwidth to serving loads over background stores
3. **Route to alternate tier** — if another secondary tier has bandwidth, use it preferentially
4. **Signal recompute** — if load ETA exceeds recompute cost, tell scheduler to recompute instead



### Load-vs-recompute threshold (Phase 3)

The decision is: for a given request with N matched tokens in a secondary tier, is it faster to:

- **Load:** Transfer N tokens of KV cache from tier to GPU (cost = N × bytes_per_token / tier_bandwidth)
- **Recompute:** Run prefill on the GPU for those N tokens (cost = N × compute_time_per_token)

When tier bandwidth is healthy, loading is almost always faster (especially for long prefixes). When bandwidth is saturated, recompute may be faster. The threshold can be:

- **Static:** configured `max_load_latency_ms` per tier
- **Dynamic:** computed from real-time tier bandwidth EMA vs. known GPU prefill throughput

---



## Upstream References

| Reference | Link |
| --- | --- |
| KV prefetching not spawned on time (issue) | [#41784](https://github.com/vllm-project/vllm/issues/41784) |
| Eager KV cache prefetch for waiting queue (PR) | [#44731](https://github.com/vllm-project/vllm/pull/44731) |
| Notify connector on request arrival (PR) | [#42170](https://github.com/vllm-project/vllm/pull/42170) |
| on_new_request lifecycle hook (merged in NIXL PR) | [#41383](https://github.com/vllm-project/vllm/pull/41383) |
| Bound secondary tier lookup times (timeout/backpressure) | [#45765](https://github.com/vllm-project/vllm/pull/45765) |
| LookupResult enum | [#46363](https://github.com/vllm-project/vllm/pull/46363) |
| Multi-tier KV offloading RFC | [#38260](https://github.com/vllm-project/vllm/issues/38260) |
| Prefix-length threshold for lazy offload | [#44791](https://github.com/vllm-project/vllm/pull/44791) |
| Tiering lookup delay metrics | [#47679](https://github.com/vllm-project/vllm/pull/47679) |
| Scheduler-orchestrated multi-node tiering | [#46556](https://github.com/vllm-project/vllm/pull/46556) |
| llm-d backpressure API proposal | [llm-d #457](https://github.com/llm-d/llm-d-kv-cache/issues/457) |
| PVC Evictor deleter code | [llm-d-kv-cache deleter.py](https://github.com/llm-d/llm-d-kv-cache/blob/dade211e012fcde5114b3e8f19c2074b6c3ca583/kv_connectors/pvc_evictor/processes/deleter.py#L122) |
| vLLM KV Offloading Usage Guide | [docs.vllm.ai](https://docs.vllm.ai/en/latest/features/kv_offloading_usage/) |
| Generalized KV cache reuse RFC | [#25950](https://github.com/vllm-project/vllm/issues/25950) |

---



## Slack Signal References

| Channel | Signal | Link |
| --- | --- | --- |
| Internal discussion channel | Original discussion: prefetch on queue entry, back-pressure detection, load-vs-recompute threshold, tier priority | [internal reference removed] |
| Internal discussion channel | Disk bandwidth limiting factors — PVC Evictor contention, back-pressure from pending jobs, secondary tier stifling | same thread |
| Internal discussion channel | Benchmark PVC Evictor disk bandwidth impact; metadata-only deletion investigation | same thread |
| Internal discussion channel | PSAP: multi-replica experiments scaling up; CephFS performance issues observed | same thread |

---



## Related RFEs

| RFE | Relationship |
| --- | --- |
| `[kv-cache-offload-local-nvme.md](kv-cache-offload-local-nvme.md)` | Infrastructure prerequisite — provides the local NVMe tier this RFE optimizes |
| `[kv-cache-offload-ns-storage.md](kv-cache-offload-ns-storage.md)` | Infrastructure prerequisite — provides the shared storage tier this RFE optimizes |
| `[multi-tenant-kv-cache-accounting-llmd.md](multi-tenant-kv-cache-accounting-llmd.md)` | Complementary — per-tenant back-pressure and capacity signals feed into routing |

---



## Open Items (for Jira creation)

| # | Item | Owner |
| --- | --- | --- |
| 1 | Quantify PVC Evictor disk bandwidth impact with targeted benchmark | PSAP / Runtime |
| 2 | Confirm `on_new_request()` hook availability in target vLLM version for 3.5 | Runtime / Eng |
| 3 | Define back-pressure API surface with upstream (align with llm-d #457 proposal) | Runtime / Upstream |
| 4 | Profile load-vs-recompute breakeven on H100 + NVMe (GB/s threshold for common model sizes) | PSAP / Eng |
| 5 | Determine llm-d EPP integration point for exporting back-pressure signals to router | llm-d / Runtime |
| 6 | CephFS multi-replica bandwidth characterization (PSAP scaling experiments, EoW) | PSAP |

## Strategy (AI Generated by Agentic SDLC Pipeline)

### TL;DR

Deliver back-pressure signaling, eager prefetching, and adaptive load-vs-recompute decisions for vLLM's KV cache offloading path across three coordinated phases. The strategy centers on exposing tier health metrics from the llm-d-kv-cache connector framework to the vLLM scheduler and llm-d EPP, enabling the scheduling pipeline to throttle stores, prioritize loads, route around saturated tiers, and fall back to GPU recompute when loading is slower than prefilling. Back-pressure detection is the highest-priority deliverable; eager prefetch and load-vs-recompute build on its signals.

**Components**: vLLM (upstream), llm-d-kv-cache (fs_backend, PVC evictor), llm-d-inference-scheduler (EPP), llm-d (container images)

### Technical Approach

#### Phase Priority and Scope Rationale

Stakeholder review identified that the original RFE scope spans three distinct optimizations with different priority and risk profiles. This strategy preserves all three phases as a coordinated delivery but acknowledges the prioritization:

- **Back-pressure detection and tier priority (Phase 2)** is the highest-priority deliverable. It addresses the most severe production failure mode (throughput collapse under disk saturation, EngineCore deadlocks under SharedStorageOffloadingSpec) and directly enables cluster-level routing intelligence via llm-d EPP.
- **Eager prefetching (Phase 1)** has clear value for disk-offloading workloads but requires validation that the target production environments exhibit the specific conditions where it helps (scheduler unable to process waiting queue due to saturated running queue). Implementation is upstream-dependent with PRs actively progressing.
- **Adaptive load-vs-recompute (Phase 3)** builds on Phase 2 signals. Per stakeholder guidance, this should be implemented as routing-level hints through the llm-d EPP rather than static thresholds within vLLM, allowing cluster-level decision-making rather than per-node heuristics.

#### Phase 1: Eager Prefetching on Request Arrival

The core optimization is overlapping KV cache I/O with the time a request spends in the waiting queue. Currently, prefetch only begins when the scheduler processes the waiting queue, which under load may be delayed by multiple scheduler steps. The upstream `on_new_request()` lifecycle hook (merged via PR #41383) provides the entry point. PRs #42170 and #44731 build on this to trigger prefetch for waiting-queue requests earlier.

The llm-d-kv-cache `fs_backend` connector must implement the `on_new_request()` handler to initiate async block transfers from secondary tiers (NVMe, CephFS) to CPU staging buffers immediately upon request arrival. The C++ storage_offload extension already manages pinned memory pools (`MAX_STAGING_MEMORY_GB`, default 150 GB) and I/O threads (`THREADS_PER_GPU`, default 64) with read-preferring ratio (`READ_PREFERRING_RATIO`, 0.75). Eager prefetch leverages this existing infrastructure: it queues read operations in the I/O thread pool the moment matched KV blocks are identified, rather than waiting for the scheduler to promote the request from waiting to running.

The prefetch path must be non-blocking to avoid adding latency to the scheduler loop. If the secondary tier is slow or staging buffers are exhausted, the prefetch should degrade gracefully (partial prefetch or skip) rather than stall the scheduler. This connects directly to Phase 2: back-pressure signals determine whether eager prefetch is feasible for a given request.

#### Phase 2: Back-Pressure Signaling and Tier Priority

This is the architectural centerpiece. The current offloading framework has no feedback loop: the scheduler dispatches load and store operations to secondary tiers without visibility into tier health. When disk bandwidth is saturated (by concurrent PVC Evictor deletions, excessive store operations, or CephFS multi-replica contention), operations pile up and degrade both serving loads and background stores.

**Back-pressure signal surface.** The connector framework must expose a set of health metrics to the scheduler:

- Pending store job count (blocks queued for write to secondary tier)
- Pending load job count (blocks being promoted from secondary to primary)
- Tier response latency as an exponential moving average (detects degradation trends)
- Queue depth per tier (direct bandwidth utilization signal)

These metrics are available within the `fs_backend` connector, which already tracks I/O thread pool state and staging buffer utilization. The challenge is surfacing them through vLLM's connector interface to the scheduler. The upstream `LookupResult` enum (merged via PR #46363, includes RETRY and HIT_PENDING states) provides the foundation for deferred-load decisions, and PR #45765 adds `lookup_timeout_s` as an initial back-pressure mechanism. This strategy extends that with a richer signal surface.

**Scheduler response to back-pressure.** When back-pressure is detected, the scheduler applies a policy cascade:

1. Throttle new store operations to the saturated tier, freeing I/O bandwidth for serving loads
2. Prioritize load operations for imminently-scheduled requests over background stores (the `READ_PREFERRING_RATIO` in fs_backend already biases toward reads; back-pressure amplifies this)
3. When multiple secondary tiers are configured (e.g., NVMe + CephFS), route operations to the tier with available bandwidth rather than saturating all tiers equally. This aligns with the multi-tier architecture from RFC #38260 and the scheduler-orchestrated transfers in PR #46556
4. When load ETA exceeds GPU recompute cost, signal the scheduler to fall back to recompute (Phase 3)

**PVC Evictor coordination.** The PVC evictor's deletion I/O competes with serving I/O for disk bandwidth. The evictor uses an N+2 multiprocessing architecture (N crawlers + activator + deleter) with hysteresis thresholds (85% trigger, 70% target). A key architectural gap is that the evictor does not coordinate with active writers -- it relies on filesystem atomicity. Back-pressure signaling enables implicit coordination: when evictor deletions saturate disk bandwidth, the back-pressure signal causes the scheduler to throttle stores, reducing write contention without requiring direct evictor-scheduler communication.

**llm-d EPP integration.** Back-pressure signals must be exported to the llm-d inference scheduler (EPP) for cluster-level routing. The EPP already uses a plugin-based scoring framework with PollingDataSource plugins that scrape metrics from vLLM pods. A new back-pressure data source can poll tier health metrics from vLLM's existing Prometheus endpoint (PR #47679 adds tiering lookup delay histograms). The EPP can then incorporate tier health into routing decisions: a node with saturated offloading tiers receives lower scores, directing new requests to nodes with available bandwidth. This extends the existing `kv-cache-utilization-scorer` and `prefix-cache-scorer` plugin patterns.

#### Phase 3: Adaptive Load-vs-Recompute Decision

When a secondary tier is under severe back-pressure, loading cached KV blocks may be slower than recomputing them via GPU prefill. The decision depends on comparing estimated load latency (tokens multiplied by bytes-per-token divided by current tier bandwidth) against estimated recompute cost (tokens multiplied by compute-time-per-token for the given model and GPU).

Per stakeholder guidance, this decision should be implemented primarily at the llm-d routing level rather than as static per-node thresholds. The EPP is the right decision point because it has visibility across all nodes in the pool and can make a cluster-level optimal choice: route a request to a node where loading is fast rather than forcing a saturated node to choose between a slow load and recompute.

At the vLLM level, a configurable `max_load_latency_ms` per tier provides the local fallback. When the scheduler detects (from Phase 2 metrics) that the estimated load time exceeds this threshold, it allocates GPU prefill budget for recompute and does not attempt a load from the overloaded tier. The threshold can be static (configured) or dynamic (computed from the real-time tier bandwidth EMA vs. known GPU prefill throughput for the loaded model).

The load-vs-recompute decision and recompute rate must be exposed as Prometheus metrics for observability and llm-d routing integration. The EPP can use the recompute rate as a signal: a node with high recompute rate indicates tier distress, and the router can prefer nodes where cached data is readily available.

### Affected Components

- **vLLM** (upstream / Inference Engineering): Scheduler modifications for back-pressure response, eager prefetch triggering via `on_new_request()`, load-vs-recompute decision logic
- **llm-d-kv-cache / fs_backend** (llm-d team): Back-pressure metric exposure from I/O thread pool, eager prefetch implementation in connector handler, tier health Prometheus metrics
- **llm-d-kv-cache / PVC evictor** (llm-d team): ZMQ event coordination with back-pressure signals, optional throttle-awareness during active eviction
- **llm-d-inference-scheduler / EPP** (llm-d team): New back-pressure scoring plugin, tier health data source, recompute-rate signal integration for cluster-level routing
- **llm-d** (llm-d team): Container image updates to include vLLM with back-pressure and prefetch support

### Impacted Teams

- **Inference Engineering / Runtime** (vLLM upstream): Drive upstream PRs for prefetch hooks, back-pressure connector interface, and load-vs-recompute scheduler logic
- **llm-d team** (llm-d-kv-cache, llm-d-inference-scheduler, llm-d): fs_backend connector changes, EPP plugin development, container image integration
- **PSAP** (performance benchmarking): PVC evictor bandwidth characterization, prefetch benefit validation, load-vs-recompute breakeven profiling

### High Level Requirements

1. [P0] Connector exposes back-pressure signals (pending job counts, tier latency EMA, queue depth) to the vLLM scheduler
2. [P0] Scheduler throttles new store operations when back-pressure exceeds a configurable threshold
3. [P0] Under back-pressure, load operations for imminently-scheduled requests are prioritized over background stores
4. [P0] Back-pressure metrics exported via Prometheus for EPP consumption and observability
5. [P1] When multiple secondary tiers are configured, scheduler routes operations to the tier with lowest pressure
6. [P1] KV connector `on_new_request()` triggers secondary-tier prefetch to CPU on request arrival
7. [P1] Prefetch is non-blocking and degrades gracefully when staging buffers are exhausted or tiers are slow
8. [P1] Configurable load-vs-recompute threshold with real-time tier bandwidth awareness
9. [P1] Load-vs-recompute decision exposed as Prometheus metrics for EPP routing integration
10. [P2] EPP back-pressure scoring plugin for cluster-level routing away from tier-saturated nodes
11. [P2] llm-d routing integration: recompute-rate and back-pressure signals exported to EPP for cluster-level load balancing
12. [P2] PVC Evictor deletion causes less than configurable throughput degradation during active eviction

### Dependencies

- **vLLM `on_new_request()` hook** (external/upstream, exists): Foundation for Phase 1 eager prefetch. Merged in PR #41383. Risk: interface may evolve in upcoming vLLM releases
- **vLLM connector back-pressure interface** (external/upstream, needed): PR #45765 adds `lookup_timeout_s`; full back-pressure API proposed in llm-d #457 but not yet implemented. This is the critical upstream dependency
- **LookupResult enum extensions** (external/upstream, exists): RETRY and HIT_PENDING states merged in PR #46363. Provides foundation for deferred-load decisions
- **Multi-tier scheduler-orchestrated transfers** (external/upstream, needed): PR #46556 adds scheduler-owned policy for multi-node tiering. Required for tier priority routing
- **Tiering lookup delay metrics** (external/upstream, needed): PR #47679 adds sync/async histograms. Required for back-pressure observability
- **llm-d-inference-scheduler plugin framework** (internal, exists): EPP plugin architecture supports new scorer plugins. No changes to framework needed
- **KV cache offloading infrastructure** (internal, exists): NVMe and shared storage offloading tiers must be functional. Tracked in related RFEs for kv-cache-offload-local-nvme and kv-cache-offload-ns-storage
- **PSAP benchmark infrastructure** (internal, exists): Required for profiling PVC evictor impact and load-vs-recompute breakeven points
- **Optional:** Prefix-length threshold for lazy offload (PR #44791, static threshold) -- informational baseline for load-vs-recompute dynamic threshold

### Non-Functional Requirements

- **Performance (P99 TTFT)**: Phase 1 targets measurable P99 TTFT improvement on disk-offloading workloads. The RFE cites 350 ms per GPU stall and 32+ seconds cumulative GPU idle in production benchmarks (RFE: vLLM issue #41784). Exact improvement targets need validation via PSAP benchmarking -- see Open Questions
- **Performance (throughput under eviction)**: Phase 2 targets reduced throughput degradation during PVC Evictor active eviction. The RFE targets less than 5% degradation vs. no eviction. This target needs PSAP validation with specific hardware profiles -- see Open Questions
- **Backwards Compatibility**: All three phases must be backwards-compatible with existing offloading configurations. Back-pressure signaling is additive (new metrics and connector interface methods). Eager prefetch is opt-in via the `on_new_request()` hook. Load-vs-recompute is gated behind a configurable threshold (disabled by default). No existing configuration knobs are removed or semantically changed (architecture context: llm-d-kv-cache fs_backend configuration)
- **Observability**: Back-pressure metrics, prefetch activity, and load-vs-recompute decisions exposed via Prometheus endpoint, consistent with the existing vLLM and llm-d-kv-cache metrics patterns (architecture context: llm-d-kv-cache Integration Points, PR #47679 tiering histograms)
- **Scalability**: Back-pressure metrics collection must not add per-block overhead. Metrics should be amortized across scheduler steps using exponential moving averages, consistent with the existing PollingDataSource pattern in the EPP (architecture context: llm-d-inference-scheduler, 50ms default polling interval)

### Out-of-Scope

- KV cache offloading infrastructure (NVMe, CephFS tier provisioning) -- covered by separate RFEs for kv-cache-offload-local-nvme and kv-cache-offload-ns-storage
- Per-tenant back-pressure accounting and capacity signals -- covered by multi-tenant-kv-cache-accounting-llmd RFE
- GPU Direct Storage (GDS) optimization for the offloading transfer path -- already supported as optional in fs_backend C++ extension
- Cross-node KV transfer via NIXL/RDMA for disaggregated prefill/decode -- handled by the llm-d routing sidecar and is orthogonal to tier back-pressure
- Autoscaling integration (scaling up nodes when all nodes report tier saturation) -- WVA and HPA/KEDA handle scaling separately
- Object storage (S3) tier back-pressure -- Phase 2 focuses on POSIX filesystem and CephFS tiers; S3 via NIXL has different I/O characteristics
- vLLM CPU offloading (DRAM tier) back-pressure -- CPU DRAM offloading uses a different path than secondary-tier disk offloading and has distinct performance characteristics
- Upstream vLLM UI/CLI changes for threshold configuration -- this strategy covers the API and scheduler integration, not user-facing configuration tooling
- KServe/LLMInferenceService CRD changes -- back-pressure and prefetch are runtime behaviors within the vLLM + llm-d-kv-cache stack, not KServe-level configuration

### Acceptance Criteria (Proposed -- requires PM/Engineering validation)

1. Given a vLLM instance with disk-offloading enabled and a secondary tier under back-pressure (pending store jobs exceeding threshold),

   when new requests arrive requiring KV cache stores,    then the scheduler throttles store operations to the saturated tier,    measured by pending store job count stabilizing (not growing unboundedly) and serving request latency remaining within baseline.

1. Given a vLLM instance with multiple secondary tiers configured (e.g., NVMe + CephFS) and one tier under back-pressure,

   when the scheduler dispatches load/store operations,    then operations are routed to the tier with available bandwidth,    measured by I/O operation distribution shifting away from the saturated tier as observed in tier-level Prometheus metrics.

1. Given a vLLM instance with eager prefetch enabled and disk-offloading active,

   when a request with a known KV cache prefix arrives at the scheduler,    then prefetch I/O for matched blocks begins within one scheduler step of request arrival (not deferred until waiting queue processing),    measured by prefetch-start timestamp relative to request-arrival timestamp in scheduler logs or metrics.

1. Given a vLLM instance with PVC Evictor actively deleting cache files,

   when inference requests are concurrently served,    then serving throughput degradation is below a validated threshold compared to no-eviction baseline,    measured by request throughput (tokens/second) under eviction vs. without eviction in controlled benchmark.

1. Given a secondary tier with bandwidth saturation such that estimated load time exceeds GPU recompute time,

   when the scheduler evaluates whether to load or recompute KV blocks for a request,    then the scheduler chooses recompute, allocates GPU prefill budget, and does not attempt a load from the overloaded tier,    measured by load-vs-recompute decision metric incrementing "recompute" and no load I/O initiated for that request.

1. Given a cluster with multiple vLLM nodes managed by llm-d EPP,

   when one node's offloading tier is saturated (high back-pressure),    then the EPP routes new requests preferentially to nodes with lower tier pressure,    measured by request distribution shifting away from the saturated node as observed in EPP routing decision metrics.

1. Back-pressure metrics (pending job counts, tier latency EMA, queue depth per tier) are exposed on vLLM's Prometheus endpoint,

   measured by Prometheus scrape returning non-zero metric values under load.

1. Load-vs-recompute decision rate is exposed as a Prometheus counter (load vs. recompute choices),

   measured by metric availability and correlation with tier health metrics.

1. Eager prefetch does not block the scheduler loop when a secondary tier is unresponsive,

   measured by scheduler step latency remaining within baseline when a tier times out during prefetch.

### Effort Estimate

**XL (10-14 sprints)**

- **Back-pressure connector interface and scheduler integration (Phase 2)**: 4-5 sprints. Requires upstream vLLM changes to the connector interface, scheduler policy implementation, and fs_backend metric exposure. Cross-team coordination between Inference Engineering (upstream) and llm-d team (fs_backend).
- **Eager prefetch implementation (Phase 1)**: 2-3 sprints. Upstream `on_new_request()` hook exists; implementation in fs_backend is bounded. Dependent on upstream PRs #42170 and #44731 landing.
- **Load-vs-recompute threshold (Phase 3)**: 2-3 sprints. Builds on Phase 2 signals. Scheduler decision logic plus EPP routing integration.
- **EPP back-pressure plugin and cluster routing**: 2-3 sprints. New EPP scorer plugin, data source for tier health metrics, integration testing across multi-node topology.
- **PSAP benchmarking and validation**: Parallel with implementation. PVC evictor bandwidth characterization, prefetch benefit validation, load-vs-recompute profiling.

The scope risk flagged by stakeholder review is relevant: if upstream PRs stall or the connector interface requires more extensive changes than anticipated, individual phases may need to be descoped or deferred. Phase 2 (back-pressure) should be prioritized as it has the highest impact and enables the other phases.

### Risks

- **Upstream connector interface changes may require multiple vLLM release cycles**: The back-pressure API (llm-d #457) is proposed but not yet implemented in vLLM's scheduler. If upstream adoption is slow, the full back-pressure surface may not land in a single release. -- *Mitigation*: Implement incremental back-pressure using the existing `lookup_timeout_s` (PR #45765) and `LookupResult` enum as a first step; pursue full API as a follow-on. Maintain Red Hat engineering engagement in upstream PRs.

- **Eager prefetch may not show benefit in all production environments**: Stakeholder review notes that "eager prefetching requires very specific circumstances." If the scheduler's running queue rarely fills the token budget, prefetch timing has minimal impact. -- *Mitigation*: PSAP to characterize workloads where prefetch timing is the bottleneck before committing full implementation. Gate Phase 1 behind opt-in configuration. Validate with Telco003's workload profile (100-200M requests/day).

- **PVC Evictor bandwidth interference may not be fully solvable within vLLM**: The evictor's N+2 multiprocessing deletion pattern uses filesystem-level `xargs rm -f` which competes with serving I/O at the block device layer, below vLLM's control. -- *Mitigation*: Phase 2 throttles stores during eviction (reduces write contention). Additionally investigate metadata-only deletion and I/O scheduling at the filesystem level. If filesystem-level solutions are needed, escalate to platform team for OS/storage tuning guidance.

- **Multi-tier priority may conflict with existing `eviction_policy` configuration**: Users may be confused about "eviction policy within a tier" vs. "routing priority across tiers." -- *Mitigation*: Documentation clearly separating the two concepts. New tier priority config uses a distinct namespace from per-tier eviction policy.

- **Back-pressure threshold tuning is workload-dependent**: An overly aggressive threshold causes premature recompute (wasting GPU); an overly conservative threshold fails to prevent stalls. -- *Mitigation*: Provide configurable thresholds with validated defaults. PSAP publishes profiling guidance for common hardware profiles (H100 + NVMe, H100 + CephFS). Dynamic EMA-based thresholds reduce sensitivity to static misconfiguration.

- **Scope exceeds single-feature size**: The RFE spans three optimization phases with distinct upstream dependencies, which stakeholder review flagged as too large. -- *Mitigation*: Phase 2 (back-pressure) is prioritized as independently shippable. Phase 1 and Phase 3 can be deferred to subsequent releases if upstream dependencies or capacity constraints arise. Each phase is designed to deliver incremental value.

- **CephFS multi-replica contention amplifies back-pressure complexity**: PSAP scaling experiments show CephFS performance issues under multiple replicas. Back-pressure from one replica's I/O may affect others on the same CephFS volume. -- *Mitigation*: Tier latency EMA captures per-pod observed latency regardless of cause. CephFS-specific contention is surfaced through the same back-pressure signals. PSAP to characterize CephFS bandwidth per replica count.

### Assumptions

- The vLLM `on_new_request()` lifecycle hook (PR #41383) remains stable in the target vLLM version for RHOAI 3.6 -- needs validation
- Upstream PRs for eager prefetch (#42170, #44731) land or are implementable as midstream patches -- needs validation
- The `LookupResult` enum (PR #46363) is sufficient as a foundation for deferred-load decisions without requiring new vLLM scheduler states -- confirmed (merged)
- The fs_backend C++ storage_offload extension's I/O thread pool metrics are accessible from the Python connector layer for back-pressure signal exposure -- needs validation
- PVC Evictor deletion I/O is the primary source of disk bandwidth contention in production (vs. other filesystem operations) -- needs validation via PSAP benchmark
- The EPP PollingDataSource pattern (50ms default polling interval) provides sufficient granularity for back-pressure signal ingestion -- confirmed (architecture context: llm-d-inference-scheduler)
- GPU prefill throughput for target models can be reliably estimated or profiled for the load-vs-recompute decision -- needs validation
- CephFS shared storage tier is deployed as ReadWriteMany PVC shared across vLLM pods -- confirmed (architecture context: llm-d-kv-cache)

### Open Questions

- **What is the quantified PVC Evictor disk bandwidth impact on serving throughput?** *(Owner: PSAP / Runtime)* -- Determines how aggressive Phase 2 throttling needs to be and validates the <5% degradation target from the RFE
- **Is the `on_new_request()` hook available and stable in the target vLLM version for RHOAI 3.6?** *(Owner: Runtime / Eng)* -- Blocks Phase 1 implementation
- **What is the load-vs-recompute breakeven point on H100 + NVMe for common model sizes (7B, 70B, 405B)?** *(Owner: PSAP / Eng)* -- Determines the default threshold for Phase 3 and validates whether static or dynamic thresholds are sufficient
- **What is the CephFS per-replica bandwidth characterization under multi-replica scaling?** *(Owner: PSAP)* -- Determines whether CephFS-specific back-pressure handling is needed beyond the general tier EMA approach
- **What is the upstream timeline for the back-pressure connector API (llm-d #457)?** *(Owner: Runtime / Upstream)* -- Determines whether Phase 2 can be fully upstream or requires midstream implementation
- **Should the P99 TTFT improvement target (50% reduction in GPU idle stall time) from the RFE be adopted as-is, or does it need re-baselining for the target hardware and workload profile?** *(Owner: PSAP / PM)* -- Determines acceptance criteria thresholds
- **What is the integration point for exporting back-pressure signals from vLLM Prometheus metrics to the EPP?** *(Owner: llm-d / Runtime)* -- Determines whether existing metric scraping is sufficient or a new data source plugin type is needed in the EPP

### Supporting Documentation

- Source RFE: RHAIRFE-9018
- Architecture context: llm-d-kv-cache (v0.7.0-rc2), llm-d-inference-scheduler (rhoai-3.5-ea.2), llm-d (v0.8)
- Upstream references: vLLM PRs #41383, #42170, #44731, #45765, #46363, #44791, #47679, #46556; RFC #38260; llm-d #457
- Architecture overlay: 0011 (KServe LLMInferenceService and llm-d integration architecture)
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
