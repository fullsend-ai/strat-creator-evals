# RHAIRFE-9013: Public Skills Registry: Curated AI Skills Distribution for Agentic Workflows

**Priority:** Major
**Status:** Rejection Pending

## Summary

Enterprises adopting agentic AI need a trusted, centralized source to discover and fetch vetted AI skills for their agents. Red Hat should provide an externally-hosted public skills registry where customers can browse and retrieve Red Hat product skills, partner-published skills, and community extensions through authenticated access from their clusters.

## Problem Statement

The current market offerings for agentic skills registries (such as OpenClaw) are extremely insecure, preventing enterprise adoption of agentic AI workflows. Customers lack a secure, standardized mechanism to discover and fetch vetted AI skills from a trusted source. Without a curated public registry, customers must rely on ad-hoc skill distribution (manual file sharing, unverified community repositories) which introduces supply-chain risk and slows adoption of agentic AI patterns.

## Affected Customers

- **Customers:** Broad impact across all Red Hat AI customers adopting agentic AI workflows, particularly those in regulated industries (Federal, Financial Services, Healthcare) who require trust in the provenance and integrity of skills they consume.
- **Partners:** High impact for ISVs and partners looking to distribute proprietary AI skills safely to the Red Hat customer base through a curated channel.

## Business Justification

Unlocks the agentic AI market for enterprises by providing a secure, Red Hat-backed distribution channel for AI skills. Creates a new ecosystem channel for partners to distribute certified AI skills globally. Aligns to Red Hat's approach to providing agentic support by establishing a trusted marketplace analogous to existing Red Hat content distribution (Operator Hub, container catalog).

## Acceptance Criteria

- [ ] Public registry successfully serves partner/product skills to an authenticated cluster.
- [ ] Customers can browse and discover available skills with metadata (description, version, publisher, certification status).
- [ ] Skills retrieved from the public registry include provenance and integrity verification so customers can validate their origin.

## Success Criteria

Customers on connected clusters can discover, evaluate, and fetch vetted AI skills from the public registry without resorting to manual distribution or untrusted community sources.
