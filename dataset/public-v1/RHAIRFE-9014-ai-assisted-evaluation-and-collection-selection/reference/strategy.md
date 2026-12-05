---
strat_id: RHAISTRAT-9014
title: AI-Assisted Evaluation and Collection Selection via EvalHub Agent Skills
source_rfe: RHAIRFE-9014
jira_key: RHAISTRAT-9014
priority: Major
status: Draft
workflow: null
---
## Business Need (from RFE)

# AI-Assisted Evaluation and Collection Selection via EvalHub Agent Skills

**Target Milestone**: 3.5 EA1 **Extends**: [internal reference] (Agent Skills for Eval-Hub) **Parent Outcome**: TBD — [Outcome] AI-Assisted Evaluation Guidance and Interpretation for EvalHub

---

## Background

EvalHub provides curated Evaluation Collections and a growing library of evaluation tasks that answer the question "what should I measure?" for specific verticals and use cases ([internal reference]). However, selecting the right collection or task still requires evaluation domain expertise: practitioners must know which collections exist, understand how they differ, and judge which fits their deployment context.

[internal reference] establishes the EvalHub agent skill interface — an AI-assisted layer accessible. This RFE extends that skill with the capability to guide evaluation selection: a practitioner describes their use case, deployment context, or quality concern, and the agent recommends specific evaluation tasks and Evaluation Collections available in their EvalHub instance, with justification for each recommendation.

---

## Problem Statement

Practitioners deploying AI systems on OpenShift AI face a recurring decision with no reliable guidance: which evaluations should I run for this use case? The consequences of making the wrong choice in either direction are significant:

- **Under-evaluation**: Running too few or mismatched evaluations creates false confidence. A team deploying a healthcare RAG pipeline that runs only generic accuracy benchmarks misses faithfulness, PII leakage, and domain-specific quality failures entirely.
- **Over-evaluation**: Running every available evaluation without guidance wastes compute and produces results too voluminous to act on — an evaluation debt problem, not a solution.
- **Reinvention cost**: Every team answers "what should I measure?" independently, without access to the institutional knowledge encoded in EvalHub's Evaluation Collections.

The EvalHub agent skill ([internal reference]) provides the interface through which AI-assisted guidance can be delivered at the moment a practitioner is making evaluation decisions — before a run is submitted, not after results are already confusing.

---

## Requirements

**R1 — Natural language evaluation selection** The EvalHub agent skill must accept a natural language description of the user's AI system, use case, or quality concern and return a ranked list of recommended evaluation tasks and Evaluation Collections available in the user's EvalHub instance.

**R2 — Grounded recommendations** All recommendations must reference only evaluation tasks and Evaluation Collections that exist in the user's deployed EvalHub instance. The agent must not recommend unavailable collections, fabricate task names, or suggest evaluation frameworks not supported by the connected EvalHub server.

**R3 — Recommendation justification** Each recommended task or collection must be accompanied by a plain-language justification explaining why it is relevant to the user's stated context — including which failure modes or quality dimensions it covers and what it will not cover.

**R4 — Scope disambiguation** When the user's description is ambiguous between multiple relevant collections or tasks, the agent must ask a targeted clarifying question rather than returning an unranked list of all possible matches.

**R5 — CLI and API interface** The evaluation selection capability must be accessible via both the EvalHub CLI (for terminal-based EDD workflows) and the EvalHub API interface, consistent with the interface pattern established by [internal reference].

**R6 — Output usable as run input** The agent's recommendation output must include a form that can be directly used to initiate an EvalHub evaluation run — e.g., the collection identifier or task name in the format accepted by the EvalHub API and CLI — so practitioners can act on recommendations without a manual lookup step.

---

## Success Criteria

- [ ] A practitioner can describe their use case to the EvalHub agent skill in natural language and receive a ranked list of recommended evaluation tasks and Evaluation Collections with justification for each.
- [ ] All recommendations reference only collections and tasks available in the connected EvalHub instance — verified by querying the EvalHub Server API, not static knowledge.
- [ ] The agent asks a clarifying question when the stated context is ambiguous between multiple relevant collections rather than returning an unranked full list.
- [ ] Recommendations include the EvalHub collection ID or task name in a format directly usable as input to an EvalHub evaluation run command.
- [ ] The capability is accessible via both the EvalHub CLI and API interface.
- [ ] The capability is documented with examples covering at minimum: RAG pipeline evaluation, agentic system evaluation, and safety/red-teaming evaluation scenarios.

---

## Scope

### In Scope

- Natural language intake and ranked recommendation of evaluation tasks and collections
- Grounded recommendations via EvalHub Server API query (live instance awareness)
- Recommendation justification with failure mode and quality dimension coverage summary
- Clarifying question behavior for ambiguous requests
- CLI and API interface delivery
- Output format usable as direct EvalHub run input

### Out of Scope

- Automated run submission based on recommendations — user confirms and submits the run
- Recommendations for evaluation frameworks not integrated in EvalHub Contrib
- Custom scorer or task authoring guidance — separate capability
- Interpretation of results — covered in a separate RFE

### Future / Follow-on

- Proactive recommendation: agent monitors evaluation results over time and suggests new collections when drift or new failure patterns are detected
- Recommendation personalization based on team's historical evaluation patterns

## Strategy (AI Generated by Agentic SDLC Pipeline)
<!-- DO NOT manually modify this section. It is generated and maintained by the pipeline. -->
<!-- Use the Staff Engineer Input section below to provide corrections or guidance. -->
<!-- To be filled by /strategy-refine -->

## Staff Engineer Input

<!-- HIGH-PRIORITY: Content here is used as primary guidance during strategy refinement. -->

<!-- Add technical corrections, architectural direction, component preferences, or domain expertise. -->

<!-- Write it using declarative, cumulative form; policy and statement that shall always be valid in any iteration of the STRAT Refinement -->

<!-- This input takes priority over architecture context and removed-context when they conflict. -->

<!-- After review: address findings below, then remove the needs_attention label from Jira. -->
