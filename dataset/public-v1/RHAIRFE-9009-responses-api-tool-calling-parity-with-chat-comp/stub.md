---
strat_id: STRAT-9009
title: Responses API Tool Calling Parity with Chat Completions
source_rfe: RHAIRFE-9009
jira_key: null
priority: Major
status: Draft
workflow: null
latest_diff: null
---
## Business Need (from RFE)
# RHAIRFE-9009: Responses API Tool Calling Parity with Chat Completions

**Priority:** Major
**Status:** Approved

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
<!-- Use the Staff Engineer / SME Input section below to provide corrections or guidance. -->
<!-- To be filled by /strategy-refine -->

## Staff Engineer / SME Input

*Add technical corrections, architectural direction, component preferences, or domain expertise below. Write in declarative, cumulative form — statements that remain valid across refinement iterations. This input takes priority over architecture context when they conflict. After review: address findings, then remove the needs-attention label from Jira.*
