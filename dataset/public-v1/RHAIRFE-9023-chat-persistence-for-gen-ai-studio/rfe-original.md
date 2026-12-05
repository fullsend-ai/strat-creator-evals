# RHAIRFE-9023

**Summary:** Chat Persistence for Gen AI Studio

**Priority:** Major

**Status:** New


## Description

## **Problem Statement**

Today, Gen AI Studio sessions are ephemeral. When a user leaves the Playground or navigates away, their conversational flow, prompt iterations, experiment history, and configuration context are lost. This forces users to manually recreate prior steps, reupload data, reapply settings, or try to remember how they reached a specific result. It slows down experimentation, reduces reproducibility, and breaks the natural iterative conversational workflow that modern AI development depends on.

As the platform evolves to support richer interactions such as prompt chaining, RAG setups, multimodel comparison, tool invocation, and agent configuration, the lack of persistence becomes a major friction point. Users need a reliable way to pause work, return later, and continue without rebuilding their environment.

## **Proposed Capability**

Add Chat Persistence to Gen AI Studio so users can save and restore full conversational sessions. A persisted session should capture:

- Conversational history including all prompts and model responses

- Model selection and model settings

- RAG or data connections used during the session

- MCP tool usage and tool call results

- Guardrail configuration

- Playground specific parameters such as temperature and top p

Users should be able to:

- Retain state automatically across browser sessions

- Save named conversations

- Reopen older chats from a history view

- Duplicate or branch a conversation to try alternate approaches

- Share sessions within a project or namespace in a future enhancement

## **Why This Matters**

- Identified internally as a Prompt Lab parity gap — chat persistence is a baseline capability that Gen AI Studio currently lacks relative to comparable LLM development interfaces

- Reduces toil and rework by letting users continue exactly where they left off, removing a friction point that forces users to manually recreate prior experiment state

- Supports rapid iterative experimentation and prototyping across prompt chaining, RAG, and multimodel workflows

- Improves reproducibility for teams, SMEs, and compliance reviewers who need to revisit or audit prior conversational sessions

- .gov deployments may impose additional requirements around conversation data retention and auditability, making persistence a prerequisite for compliance in those environments

- Lays the foundation for future capabilities such as session export, conversion of a chat into an agent, or generating evaluation data from chat history

## **High Level Requirements**

- Persist all chat metadata inside the user project namespace

- Provide a UI for session management including history, open, duplicate, and delete

- Ensure chats are visible only within the correct project unless explicitly shared

- Handle large histories efficiently with pagination or truncation rules

- Support multimodel flows and MCP tool calling traces

- Must function consistently with both self hosted and external models

## **Dependencies and Considerations**

- Storage backend for session metadata

- RBAC alignment for project scoped visibility

- Potential ties to future features such as auto eval generation, notebook export, or agent creation

## **MVP Scope**

- Automatic saving of chat history inside the user project

- Ability to reopen previous sessions

- A clear entry point in the UI for viewing chat history

- Persistence of model choice and settings

- Basic cleanup options such as deleting unwanted sessions
