---
strat_id: STRAT-9005
title: MCP Server for Eval-Hub
source_rfe: RHAIRFE-9005
jira_key: null
priority: Major
status: Draft
workflow: null
latest_diff: null
---
## Business Need (from RFE)
# RHAIRFE-9005: MCP Server for Eval-Hub

**Priority:** Major
**Status:** Approved

## Description

AIM: Enable Evaluation-Driven Development from Code Assistants

## Feature Overview

An MCP (Model Context Protocol) server implementation for Eval-Hub that enables AI code assistants and agents to discover, orchestrate, and execute evaluations directly from the development environment. This creates a seamless bridge between coding workflows and evaluation practices, making it natural for developers to adopt evaluation-driven development (EDD) patterns without leaving their IDE or code assistant.

**Value Proposition**: Developers using AI code assistants (Claude Code, GitHub Copilot, Cursor, etc.) can run evaluations, compare results, and iterate on their AI applications through natural language conversations, reducing friction in adopting systematic evaluation practices.

## Goals

- **Zero-Context Evaluation**: Code assistants can discover and execute evaluations without requiring developers to read API documentation or write integration code
- **Conversational EDD Workflow**: Enable natural language commands like "run RAGAS on my RAG pipeline" or "compare the last three evaluation runs" to work seamlessly
- **Framework Agnostic**: Support evaluations across multiple frameworks (RAGAS, LightEval, DeepEval, LM-Eval-Harness, etc.) through a unified interface
- **Results Integration**: Make evaluation results immediately accessible for analysis, comparison, and decision-making within the coding context

## Requirements

### 1. Core MCP Server Implementation

**Requirement**: Implement MCP server exposing eval-hub capabilities through the Model Context Protocol standard

**Acceptance Criteria**:

- MCP server implements the standard protocol (tools/resources/prompts)
- Server connects to eval-hub REST API backend or eval-hub-sdk
- Use the eval-hub existing authentication and connection management capabilities transparently
- Server provides proper error handling with actionable messages
- Server supports both local and remote eval-hub deployments

### 2. Evaluation Orchestration Tools

**Requirement**: Expose eval-hub evaluation capabilities as MCP tools for agent consumption

**Acceptance Criteria**:

- User can use the MCP server to manage evaluation runs of evaluation tasks and collections (start/cancel/status)
- Each tool includes clear descriptions, parameter schemas, and usage examples

### 3. Results Access and Analysis

**Requirement**: Provide MCP tools for retrieving and analyzing evaluation results

**Acceptance Criteria**:

- The user can retrieve results from any previous evaluation run (e.g. retrieve experiment results or URI to experiments results)
- User can list available results (e.g. list of experiments)
- Results returned in a structured format suitable for agent interpretation
- Support for filtering and aggregation of results data

### 4. (future) EDD Workflow Support

**Requirement**: Enable agents to guide developers through evaluation-driven development cycles

**Acceptance Criteria**:

- Resource: `edd_guide` - Provides structured guidance on EDD workflow (Define→Measure→Iterate)
- List evaluations based on context (RAG, agents, safety, etc.) (e.g., using labels to filter the available evaluation tasks)

### 5. Configuration and Discovery

**Requirement**: Allow flexible configuration and capability discovery

**Acceptance Criteria**:

- Support configuration via environment variables and config files
- Expose server capabilities through MCP metadata
- Provide health check and version information
- Support different deployment modes (local, cluster, cloud)

## Background

The Eval-Hub architecture already includes a REST API for evaluation orchestration and plans for an MCP server interface (marked as future work in architecture diagrams). This feature implements that planned MCP server, complementing the Agent Skills work ([internal reference]) which focuses on discovery and packaging.

## Done

- [ ] MCP server implementation complete with standard protocol compliance
- [ ] Core evaluation orchestration tools implemented and tested
- [ ] Results access and analysis tools functional
- [ ] EDD workflow resources and tools available
- [ ] Configuration system supports multiple deployment scenarios
- [ ] Documentation includes MCP server setup, tool reference, and usage examples
- [ ] Integration tested with at least 2 MCP-compatible code assistants (e.g., Claude Code, Cursor)
- [ ] (docs) Example workflows documented for common scenarios (RAG evaluation, agent testing, safety checks)

### Target Personas

1. **AI Application Developers**: Building RAG systems, agents, or AI workflows; want fast evaluation feedback during iteration
2. **AI Researchers/Experimenters**: Testing prompts, models, and configurations; need systematic comparison across runs
3. **Code-First Engineers**: Prefer CLI and code-driven workflows; skeptical of heavyweight tools or manual processes
4. **Platform/DevOps Teams**: Deploying eval-hub; want simple integration points for development tools

### Adoption Considerations

- **Learning Curve**: MCP server should "just work" with minimal configuration; agents handle complexity
- **Performance Expectations**: Evaluation submission should be fast (<5s); long-running evaluations tracked asynchronously
- **Failure Modes**: Clear error messages when eval-hub backend unavailable or evaluations fail

### Integration Patterns

- **Local Development**: MCP server connects to local eval-hub instance or remote cluster
- **CI/CD Integration**: Can be invoked programmatically from CI pipelines (though CLI might be more appropriate)

## Strategy (AI Generated by Agentic SDLC Pipeline)
<!-- DO NOT manually modify this section. It is generated and maintained by the pipeline. -->
<!-- Use the Staff Engineer / SME Input section below to provide corrections or guidance. -->
<!-- To be filled by /strategy-refine -->

## Staff Engineer / SME Input

*Add technical corrections, architectural direction, component preferences, or domain expertise below. Write in declarative, cumulative form — statements that remain valid across refinement iterations. This input takes priority over architecture context when they conflict. After review: address findings, then remove the needs-attention label from Jira.*
