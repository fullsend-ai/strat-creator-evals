# Comments: RHAIRFE-9004

## automation bot — 2026-04-04

*automation bot* The following technical implementation details were removed from the RFE description during review. This content is better suited for a RHAISTRAT and is preserved here for reference:

## ### 1: Agent Skills Package Structure

**Requirement**: Create Agent Skills-compliant directory structure for eval-hub capabilities **Acceptance Criteria**:

- Directory structure follows agentskills.io specification with SKILL.md files
- Metadata provides concise descriptions for agent discovery
- Progressive disclosure pattern: metadata → instructions → detailed resources
- Skills organized by capability: evaluation frameworks, collections, custom evaluations, results analysis

## ### 2: Core Evaluation Skills

**Requirement**: Package eval-hub's core capabilities as discoverable Agent Skills **Acceptance Criteria**:

- **Skill: eval-hub-quick-eval** - Execute single evaluations with recommended frameworks
- **Skill: eval-hub-collections** - Discover and run evaluation collections by domain/use-case
- **Skill: eval-hub-edd-workflow** - Guide users through complete EDD cycle
- **Skill: eval-hub-results** - Retrieve, compare, and interpret evaluation results
- **Skill: eval-hub-custom** - Create custom evaluation tasks for specific use cases
- Each skill includes example usage, parameter guidance, and common patterns

## ### The Agent Skills Opportunity

Agent Skills (agentskills.io) is an open standard that allows packaging capabilities as discoverable, reusable modules. By implementing eval-hub capabilities as Agent Skills:

- **Agents automatically discover evaluations** - No API documentation required
- **Evaluations become conversational** - "Run RAGAS on my RAG pipeline" just works
- **EDD becomes natural** - Agents guide developers through the workflow
- **Cross-platform compatibility** - Same skills work across Claude, Copilot, Codex, etc.

## automation bot — 2026-04-04

*automation bot* This RFE has been flagged for human review:

Feasibility review flags unresolved MCP server dependency, authentication UX challenges for local agent invocation, and scope that may need splitting at the strategy level despite passing the RFE-level right-sized criterion.

## SME — 2026-04-16

**Assessment**: Accepted
**Primary component**: TrustyAI (EvalHub)
**Impacted components**:

- TrustyAI (EvalHub): Must implement a discovery layer that exposes evaluation capabilities (frameworks, collections, custom evaluations, results analysis) through a standard agent-discoverable mechanism. The layer must work over the existing REST API initially and accommodate the planned MCP Server interface. Context-aware recommendation logic must map development context to appropriate evaluation frameworks
- Documentation: Must provide comprehensive agent-consumable skill metadata, examples for RAG/agents/safety scenarios, organisation-specific evaluation templates, best practices for EDD workflows, and an onboarding guide for developers transitioning from direct REST API usage.

**Addressing Previous Concerns**: An automated feasibility review flagged three issues: (1) unresolved MCP Server dependency (the RFE explicitly addresses this by requiring the discovery layer to operate over the existing REST API first, with MCP Server integration as a future accommodation, so there is no blocking dependency); (2) authentication UX challenges for local agent invocation. This is an implementation concern that engineering can resolve within the existing EvalHub authentication model (token-based auth already used by the CLI/SDK); (3) scope that may need splitting at the strategy level — the six requirements are tightly interdependent facets of a single capability (discovery without execution is useless, execution without discovery defeats the purpose), so splitting at the RFE level is not warranted, though the corresponding STRAT may reasonably phase delivery across milestones.

**High level architecture plan**: The solution introduces a discovery layer between AI coding agents and EvalHub's existing REST API. Engineering should evaluate candidate mechanisms (Agent Skills (http://agentskills.io ), native MCP tools, OpenAPI-based discovery, and IDE extensions) and select the approach that maximises agent platform coverage while remaining maintainable. The discovery layer publishes structured metadata describing each evaluation capability (frameworks, collections, custom evaluations, results retrieval) with concise, agent-readable descriptions. Agents consume this metadata to present evaluation options contextually during development sessions.
Evaluation execution flows through the existing REST API using the same authentication as the CLI/SDK. Context-aware recommendation logic maps detected development patterns (RAG, safety-critical, agentic) to appropriate evaluation frameworks and metrics. The architecture must be designed so that with the EvalHub MCP Server becomes, the discovery layer can route through it without breaking existing agent integrations.

- Discovery Mechanism: Engineering evaluates Agent Skills, MCP tools, OpenAPI discovery, and IDE extensions. The chosen mechanism must support progressive disclosure (metadata → instructions → detailed resources) and work whether the agent has filesystem access or API-only access.
- Evaluation Execution: Agents invoke evaluations through the existing EvalHub REST API. The discovery layer provides parameter guidance and common patterns so agents can construct valid API calls without requiring developers to know the API surface.

**EDD Workflow Guidance**: Structured workflow support for the Define Criteria → Measure Scores → Iterate cycle, with session-level progress tracking and data-driven recommendations for prompt/configuration improvements based on evaluation gaps.

**Other related work**:

- [internal reference]: CLI Utilities RFE that defined the original EvalHub CLI surface; this RFE extends that surface into agent-discoverable territory.
- [internal reference]: GA graduation RFE, agent-discoverable evaluations strengthen EvalHub's value proposition for GA but are not a GA blocker.

## automation bot — 2026-04-16

The RFE is in status "PENDING APPROVAL". 

The next step is for the Product Manager to change the status to  "APPROVED" and to manually clone the RFE to create a Feature in the RHAISTRAT Jira project.
