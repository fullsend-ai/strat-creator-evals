---
strat_id: RHAISTRAT-9009
title: Responses API Tool Calling Parity with Chat Completions
source_rfe: RHAIRFE-9009
jira_key: RHAISTRAT-9009
priority: Major
status: Refined
---
## Business Need (from RFE)
# Responses API Tool Calling Parity with Chat Completions

Upstream refs: #36435, #29725, #37167, #27263, RFC #33381 (openresponses spec alignment)

## Summary

Tool calling works through Chat Completions (`/v1/chat/completions`) via ToolParser plugins with consistent behavior across models. The Responses API (`/v1/responses`) has three separate context implementations with different levels of tool calling support. The default path for most models has zero tool call parsing. Users switching from Chat Completions to Responses API get broken tool calling with no indication of what went wrong.

This is one feature: **tool calling parity between the Responses API and Chat Completions** — same parsing, same event types, same multi-turn behavior regardless of which API the user hits.

## Problem

### Three context types, three levels of tool calling support

The Responses API dispatches requests through one of three context types depending on model and configuration:

| Context | When used | Tool call support | Streaming | Multi-turn |
| --- | --- | --- | --- | --- |
| HarmonyContext | GPT-OSS models only | Yes (Harmony parser) | Yes | Yes (MCP) |
| ParsableContext | Experimental only (env var gated) | Yes (ToolParser) | Partial | Partial |
| SimpleContext | Default for all non-Harmony models | None | None | None |

The default path (SimpleContext) — used for every non-GPT-OSS model — has no ToolParser integration. When a model generates a tool call, the raw text (XML tags, JSON, special tokens) is returned as `output_text` instead of being parsed into structured `function_call` output items. Chat Completions does not have this problem because it always routes through ToolParser when a tool parser is configured.

### Concrete parity gaps

1. **Default path ignores tool calls entirely:** Non-Harmony models (Mistral, Qwen3, Nemotron3) via Responses API return raw parser tokens as text. The same model+prompt via Chat Completions returns structured `tool_calls`.
2. **Streaming emits wrong event types:** Even with partial support, streaming emits `ResponseTextDeltaEvent` instead of `ResponseFunctionCallArgumentsDeltaEvent` for non-Harmony models (#36435, #29725).
3. **Tool call + text combination is broken:** When a model generates both text and tool calls in one response, the Responses API incorrectly combines them (#37167).
4. **Multi-turn tool calling gaps:** Sending tool results back crashes with `NoneType` errors for non-Harmony models (#33017). Multi-turn conversation not supported (#33089).
5. **Experimental gate blocks adoption:** The context type closest to parity (ParsableContext) requires `VLLM_USE_EXPERIMENTAL_PARSER_CONTEXT=1` — not the default, not documented, and has its own CI failures (#34459).

## Business Impact

- **The Responses API is the agentic API; agentic AI is a 2026 strategic investment.** The Responses API is OpenAI's API for agentic use cases — tool calling, MCP server integration, and multi-turn conversations with state management. LlamaStack has deprecated its Agents API in favor of the Responses API (moved in 0.4.0). The entire Red Hat agentic stack — from LlamaStack to Lightspeed products — depends on the Responses API for tool calling. If tool calling doesn't work in the Responses API, the agentic stack doesn't work.
- **Internal AI Platforms confirmed Responses API is only partially supported and GPT-OSS only.** The IT AI Platforms team reported: "The `/v1/responses` endpoint is currently only partially supported, and only available in our gpt models." Internal teams building on RHOAI cannot use the Responses API for non-GPT-OSS models at all — they must fall back to Chat Completions, which defeats the purpose of the Responses API's agentic capabilities (state management, multi-turn threading via `previous_response_id`).
- **Agentic/MCP team has a direct dependency.** The Agentic/MCP team stated: "We'll need [Responses API] to be capable at the inference gateway and vllm levels." The team implementing OpenAI Responses API compatibility for LlamaStack is blocked on vLLM-level parity.
- **Cannot benchmark agentic scenarios without this.** The GuideLLM team noted: "Currently, GuideLLM does not support responses API, so we can't benchmark agentic scenarios." Without Responses API tool calling parity, Red Hat cannot measure or demonstrate agentic inference performance — affecting customer PoCs and competitive evaluations.
- **Responses API is out of scope for the routing layer.** The RHAI API Compatibility working group explicitly placed the Responses API "Out of Scope" for llm-d, meaning parity must be solved at the vLLM runtime level — not deferred to middleware or gateways.
- **Reliable tool calling is the #1 inference priority for agentic offerings.** PM/Eng stated: "providing reliable tool call parser is #1 priority for inference part of agentic offerings." The vLLM runtime team is "doubling down on reliable tool calling as a trusted foundation for 3.5."

## Desired Outcome

Same tool-call quality and parsing behavior whether the user hits `/v1/chat/completions` or `/v1/responses`:

1. All context types correctly parse tool calls using the same ToolParser plugins as Chat Completions
2. Streaming emits correct event types (`ResponseFunctionCallArgumentsDeltaEvent`) for tool call argument deltas
3. Multi-turn tool calling works — tool results as input produce valid next-turn responses (no crashes)
4. Parallel tool calls are correctly parsed and returned as separate `function_call` output items
5. A model+prompt that produces a correct tool call via Chat Completions produces an equivalent correct tool call via Responses API
6. No env var required — tool parsing works by default for all models with a configured tool parser

## Dependencies

- **ToolParser plugins:** Responses API must use the same parser instances as Chat Completions. No separate parsing logic.
- **Validated defaults RFE:** Auto-detection of the correct parser ensures the right parser is used regardless of API.
- **Structured output enforcement RFE:** Grammar enforcement for `tool_choice="auto"` should apply equally to both APIs.
- **Test matrix RFE:** BFCL eval already supports `BFCL_API_TYPE=responses` — use this to measure parity.
- **openresponses spec (RFC #33381):** Responses API should align with the openresponses spec for tool calling event types and protocol.

## Out of Scope

- Responses API state management features (conversation storage, `previous_response_id` persistence) — this RFE addresses tool call parsing parity only
- Anthropic Messages API or other non-OpenAI API compatibility
- HarmonyContext-specific bug fixes (separate from the parity gap)

## Acceptance Criteria

1. For each model in the validated defaults list (GPT-OSS-120B, Nemotron3, Mistral Large): a tool call that parses correctly via Chat Completions also parses correctly via Responses API
2. Streaming tool calls via Responses API emit `ResponseFunctionCallArgumentsDeltaEvent`, not `ResponseTextDeltaEvent`
3. Multi-turn: sending a tool result back to Responses API produces a valid next-turn response (no crashes, no `NoneType` errors)
4. Parallel tool calls: multiple tool calls in one response are returned as separate `function_call` output items
5. No `VLLM_USE_EXPERIMENTAL_PARSER_CONTEXT` env var required — tool parsing works by default for all models with a configured tool parser
6. BFCL scores for Responses API match Chat Completions scores within tolerance

## References

- Streaming parity bugs: #36435, #29725
- Output structure bugs: #37167
- Multi-turn gaps: #33089, #33017
- Feature gaps: #27263, #23222
- ParsableContext CI: #34459
- openresponses spec: RFC #33381
- BFCL eval (supports responses API): PR #36560

## Strategy (AI Generated by Agentic SDLC Pipeline)
<!-- DO NOT manually modify this section. It is generated and maintained by the pipeline. -->
<!-- Use the Staff Engineer Input section below to provide corrections or guidance. -->

**Components**: vLLM Responses API (`vllm/entrypoints/openai/serving_responses.py`), Context Types (SimpleContext, ParsableContext, HarmonyContext), vLLM Streaming Pipeline

### Technical Approach

The RFE identifies a structural problem: the Responses API dispatches through three context types with different levels of tool calling support, while Chat Completions has a single path that always uses ToolParser. The RFE comment from [name removed] provides code-level analysis of the context selection logic in `serving.py` and three solution directions. The recommended approach is **Option A: Graduate ParsableContext to default** for non-Harmony models when a tool parser is configured.

**Primary approach — Graduate ParsableContext to default:**

`ParsableContext` already integrates `ToolParser` and `ReasoningParser` — the same plugin infrastructure used by Chat Completions. The change is to make `ParsableContext` the default context for non-Harmony models when a tool parser is configured, replacing `SimpleContext`. This requires:

1. **Remove the experimental gate:** Delete the `VLLM_USE_EXPERIMENTAL_PARSER_CONTEXT` env var check. `ParsableContext` becomes the default path when a tool parser is configured.

2. **Fix ParsableContext bugs:** Address known CI failures (#34459) and streaming issues before graduation. Specifically:
   - Streaming must emit `ResponseFunctionCallArgumentsDeltaEvent` instead of `ResponseTextDeltaEvent` for tool call argument deltas
   - Multi-turn tool calling must work — tool results as input produce valid next-turn responses (no `NoneType` crashes, #33017)
   - Tool call + text combination must produce separate output items (not incorrectly merged, #37167)
   - Parallel tool calls must produce separate `function_call` output items

3. **Validate parity:** For each model in the validated defaults list, run the same prompts through both Chat Completions and Responses API, comparing tool call output. BFCL eval already supports `BFCL_API_TYPE=responses` (PR #36560) — use this for quantitative parity measurement.

**Context type simplification:**

After ParsableContext graduation, the context selection logic simplifies to:

```
if self.use_harmony:
    context = HarmonyContext(...)       # GPT-OSS models
else:
    context = ParsableContext(...)      # All other models (was SimpleContext)
```

`SimpleContext` is retained only as a fallback for cases where no tool parser is configured (pure text generation), which preserves backwards compatibility for non-tool-calling use cases.

**Streaming parity:**

The streaming path is the most critical parity gap. The Responses API streaming pipeline must map tool call parsing events to the correct SSE event types:
- Tool call argument tokens map to `ResponseFunctionCallArgumentsDeltaEvent` (not `ResponseTextDeltaEvent`)
- Tool call completion maps to `ResponseFunctionCallArgumentsDoneEvent`
- Mixed text + tool call responses produce both `ResponseTextDeltaEvent` and `ResponseFunctionCallArgumentsDeltaEvent` as appropriate

**HarmonyContext alignment:**

HarmonyContext (GPT-OSS models) has its own parity bugs (#24637, #32587, #30222). These are separate from the SimpleContext-to-ParsableContext graduation but should be tracked and fixed in parallel. The long-term direction may be to unify HarmonyContext into ParsableContext as well (Option B from the RFE), but that is a larger change suitable for a follow-on effort.

### Affected Components

| Component | Change | Owner Team |
|-----------|--------|------------|
| `serving_responses.py` (context selection) | Graduate ParsableContext to default; remove experimental env var gate | InferenceRuntime |
| ParsableContext | Fix streaming event types, multi-turn crashes, parallel tool call handling | InferenceRuntime |
| SimpleContext | Retained as fallback for non-tool-calling cases only | InferenceRuntime |
| Responses API Streaming Pipeline | Correct SSE event type mapping for tool call deltas | InferenceRuntime |
| HarmonyContext | Fix existing parity bugs (#24637, #32587, #30222) in parallel | InferenceRuntime |

### Impacted Teams

| Team | Components Owned | Involvement |
|------|-----------------|-------------|
| InferenceRuntime (vLLM) | Responses API, context types, streaming pipeline | Implement ParsableContext graduation, fix bugs |
| Agentic / MCP team | LlamaStack Responses API integration | Primary consumer; validate agentic workflows through Responses API |
| GuideLLM team | Benchmarking infrastructure | Unblocked to benchmark agentic scenarios via Responses API |
| Model Validation | BFCL evals | Run Responses API BFCL evals to quantify parity |

### High Level Requirements

- [P0] All non-Harmony models parse tool calls via Responses API using the same ToolParser plugins as Chat Completions — no env var required
- [P0] Streaming emits correct event types (`ResponseFunctionCallArgumentsDeltaEvent`) for tool call argument deltas
- [P0] Multi-turn tool calling works — tool results as input produce valid next-turn responses (no crashes)
- [P0] A model+prompt that produces a correct tool call via Chat Completions produces an equivalent correct tool call via Responses API
- [P1] Parallel tool calls are correctly parsed and returned as separate `function_call` output items
- [P1] BFCL scores for Responses API match Chat Completions scores within tolerance
- [P2] HarmonyContext-specific parity bugs fixed (#24637, #32587, #30222)

### Dependencies

| Dependency | Type | Status | Impact if Blocked |
|------------|------|--------|-------------------|
| ParsableContext bug fixes (#34459) | Internal | Open | Must fix before graduation — broken CI blocks merge |
| Validated defaults RFE ([internal reference]) | Internal | In progress | Auto-detection of correct parser ensures right parser used in Responses API |
| Structured output enforcement RFE ([internal reference]) | Internal | In progress | Grammar enforcement must apply equally to Responses API path |
| Test matrix RFE ([internal reference]) | Internal | In progress | BFCL eval with `BFCL_API_TYPE=responses` measures parity |
| openresponses spec (RFC #33381) | External (upstream) | Active | Responses API should align with openresponses spec for tool calling event types |
| BFCL eval (PR #36560) | External (upstream) | Merged | Supports `BFCL_API_TYPE=responses` for parity measurement |

### Non-Functional Requirements

- **Performance**: ParsableContext tool call processing must not add measurable latency compared to SimpleContext's text passthrough (SimpleContext does no processing; ParsableContext adds parsing, which is the cost of correctness).
- **Backwards Compatibility**: Applications using the Responses API that do not provide tools see no behavior change (SimpleContext fallback for non-tool cases). Applications that were receiving raw tool-call tokens as text will now receive structured `function_call` output items — this is a correctness improvement, not a breaking change.

### Out-of-Scope

- Responses API state management features (conversation storage, `previous_response_id` persistence) — this RFE addresses tool call parsing parity only
- Anthropic Messages API or other non-OpenAI API compatibility
- Unifying HarmonyContext into ParsableContext (future effort)
- Responses API features beyond tool calling (e.g., file search, code interpreter)

### Acceptance Criteria (Proposed — requires PM/Engineering validation)

- Given a model in the validated defaults list (GPT-OSS-120B, Nemotron3, Mistral Large) with a configured tool parser, when the same tool-calling prompt is sent via Chat Completions and Responses API, then both produce equivalent structured tool call output, measured by field-level comparison of tool call name, arguments, and structure.
- Given streaming enabled, when a tool call is generated via Responses API, then the stream emits `ResponseFunctionCallArgumentsDeltaEvent` events (not `ResponseTextDeltaEvent`), measured by SSE event type inspection.
- Given a multi-turn conversation with tool results, when tool results are sent back via Responses API input, then the model produces a valid next-turn response without crashes, measured by HTTP 200 response with valid content (no `NoneType` errors in server logs).
- Given a prompt that triggers parallel tool calls, when sent via Responses API, then each tool call is returned as a separate `function_call` output item, measured by output item count matching the number of tool calls.
- No `VLLM_USE_EXPERIMENTAL_PARSER_CONTEXT` env var is required for tool parsing to work via Responses API, measured by default configuration test.
- BFCL scores for Responses API (`BFCL_API_TYPE=responses`) are within 5% of Chat Completions scores (`BFCL_API_TYPE=chat_completions`) for each model, measured by BFCL eval comparison.

### Effort Estimate

**M (Medium)** — The core change (graduating ParsableContext to default) is architecturally straightforward — the infrastructure exists behind an env var gate. The complexity is in fixing the bugs that kept it experimental: streaming event types, multi-turn crashes, parallel tool call handling, and mixed text+tool output. Each bug fix is scoped and testable. The BFCL eval infrastructure exists and supports Responses API. Estimated 3-5 sprints, single team. HarmonyContext bug fixes can proceed in parallel and do not block the main graduation.

### Risks

| Risk | Impact | Mitigation |
|------|--------|------------|
| ParsableContext has undiscovered bugs beyond known issues | Graduation introduces regressions for non-tool-calling Responses API use cases | Test ParsableContext in non-tool-calling mode to ensure SimpleContext-equivalent behavior; retain SimpleContext as fallback for no-tool-parser configurations |
| Streaming event type fix breaks existing consumers that parse `ResponseTextDeltaEvent` for tool calls | Applications that worked around the bug by parsing text events break when events change | This is a correctness fix — document the change in release notes; the old behavior was incorrect per the OpenAI API spec |
| openresponses spec (RFC #33381) changes tool calling event types | Implementation must change to match spec | Monitor RFC progress; implement against current openresponses spec and update if spec changes |
| HarmonyContext bugs are more complex than expected | GPT-OSS tool calling regressions | HarmonyContext fixes are separate from ParsableContext graduation; can ship graduation first and fix HarmonyContext in a follow-up |

### Assumptions

- ParsableContext is architecturally sound and its experimental status is due to bugs, not fundamental design flaws — needs validation by reviewing ParsableContext code
- The BFCL eval `BFCL_API_TYPE=responses` flag works correctly for non-GPT-OSS models — needs validation
- Graduating ParsableContext does not require changes to HarmonyContext (GPT-OSS models continue to use HarmonyContext) — confirmed by code structure
- The openresponses spec (RFC #33381) will stabilize before RHOAI 3.5 GA — unknown

### Open Questions

| Question | Why It Matters | Owner |
|----------|---------------|-------|
| What are the specific ParsableContext CI failures (#34459)? Are they fixable or architectural? | Determines if graduation is feasible or if a larger refactor is needed | InferenceRuntime |
| Should HarmonyContext eventually be unified with ParsableContext? | Long-term architecture question; affects whether GPT-OSS path diverges permanently | InferenceRuntime |
| What is the openresponses spec (RFC #33381) timeline for stabilization? | Affects whether tool calling event types might change post-implementation | InferenceRuntime / openresponses community |
| Does the GuideLLM team need any specific API behavior beyond standard tool calling for benchmarking? | May surface additional parity requirements | GuideLLM team |

### Supporting Documentation

- Source RFE: RHAIRFE-9009
- Streaming parity bugs: https://github.com/vllm-project/vllm/issues/36435, https://github.com/vllm-project/vllm/issues/29725
- Output structure bugs: https://github.com/vllm-project/vllm/issues/37167
- Multi-turn gaps: https://github.com/vllm-project/vllm/issues/33089, https://github.com/vllm-project/vllm/issues/33017
- ParsableContext CI: https://github.com/vllm-project/vllm/issues/34459
- openresponses spec: https://github.com/vllm-project/vllm/issues/33381
- BFCL eval (supports responses API): https://github.com/vllm-project/vllm/pull/36560
- Architecture context: _Not available — no architecture context fetched_
- Design doc: _To be created_
- ADR: _To be created if needed_

### Prerequisites & Process Gates

| Prerequisite | Status | Notes |
|-------------|--------|-------|
| Architecture Review | _Pending human review_ | ParsableContext graduation design |
| ODH/RHOAI Build Onboarding | _Pending human review_ | |
| Licence Validation | _Pending human review_ | |
| Accelerator/Package Support | _Pending human review_ | N/A |
| Documentation Support | _Pending human review_ | Responses API tool calling docs |
| UXD Support | _Pending human review_ | N/A |
| Performance Team Support | _Pending human review_ | N/A |

## Staff Engineer Input
<!-- HIGH-PRIORITY: Content here is used as primary guidance during strategy refinement. -->
<!-- Add technical corrections, architectural direction, component preferences, or domain expertise. -->
<!-- This input takes priority over architecture context and removed-context when they conflict. -->
<!-- After review: address findings below, then remove the needs_attention label from Jira. -->
