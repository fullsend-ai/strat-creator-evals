---
strat_id: RHAISTRAT-9004
title: Enable Agent-Discoverable Evaluations (Agent Skills) for Eval-Hub
source_rfe: RHAIRFE-9004
jira_key: RHAISTRAT-9004
priority: Major
status: Refined
---
## Business Need (from RFE)
## Purpose:

Enable developers to discover and run eval-hub evaluations directly from AI coding agents without requiring explicit API knowledge

## Feature Overview

Developers using AI coding agents for rapid prototyping and iterative development currently cannot discover or invoke eval-hub evaluations from within their agent-assisted workflow. This forces context-switching between the coding environment and evaluation tooling, and requires detailed knowledge of the eval-hub REST API. As a result, evaluation is often deferred or skipped entirely during development, leading to AI systems that lack measurable quality assurance.

This RFE requests that eval-hub evaluation capabilities become discoverable and executable by AI coding agents (such as Claude Code, GitHub Copilot, Codex, and others) during development sessions. When a developer is working with an AI agent, the agent should be able to:

- Discover available evaluation frameworks and collections
- Execute evaluations and retrieve results inline during development
- Provide context-aware suggestions for relevant evaluation approaches based on what the developer is building
- Guide developers through evaluation-driven development (EDD) workflows without requiring detailed API knowledge

This would make evaluation as natural and accessible as testing in traditional TDD, lowering the barrier to adopting systematic evaluation practices.

## Goals

- **Seamless Discovery**: AI coding agents can automatically discover eval-hub evaluation capabilities without requiring developers to read API documentation
- **EDD Workflow Support**: Developers can follow the evaluation-driven development cycle (Define Criteria, Measure Scores, Iterate) naturally within their coding environment via agent interaction
- **Cross-Platform Reach**: The solution should target broad compatibility with popular AI coding agents; engineering should determine the best approach to maximize agent platform coverage
- **Reduce Friction**: Lower the barrier to adopting evaluation practices by making evaluations as easy to trigger as writing a prompt

## Requirements

### 1: Agent-Discoverable Evaluation Capabilities

**Requirement**: Eval-hub evaluation capabilities are discoverable by AI coding agents without requiring developers to know the API surface **Acceptance Criteria**:

- Agents can discover available evaluation frameworks, collections, and capabilities through a standard discovery mechanism
- Discovery metadata provides concise, agent-readable descriptions of what each capability does
- Capabilities are organized by function: evaluation frameworks, collections, custom evaluations, results analysis
- Engineering should evaluate available discovery standards and mechanisms (e.g., Agent Skills/agentskills.io, native MCP tools, OpenAPI-based discovery, IDE extensions) and select the approach that best balances platform coverage, maintainability, and developer experience

### 2: Core Evaluation Execution via Agents

**Requirement**: Developers can execute eval-hub evaluations and retrieve results through their AI coding agent **Acceptance Criteria**:

- Developers can execute single evaluations with recommended frameworks via agent interaction
- Developers can discover and run evaluation collections by domain or use-case
- Developers can retrieve, compare, and interpret evaluation results inline during development
- Developers can create custom evaluation tasks for specific use cases
- Each capability includes usage guidance and common patterns to help the agent assist effectively

### 3: Future Agent Interface Integration

**Requirement**: The agent discovery layer should be designed to work with eval-hub's planned MCP Server interface when available **Acceptance Criteria**:

- The discovery mechanism can operate over eval-hub's existing REST API initially
- The design accommodates future integration with eval-hub's planned MCP Server interface
- Clear feedback is provided to agents and developers when a backend interface is unavailable
- The solution works whether the agent has direct file system access or API-only access

### 4: Context-Aware Evaluation Recommendations

**Requirement**: Agents can provide intelligent evaluation recommendations based on what the developer is building **Acceptance Criteria**:

- Guidance is available to help agents suggest relevant evaluation frameworks based on development context
- For RAG applications, agents should be guided toward RAGAS-based evaluations
- For safety-critical applications, agents should be guided toward guardrail and toxicity evaluations
- For agentic workflows, agents should be guided toward multi-turn and tool-calling evaluations
- Metric recommendations are available based on detected AI capability type

### 5: EDD Workflow Guidance

**Requirement**: Developers can follow evaluation-driven development workflows through agent-guided interaction **Acceptance Criteria**:

- **Define Criteria**: Agent helps the developer articulate evaluation dimensions (accuracy, relevance, safety, etc.)
- **Measure Scores**: Agent executes baseline evaluation and presents quantitative results (0-100 scores)
- **Iterate**: Agent guides systematic optimization based on evaluation gaps
- EDD progress can be tracked across the development session
- Agent provides data-driven recommendations for prompt/config improvements

### 6: Documentation and Examples

**Requirement**: Comprehensive examples for developers and teams adopting agent-driven evaluation workflows **Acceptance Criteria**:

- Examples for common evaluation scenarios (RAG, agents, safety)
- Templates for creating organization-specific evaluation configurations
- Best practices guide for structuring evaluation workflows in agent-assisted development
- Onboarding guide for users familiar with eval-hub REST API transitioning to agent-based interaction

### Background

### The Challenge

Developers increasingly use AI agents for rapid prototyping and iterative development. In these sessions, developers describe what they want and agents generate code, but evaluation of AI system quality is often an afterthought. This leads to systems that feel adequate in ad-hoc testing but lack measurable quality assurance.

### Evaluation-Driven Development (EDD)

EDD is the AI equivalent of Test-Driven Development (TDD), adapted for AI's probabilistic nature:

1. **Define Evaluation Criteria** before writing prompts
2. **Measure Quality Scores** (0-100, not binary) to establish baselines
3. **Iterate Systematically** based on measurable improvements

Currently, practicing EDD with eval-hub requires:

- Deep knowledge of the eval-hub API
- Manual orchestration of evaluation workflows
- Context switching between coding and evaluation platforms

### Eval-Hub Architecture Context

Eval-hub's existing architecture includes:

- REST API for orchestration
- Planned MCP Server for agentic clients (future work)
- MLflow for experiment tracking
- Support for multiple evaluation frameworks (RAGAS, LightEval, DeepEval, etc.)
- Evaluation Collections for domain-specific use cases

The missing piece is a discovery layer that makes these capabilities accessible to AI coding agents without requiring explicit integration work by each developer. Several approaches exist for providing this discovery layer, including the Agent Skills standard (agentskills.io), native MCP tools, OpenAPI-based discovery, and IDE-specific extensions. Engineering should evaluate these options and determine the best fit.

## Done

- [ ] Eval-hub evaluation capabilities are discoverable by at least one major AI coding agent platform
- [ ] Developers can execute evaluations, run collections, and retrieve results through agent interaction
- [ ] Context-aware evaluation guidance helps agents recommend appropriate frameworks
- [ ] EDD workflow guidance enables developers to follow the Define, Measure, Iterate cycle via agent
- [ ] Documentation includes examples, templates, and best practices for agent-driven evaluation
- [ ] Solution validated with at least 3 real evaluation scenarios (RAG, agents, safety)
- [ ] Future MCP Server integration path is documented and accommodated in the design

## Customer Considerations

### Target Personas

1. **AI Engineers**: Building GenAI applications, want fast evaluation feedback during development
2. **AI Researchers**: Experimenting with prompts/models, need systematic evaluation workflows
3. **DevOps/Platform Teams**: Deploying eval-hub, want to make evaluation accessible to developers
4. **Enterprise Architects**: Standardizing AI development practices across organization

## Strategy (AI Generated by Agentic SDLC Pipeline)
<!-- DO NOT manually modify this section. It is generated and maintained by the pipeline. -->
<!-- Use the Staff Engineer Input section below to provide corrections or guidance. -->

**Components**: EvalHub REST API, eval-hub-sdk, Agent Skills package (agentskills.io), EvalHub documentation, context-aware recommendation engine

### Technical Approach

This strategy makes eval-hub evaluation capabilities discoverable and executable by AI coding agents (Claude Code, GitHub Copilot, Cursor, Codex) without requiring developers to know the eval-hub API surface. The goal is to make evaluation as natural as testing in TDD, enabling evaluation-driven development (EDD) workflows from within the coding environment.

**Discovery Mechanism Selection:** The RFE explicitly leaves the discovery mechanism choice to engineering, listing Agent Skills (agentskills.io), native MCP tools, OpenAPI-based discovery, and IDE extensions as candidates. Based on the removed implementation context from the RFE, Agent Skills is the primary candidate because it provides cross-platform compatibility (works across Claude Code, Copilot, Codex, and other agents that support the standard), requires no server infrastructure, and follows a progressive disclosure pattern (metadata to instructions to detailed resources). However, engineering must evaluate all options and select the approach that maximizes agent platform coverage while remaining maintainable. The architecture assessment (the SME) confirms this evaluation should happen during implementation, and the chosen mechanism must work whether the agent has filesystem access or API-only access.

**Agent Skills Package (from removed RFE implementation context):** If Agent Skills is selected, the implementation follows the agentskills.io specification with SKILL.md files organized by capability:
- `eval-hub-quick-eval`: Execute single evaluations with recommended frameworks
- `eval-hub-collections`: Discover and run evaluation collections by domain/use-case
- `eval-hub-edd-workflow`: Guide users through the complete EDD cycle (Define Criteria, Measure Scores, Iterate)
- `eval-hub-results`: Retrieve, compare, and interpret evaluation results
- `eval-hub-custom`: Create custom evaluation tasks for specific use cases

Each skill includes example usage, parameter guidance, and common patterns to help agents assist effectively.

**Execution Layer:** Regardless of the discovery mechanism chosen, evaluation execution flows through the existing EvalHub REST API using the same authentication as the CLI/SDK (token-based auth). The discovery layer provides parameter guidance and common patterns so agents can construct valid API calls without requiring developers to know the API surface. When the planned MCP Server ([internal reference]) becomes available, the discovery layer can route through it without breaking existing agent integrations.

**Context-Aware Recommendations:** A recommendation engine maps development context to appropriate evaluation frameworks: RAG applications are guided toward RAGAS-based evaluations, safety-critical applications toward guardrail and toxicity evaluations, and agentic workflows toward multi-turn and tool-calling evaluations. This logic can be implemented as static mapping rules in skill metadata initially, with potential for more sophisticated context detection in future iterations.

**EDD Workflow Support:** Structured guidance for the Define Criteria to Measure Scores to Iterate cycle, with session-level progress tracking. Agents help developers articulate evaluation dimensions, execute baseline evaluations with quantitative results (0-100 scores), and guide systematic optimization based on evaluation gaps.

### Affected Components

| Component | Change | Owner Team |
|-----------|--------|------------|
| EvalHub REST API | No changes required; serves as execution backend | TrustyAI (EvalHub) |
| eval-hub-sdk | Ensure SDK client surface covers all operations needed by agent skills | TrustyAI (EvalHub) |
| Agent discovery package | New: create agent-discoverable skill/capability definitions | TrustyAI (EvalHub) |
| Context-aware recommendation engine | New: mapping logic from development context to evaluation frameworks | TrustyAI (EvalHub) |
| Documentation | New: agent-consumable metadata, examples, templates, onboarding guide | TrustyAI (EvalHub) / Docs |

### Impacted Teams

| Team | Components Owned | Involvement |
|------|-----------------|-------------|
| TrustyAI (EvalHub) | EvalHub REST API, eval-hub-sdk, discovery layer | Build discovery package, recommendation engine, validate with agents |
| Documentation | Docs site | Agent-consumable examples, EDD templates, onboarding guide |

### High Level Requirements

- [P0] Agents can discover available evaluation frameworks, collections, and capabilities through a standard discovery mechanism
- [P0] Developers can execute single evaluations with recommended frameworks via agent interaction
- [P0] Developers can discover and run evaluation collections by domain or use-case via agent interaction
- [P0] Developers can retrieve and interpret evaluation results inline during development
- [P1] Context-aware suggestions guide agents to recommend relevant evaluation frameworks based on development context (RAG -> RAGAS, safety -> guardrail/toxicity, agents -> multi-turn)
- [P1] EDD workflow guidance: agents help with Define Criteria, Measure Scores, Iterate cycle
- [P1] Developers can create custom evaluation tasks for specific use cases via agent
- [P1] Design accommodates future MCP Server interface integration
- [P2] EDD session progress tracking across development session
- [P2] Data-driven recommendations for prompt/config improvements based on evaluation gaps

Note: All P0 items are tightly interdependent (discovery without execution is useless, per architecture assessment). Phased delivery across milestones is appropriate at the STRAT level.

### Dependencies

| Dependency | Type | Status | Impact if Blocked |
|------------|------|--------|-------------------|
| EvalHub REST API | Internal | Exists | Execution backend; must remain stable during development |
| eval-hub-sdk[client] | Internal | Exists | Client library for agent skill implementations; may need coverage gaps filled |
| Agent Skills standard (agentskills.io) | External | Exists (if selected) | Specification stability affects implementation; standard is emerging |
| MCP Server for EvalHub ([internal reference]) | Internal | Future work | Not blocking; design must accommodate future integration |
| [internal reference] (CLI Utilities) | Internal | Related | CLI surface defines baseline operations that agent skills extend |
| Token-based authentication in eval-hub | Internal | Exists | Auth mechanism for agent-invoked evaluations |

### Non-Functional Requirements

- **Performance**: Evaluation submission via agent should complete API call in < 5s; long-running evaluations tracked asynchronously with status polling
- **Security**: Agent-invoked evaluations use the same token-based authentication as CLI/SDK; no credential exposure in skill metadata or agent-visible configuration
- **Backwards Compatibility**: Existing REST API and CLI/SDK workflows are unchanged; agent discovery is additive

### Out-of-Scope

- MCP Server implementation (covered by [internal reference])
- Changes to EvalHub REST API endpoints or behavior
- IDE-specific plugin/extension development (agent skills are IDE-agnostic)
- Automated evaluation in CI/CD pipelines (CLI is more appropriate)
- Real-time model monitoring or continuous evaluation
- GA graduation of EvalHub ([internal reference])

### Acceptance Criteria (Proposed -- requires PM/Engineering validation)

- Given an AI coding agent (e.g., Claude Code) with eval-hub skills configured, when the developer asks "what evaluations can I run?", then the agent lists available evaluation frameworks and collections with descriptions, measured by agent successfully discovering and presenting capabilities from the skill metadata.

- Given a developer building a RAG application, when they ask their agent to "evaluate my RAG pipeline", then the agent recommends RAGAS-based evaluations and executes them against the EvalHub REST API, measured by evaluation results returned to the agent session.

- Given a developer who has run an evaluation, when they ask the agent to "show my last evaluation results", then the agent retrieves and presents structured results (scores, metrics, pass/fail) inline, measured by results matching the MLflow experiment data.

- Given a developer following EDD, when they ask the agent to "help me define evaluation criteria for my chatbot", then the agent provides structured guidance on evaluation dimensions (accuracy, relevance, safety) and creates a baseline evaluation task, measured by evaluation task successfully submitted to EvalHub.

- Solution validated with at least 3 real evaluation scenarios (RAG, agents, safety), measured by end-to-end completion of discover, execute, and review-results for each scenario.

- Discovery mechanism works with at least one major AI coding agent platform, measured by successful integration test.

- Given the planned MCP Server is unavailable, when the agent executes evaluations, then they complete successfully via the REST API, measured by evaluation results returned without MCP Server dependency.

### Effort Estimate

**M (3-5 sprints)**. Justification: The EvalHub REST API and SDK already exist; the primary work is creating the discovery layer and packaging it for agent consumption. If Agent Skills is chosen, the implementation is primarily documentation and structured metadata files (SKILL.md) with no server-side infrastructure required. The context-aware recommendation engine adds moderate complexity. The bounded scope (no MCP Server, no API changes) and single-team ownership (TrustyAI) keep this tractable. Validation across multiple agent platforms adds testing effort.

### Risks

| Risk | Impact | Mitigation |
|------|--------|------------|
| Agent Skills standard (agentskills.io) adoption is limited or standard evolves incompatibly | Investment in a standard that agents don't widely support | Evaluate agent platform coverage during mechanism selection; choose the mechanism with broadest current support; design for portability across mechanisms |
| eval-hub-sdk coverage gaps block certain agent skill operations | Some skills are non-functional without SDK enhancements | Audit SDK coverage against planned skills in sprint 0; add missing operations to SDK backlog |
| Context-aware recommendations produce poor matches | Agents suggest wrong evaluation frameworks, eroding trust | Start with conservative static mapping rules; validate with domain experts; add feedback mechanism for refinement |
| Agent authentication UX is confusing for local invocations | Developers abandon evaluation workflow due to auth friction | Use existing token-based auth from CLI/SDK; document token setup in skill onboarding guide; consider environment variable auto-detection |
| Scope creep from 6 interdependent requirements | Feature takes longer than M estimate | Phase delivery: P0 (discovery + execution + results) in first milestone, P1 (context-aware + EDD) in second; defer P2 |

### Assumptions

- At least one major AI coding agent platform supports the chosen discovery mechanism -- **needs validation** (during mechanism selection)
- EvalHub REST API is stable and will not undergo breaking changes during development -- **needs validation**
- Token-based authentication from CLI/SDK works for agent-invoked operations without modification -- **confirmed** (per architecture assessment)
- Agent Skills specification (if chosen) is sufficiently mature for production use -- **needs validation**
- Developers are willing to configure agent skills as part of their development environment setup -- **unknown**

### Open Questions

| Question | Why It Matters | Owner |
|----------|---------------|-------|
| Which discovery mechanism should engineering select? | Determines implementation approach, agent coverage, and maintenance burden | TrustyAI Engineering |
| What is the current eval-hub-sdk[client] coverage vs. agent skill needs? | Gaps require SDK work before skills are functional | TrustyAI Engineering |
| How should session-level EDD progress be persisted across agent interactions? | Stateless agents may lose EDD context between invocations | TrustyAI Engineering |
| What metrics define success for "agent platform coverage"? | Need to know whether 1 platform is sufficient for TP or if multiple are required | Product Management |
| How does this feature coordinate with the MCP Server work ([internal reference])? | Overlapping scope needs clear boundary: discovery (this STRAT) vs. protocol ([internal reference]) | Product Management / TrustyAI |

### Supporting Documentation

- Source RFE: RHAIRFE-9004
- Related: [internal reference] (MCP Server for Eval-Hub)
- Related: [internal reference] (CLI Utilities)
- Related: [internal reference] (GA graduation)
- Agent Skills standard: https://agentskills.io
- Architecture context: _Not available -- no architecture-context directory found_
- Design doc: _To be created_
- ADR: _To be created -- discovery mechanism selection_

### Prerequisites & Process Gates

| Prerequisite | Status | Notes |
|-------------|--------|-------|
| Architecture Review | _Pending human review_ | Discovery mechanism selection needs review |
| ODH/RHOAI Build Onboarding | _Pending human review_ | |
| Licence Validation | _Pending human review_ | |
| Accelerator/Package Support | _Pending human review_ | |
| Documentation Support | _Pending human review_ | Agent-consumable docs are a core deliverable |
| UXD Support | _Pending human review_ | |
| Performance Team Support | _Pending human review_ | |

## Staff Engineer Input
<!-- HIGH-PRIORITY: Content here is used as primary guidance during strategy refinement. -->
<!-- Add technical corrections, architectural direction, component preferences, or domain expertise. -->
<!-- This input takes priority over architecture context and removed-context when they conflict. -->
<!-- After review: address findings below, then remove the needs_attention label from Jira. -->
