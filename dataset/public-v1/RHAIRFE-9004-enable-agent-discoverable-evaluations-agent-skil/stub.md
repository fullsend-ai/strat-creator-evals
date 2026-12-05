---
strat_id: STRAT-9004
title: Enable Agent-Discoverable Evaluations (Agent Skills) for Eval-Hub
source_rfe: RHAIRFE-9004
jira_key: null
priority: Major
status: Draft
workflow: null
latest_diff: null
---
## Business Need (from RFE)
# RHAIRFE-9004: Enable Agent-Discoverable Evaluations (Agent Skills) for Eval-Hub

**Priority:** Major
**Status:** Approved

## Description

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
<!-- Use the Staff Engineer / SME Input section below to provide corrections or guidance. -->
<!-- To be filled by /strategy-refine -->

## Staff Engineer / SME Input

*Add technical corrections, architectural direction, component preferences, or domain expertise below. Write in declarative, cumulative form — statements that remain valid across refinement iterations. This input takes priority over architecture context when they conflict. After review: address findings, then remove the needs-attention label from Jira.*
