---
strat_id: STRAT-9005
title: MCP Server for Eval-Hub
source_rfe: RHAIRFE-9005
jira_key: null
priority: Major
status: Refined
---
## Business Need (from RFE)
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
<!-- Use the Staff Engineer Input section below to provide corrections or guidance. -->

**Components**: eval-hub-mcp-server (new), eval-hub-sdk[client], modelcontextprotocol/python-sdk, EvalHub REST API, MLflow

### Technical Approach

This strategy implements an MCP (Model Context Protocol) server for EvalHub that enables AI code assistants to discover, orchestrate, and execute evaluations directly from development environments. The approach follows the architecture assessment from [name removed]: wrap `eval-hub-sdk[client]` and expose its capabilities through an MCP Server with sensible mapping to MCP-Resources, MCP-Tools, and MCP-Prompts.

**Architecture:** The MCP server is a Python application built on the `modelcontextprotocol/python-sdk` that wraps the existing `eval-hub-sdk[client]`. This avoids duplicating API integration logic -- the MCP server delegates all evaluation operations to the SDK client, which handles authentication, connection management, and API communication with the EvalHub REST API backend. The spike research ([internal reference] / eval-hub-sdk PR #37) has already validated this approach.

**MCP Tool Mapping:**
- **Evaluation orchestration tools**: Start, cancel, and query status of evaluation runs for both individual tasks and collections. Maps to `eval-hub-sdk[client]` orchestration methods.
- **Results access tools**: Retrieve experiment results from MLflow, list available experiments, filter and aggregate results data. Returns structured data suitable for agent interpretation (JSON with scores, metrics, pass/fail status).
- **Configuration tools**: Health check, version info, capability discovery via MCP metadata.

**MCP Resource Mapping:**
- Evaluation task definitions exposed as MCP resources for agent browsing
- Evaluation collections with domain/label metadata
- EDD guide resource providing structured Define/Measure/Iterate workflow guidance (future phase)

**Deployment Modes:** The MCP server supports local (developer machine connecting to remote or local EvalHub), cluster (sidecar or standalone pod), and cloud deployment. Configuration via environment variables (`EVAL_HUB_URL`, `EVAL_HUB_TOKEN`) and config files. The server uses the eval-hub-sdk's existing authentication and connection management transparently.

**Asynchronous Evaluation Tracking:** Since evaluations can be long-running, the MCP server provides a submission tool that returns a run ID, and a separate status/results tool for polling. This matches developer expectations: submission should be fast (< 5s), with long-running evaluations tracked asynchronously.

### Affected Components

| Component | Change | Owner Team |
|-----------|--------|------------|
| eval-hub-mcp-server | New: MCP server wrapping eval-hub-sdk[client] | TrustyAI (EvalHub) |
| eval-hub-sdk[client] | May need coverage enhancements for MCP tool requirements | TrustyAI (EvalHub) |
| EvalHub REST API | No changes; serves as backend via SDK | TrustyAI (EvalHub) |
| MLflow | No changes; results accessed via SDK/API | TrustyAI (EvalHub) |

### Impacted Teams

| Team | Components Owned | Involvement |
|------|-----------------|-------------|
| TrustyAI (EvalHub) | eval-hub-sdk, EvalHub REST API, MLflow integration | Build MCP server, ensure SDK coverage, validate with agents |

### High Level Requirements

- [P0] MCP server implements standard protocol (tools/resources/prompts) using modelcontextprotocol/python-sdk
- [P0] Server connects to EvalHub via eval-hub-sdk[client] with existing authentication
- [P0] Users can manage evaluation runs (start/cancel/status) for tasks and collections
- [P0] Users can retrieve results from previous evaluation runs
- [P0] Users can list available experiments and results
- [P0] Server provides proper error handling with actionable error messages
- [P1] Each tool includes clear descriptions, parameter schemas, and usage examples
- [P1] Results returned in structured format suitable for agent interpretation
- [P1] Support for filtering and aggregation of results data
- [P1] Support configuration via environment variables and config files
- [P1] Server supports local and remote EvalHub deployments
- [P2] EDD workflow guidance resource (Define/Measure/Iterate)
- [P2] Context-aware evaluation listing by labels (RAG, agents, safety)
- [P2] Health check and version information via MCP metadata

### Dependencies

| Dependency | Type | Status | Impact if Blocked |
|------------|------|--------|-------------------|
| eval-hub-sdk[client] | Internal | Exists | MCP server wraps this; SDK coverage gaps block corresponding MCP tools |
| modelcontextprotocol/python-sdk | External | Exists | MCP protocol implementation dependency; version compatibility needs validation |
| EvalHub REST API | Internal | Exists | Backend for all evaluation operations |
| MLflow | Internal | Exists | Experiment tracking and results storage |
| Spike PR (eval-hub-sdk#37) | Internal | Exists (PR) | Validates approach; should be merged before MCP server development |
| [internal reference] / [internal reference] (Agent Skills) | Internal | Related | Complementary: Agent Skills handles discovery/packaging, MCP Server handles protocol |

### Non-Functional Requirements

- **Performance**: Evaluation submission completes MCP tool call in < 5s; results retrieval for single experiment < 3s; MCP server startup < 10s
- **Security**: Uses eval-hub-sdk's existing token-based authentication; MCP server does not store credentials -- reads from environment/config; no credential exposure in MCP tool descriptions or responses
- **Backwards Compatibility**: No changes to EvalHub REST API or SDK; MCP server is additive

### Out-of-Scope

- Changes to EvalHub REST API
- Changes to eval-hub-sdk[client] (SDK enhancement requests are filed separately)
- Agent Skills / discovery packaging (covered by [internal reference])
- CI/CD pipeline integration (CLI is more appropriate per RFE)
- MCP server hosting/management platform
- IDE-specific plugin development

### Acceptance Criteria (Proposed -- requires PM/Engineering validation)

- Given a developer with Claude Code configured with the eval-hub MCP server, when they ask to "run RAGAS on my RAG pipeline", then the agent invokes the evaluation orchestration tool and returns a run ID, measured by successful MCP tool call completing in < 5s.

- Given a running evaluation, when the developer asks for status, then the agent queries the status tool and reports whether the evaluation is running, completed, or failed, measured by status matching the EvalHub backend state.

- Given a completed evaluation run, when the developer asks to "show results from my last evaluation", then the agent retrieves structured results (scores, metrics, pass/fail) from MLflow via the results tool, measured by results content matching the MLflow experiment data.

- Given the eval-hub MCP server, when an agent queries available capabilities, then the server returns tool and resource definitions via standard MCP metadata, measured by MCP protocol compliance test.

- Given the EvalHub backend is unavailable, when the developer invokes an evaluation tool, then the MCP server returns a clear, actionable error message (e.g., "EvalHub at {url} is unreachable -- check EVAL_HUB_URL configuration"), measured by error message specificity.

- MCP server integration tested with at least 2 MCP-compatible code assistants (e.g., Claude Code, Cursor), measured by end-to-end evaluation workflow completing on both platforms.

- Given environment variable configuration (`EVAL_HUB_URL`, `EVAL_HUB_TOKEN`), when the MCP server starts, then it connects to the specified EvalHub instance and exposes tools, measured by health check returning success.

### Effort Estimate

**M (3-5 sprints)**. Justification: The spike ([internal reference] / PR #37) has already validated the approach. The MCP server wraps an existing SDK, so no new API integration logic is needed. The modelcontextprotocol/python-sdk handles protocol compliance. Primary effort is in tool/resource mapping design, error handling, configuration management, and testing across multiple agent platforms. Single-team ownership (TrustyAI) eliminates cross-team coordination overhead. The EDD workflow guidance (P2) can be deferred without blocking core functionality.

### Risks

| Risk | Impact | Mitigation |
|------|--------|------------|
| modelcontextprotocol/python-sdk dependency has compatibility issues or missing features | MCP server implementation blocked or requires workarounds | Validate SDK capabilities against requirements in sprint 0; the spike PR already identified some unknowns |
| eval-hub-sdk[client] coverage gaps for MCP tool needs | Some MCP tools non-functional without SDK enhancements | Audit SDK coverage in sprint 0; file SDK enhancement requests with clear priority |
| MCP protocol evolves and breaks compatibility | Server needs updates to stay compatible with agent platforms | Pin to a stable MCP specification version; monitor spec changes; design for protocol version negotiation |
| Long-running evaluations cause agent timeout | Agent reports failure despite evaluation running successfully | Return run ID immediately; provide separate status/results tools for async tracking; document async pattern in tool descriptions |
| Deployment topology (local vs. cluster) creates auth complexity | Different auth flows needed for different deployment modes | Start with local deployment mode using env var config; add cluster mode (service account) as enhancement |

### Assumptions

- eval-hub-sdk[client] covers the core evaluation operations needed for MCP tools (run, status, results, list) -- **needs validation** (audit in sprint 0)
- modelcontextprotocol/python-sdk is stable enough for production use -- **needs validation** (spike provides initial signal)
- MCP server can reuse eval-hub-sdk's authentication transparently -- **confirmed** (per architecture assessment)
- At least 2 MCP-compatible code assistants exist that can consume the server -- **confirmed** (Claude Code, Cursor both support MCP)
- Existing [internal reference] clone exists in Jira (per [name removed] comment) -- **needs validation**

### Open Questions

| Question | Why It Matters | Owner |
|----------|---------------|-------|
| What is the modelcontextprotocol/python-sdk's current stability/version? | Determines dependency risk and protocol compliance approach | TrustyAI Engineering |
| What eval-hub-sdk[client] operations are missing for MCP tool coverage? | Gaps require SDK work before MCP tools are functional | TrustyAI Engineering |
| Should the MCP server be a separate package or part of eval-hub-sdk? | Affects packaging, distribution, and maintenance | TrustyAI Engineering |
| What is the relationship to [internal reference] (existing Jira clone)? | Potential duplicate or superseded STRAT | Product Management |
| Should Architecture review the deployment topology (local, cluster, cloud)? | Per [name removed]'s recommendation -- "not necessary but recommended" | Architecture |
| How does this coordinate with [internal reference] (Agent Skills)? | Need clear boundary: MCP protocol (this STRAT) vs. discovery packaging | Product Management |

### Supporting Documentation

- Source RFE: RHAIRFE-9005
- Spike research: [internal reference]
- Spike PR: [eval-hub-sdk#37](https://github.com/eval-hub/eval-hub-sdk/pull/37)
- Existing Jira clone: [internal reference]
- Related: [internal reference] / [internal reference] (Agent Skills)
- Architecture context: _Not available -- no architecture-context directory found_
- Design doc: _To be created_
- ADR: _To be created if needed_

### Prerequisites & Process Gates

| Prerequisite | Status | Notes |
|-------------|--------|-------|
| Architecture Review | _Pending human review_ | Recommended for deployment topology per assessor |
| ODH/RHOAI Build Onboarding | _Pending human review_ | New component: eval-hub-mcp-server |
| Licence Validation | _Pending human review_ | modelcontextprotocol/python-sdk license check |
| Accelerator/Package Support | _Pending human review_ | |
| Documentation Support | _Pending human review_ | MCP server setup, tool reference, usage examples |
| UXD Support | _Pending human review_ | |
| Performance Team Support | _Pending human review_ | |

## Staff Engineer Input
<!-- HIGH-PRIORITY: Content here is used as primary guidance during strategy refinement. -->
<!-- Add technical corrections, architectural direction, component preferences, or domain expertise. -->
<!-- This input takes priority over architecture context and removed-context when they conflict. -->
<!-- After review: address findings below, then remove the needs_attention label from Jira. -->
