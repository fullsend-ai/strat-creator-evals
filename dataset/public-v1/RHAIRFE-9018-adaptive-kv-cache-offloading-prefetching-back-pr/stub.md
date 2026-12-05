---
strat_id: STRAT-9018
title: 'Adaptive KV Cache Offloading: Prefetching, Back-Pressure, and Load-vs-Recompute
  in vLLM'
source_rfe: RHAIRFE-9018
jira_key: null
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
<!-- DO NOT manually modify this section. It is generated and maintained by the pipeline. -->
<!-- Use the Staff Engineer / SME Input section below to provide corrections or guidance. -->
<!-- To be filled by /strategy-refine -->

## Staff Engineer / SME Input

*Add technical corrections, architectural direction, component preferences, or domain expertise below. Write in declarative, cumulative form — statements that remain valid across refinement iterations. This input takes priority over architecture context when they conflict. After review: address findings, then remove the needs-attention label from Jira.*
