# RHAIRFE-9024

**Summary:** Configuration Persistence for Gen AI Studio

**Priority:** Critical

**Status:** Stakeholder review

## Description

## **Problem Statement**

Users often build complex AI configurations that combine a specific model, a chosen RAG setup, selected MCP servers, and guardrail settings. Once a configuration is assembled, there is no way to save it as a complete reusable object. If a user wants to return to that setup later, compare it with alternate configurations, or share it with a teammate, they must manually rebuild the entire environment from scratch.

This creates unnecessary repetition, slows down experimentation, and makes reproducibility difficult. Without the ability to capture a configuration as an artifact, users cannot reliably iterate, compare different combinations, or establish a standard configuration for a project or team.

## **Proposed Capability**

Add Configuration Persistence to Gen AI Studio so users can save entire AI configurations as named reusable objects. A saved configuration should capture:

- Selected model and its settings

- RAG configuration including vector store, data connections, and search parameters

- MCP servers enabled for the session

- Guardrail policies and related settings

- Inference parameters such as temperature and max tokens

Users should be able to:

- Save a configuration with a name and description

- Reopen a configuration at any time to continue work

- Create multiple configurations for comparison

- Duplicate and modify a configuration to explore variants

- Share configurations inside a project or namespace in a later enhancement

## **Why This Matters**

Configuration persistence is identified as critical for achieving feature parity with Prompt Lab, a baseline expectation for Gen AI Studio adoption. Without it, Gen AI Studio lacks a capability that users of comparable AI development platforms already have, creating a competitive gap that may slow adoption among enterprise teams evaluating the platform.

- Enterprise ML platform teams building production AI workflows need reproducible configurations to meet audit and compliance requirements — manual rebuilding introduces risk of configuration drift
- Teams evaluating Gen AI Studio against competing platforms expect saved configurations as table-stakes functionality; its absence is a potential blocker for adoption decisions
- Configuration persistence is a prerequisite for future high-value capabilities (configuration templates, catalogs, code export) that are part of the Gen AI Studio product roadmap

## **High Level Requirements**

- Store configurations as objects within the project namespace

- Provide a UI to save, load, duplicate, rename, and delete configurations

- Validate configurations on load to ensure referenced components still exist

- Support all components that form a complete runtime setup including model, RAG, MCP servers, guardrails, and inference parameters

- Allow instant loading of configurations into the Playground

- Keep configurations scoped to the project unless explicitly shared

## **Dependencies and Considerations**

- Backend storage structure for configuration artifacts

- RBAC requirements for configuration visibility and sharing

- Handling of missing or outdated model versions, MCP servers, or data sources

- Future integration with Registry, Catalog, and agent creation

## **MVP Scope**

- Save a full configuration with a user defined name

- Load a configuration into the Playground with all captured components restored

- Local project scoped configuration storage

- Basic CRUD operations including save, load, duplicate, and delete

- Simple validation and clear feedback when a configuration fails to load
