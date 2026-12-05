---
strat_id: STRAT-9003
title: '[TP] MaaS Loki-Based Showback & User-Scoped Dashboards'
source_rfe: RHAIRFE-9003
jira_key: null
priority: Major
status: Draft
workflow: null
latest_diff: null
---
## Business Need (from RFE)
# RHAIRFE-9003: MaaS Platform Admin UI

**Priority:** Blocker
**Status:** Closed

## Description

#### **Problem Statement**

Platform administrators managing MaaS in production have no self-service UI for subscription management or usage tracking. They are forced to manually edit ConfigMaps via CLI/kubectl, making MaaS operationally unacceptable for GA deployment.

**Current State (3.0-3.3):**

- **CLI-Only Administration:** All subscription configuration requires kubectl and ConfigMap editing
- **No Usage Visibility:** Admins cannot see token consumption by user/subscription/model without querying Prometheus directly
- **No Self-Service:** Creating subscriptions requires deep understanding of ConfigMap JSON structure and Kuadrant policy syntax
- **Competitive Gap:** LiteLLM, Kong, cloud providers all have admin UIs - we do not

**Who Is Affected:**

- Platform Administrators at all MaaS customers
- Field teams cannot demo "production-ready" MaaS without admin UI
- Sales blocked from positioning MaaS as "enterprise platform" (enterprise expects UI, not CLI-only)

**User Scenario:**
Platform administrator at Fintech009 needs to create a subscription granting their "risk-analytics" OpenShift group access to 3 Granite models with 1M tokens/month quota. Currently requires:

1. Manual ConfigMap editing with nested JSON structure
2. Understanding Kuadrant RateLimitPolicy syntax
3. kubectl commands to apply changes
4. Manual verification via Prometheus queries to confirm it worked
5. Troubleshooting with no error messages if configuration invalid

This takes 30+ minutes and requires Kubernetes expertise. Enterprise customers expect <5 minute self-service subscription creation via UI.

**Critical Timing:**

- [name removed]: "Summit announcement of GA is much stronger" - cannot announce GA without admin UI
- Dependency: [internal reference] (Subscription Model Redesign) must complete first - Admin UI built on new subscription model

—

#### **Business Alignment**

**What is the Business Value and/or Impact?**

- **Unblocks GA Announcement:** Cannot credibly announce "production-ready GA" with CLI-only administration
- **Competitive Parity:** LiteLLM and cloud providers have admin UIs - critical for competitive positioning
- **Reduces Operational Burden:** Self-service tier creation reduces support load on platform teams

**Expected Impact:**

- ALL MaaS customers benefit - operational requirement for production deployments
- Field enablement: Sales can demo complete MaaS experience (not just API consumption)

**To what Red Hat AI Outcome does this Align?**

- Customer Success: Eliminates operational blocker for production adoption

—

#### **Proposed Solution/Rationale**

Build Platform Admin UI in RHOAI Dashboard enabling self-service subscription management, usage tracking (showback), and API key oversight. This UI will be built on the NEW subscription model from [internal reference] (Subscription CRDs, not legacy ConfigMaps).

**See complete design and UX flows in:**

- **RHAI MaaS Quota System PRD** [internal reference removed] (Admin UI design section - Single Source of Truth)
- **UX Design Reference:** the UX lead's Dec 16 Slack post listing key UI components (see Reference Documents below)

**Core Admin UI Pages (3.4 GA Scope):**

1. **Subscriptions Management:**

  - List all subscriptions
  - Create subscription wizard: select groups, assign models, configure per-model quotas (guaranteed/over-quota tokens/sec), set monthly credit budget
  - Edit subscription: modify quotas, add/remove models, adjust budgets
  - Delete subscription with validation
2. **Usage Dashboard (Showback):**

  - Token consumption by subscription, user, model (time-series graphs)
  - Credit consumption tracking per subscription (PublicSector002 pattern - internal credits)
  - Export capability (CSV/API) for finance team chargeback
  - Real-time quota status per subscription
3. **API Keys Overview (Admin View):**

- 
  - List all active API keys across users
  - Per-key observability (which keys consuming most tokens/credits)
  - Revoke individual keys

**What Gets Built:**

- RHOAI Dashboard pages (Subscriptions Management, Usage Dashboard, API Keys admin view)
- Backend-for-Frontend (BFF) APIs calling MaaS backend (subscription CRUD, usage queries)
- UX flows for subscription wizard, usage export, key revocation

**What Users Must Do:**

- Platform Admins use RHOAI Dashboard for subscription management (no CLI required for common tasks)
- Advanced users can still use YAML/GitOps for declarative configuration

—

#### **Acceptance Criteria**

**Subscription Management:**

- [ ] Create subscription via form wizard (groups, models, per-model quotas, monthly credits) in <5 minutes
- [ ] Configure per-model quotas: guaranteed tokens/sec + over-quota tokens/sec (Run:AI pattern)
- [ ] Set monthly credit budgets per subscription (PublicSector002 pattern - internal credits)
- [ ] Edit subscription: add/remove models, update quotas, adjust budgets
- [ ] Delete subscription with validation

**Usage Dashboard (Showback):**

- [ ] View token consumption by subscription, user, model (time-series graphs)
- [ ] View credit consumption per subscription (internal credits tracking)
- [ ] Export usage data (CSV format) for finance team chargeback
- [ ] Real-time quota status per subscription (used/remaining tokens/sec)

**API Keys Admin View:**

- [ ] List all active API keys across users
- [ ] View per-key metrics (tokens consumed, credits used)
- [ ] Revoke individual keys

**Documentation:**

- [ ] Admin guide: Create subscriptions, assign models, configure per-model quotas
- [ ] Usage export guide: Extract data for finance chargeback

—

#### **Affected Customers/Partners & Scope**

**Current/Potential Customers:**

- ALL MaaS customers - operational requirement for production deployments

**Scope:**

- Impact: Universal - every Platform Admin managing MaaS needs UI
- Timeline: CRITICAL for 3.4 GA (May 2026) - cannot announce GA without admin UI
- Dependency: Blocked by [internal reference] (Subscription Model Redesign) - needs stable backend APIs

—

#### **Alternative Approaches Considered**

**Alternative 1: CLI-Only (Current State)**

- Why Inadequate: Enterprise customers expect UI, not kubectl commands. LiteLLM and competitors have admin UIs. Cannot announce "production-ready GA" with CLI-only administration.

**Alternative 2: Use RHCL Developer Portal**

- Why Inadequate: RHCL Developer Portal is separate product (upsell), not included in RHOAI. MaaS GA must include basic admin UI in base offering. RHCL Portal targets advanced API management use cases beyond MaaS tier management.

**Alternative 3: Use OCP Console RHCL Plugin**

- Why Inadequate: RHCL plugin shows low-level Kuadrant policies (RateLimitPolicy, AuthPolicy), not MaaS-specific tier abstractions. Platform Admins need MaaS domain model (tiers, subscriptions), not generic gateway policies.

—

#### **Reference Documents/Links**

**PRIMARY DESIGN REFERENCE:**

- **RHAI MaaS Quota System PRD** [internal reference removed] - Admin UI design, tier management flows, usage dashboard mockups

**UX & Design Context:**

- UX lead Slack Post - Dec 16, 2025 [internal reference removed] - UX lead listing 3.4 Admin UI components: Transition to RHCL PolicyPlan CRDs, YAML editor, GitOps patterns, Policies page, API Keys CRUD, per-key observability, AI Assets governance for external models

- MaaS Admin UI Refinement - Nov 2025 [internal reference removed] - Refinement doc with 20+ comments addressing RBAC, tier management, API keys. Key decisions: two-step model promotion, catch-all free tier, separate Policies/API Keys pages, GitOps read-only support.

**Planning Context:**

- MaaS GA 3.4 Scope Definition [internal reference removed] - Admin UI marked as L complexity, MUST-HAVE for GA
- Dec 17 Planning Transcript [internal reference removed] - [name removed]: "Showback is #1 customer requirement" (admin UI provides usage dashboard)

**Related JIRAs:**

- [internal reference] - MaaS GA Outcome (parent epic)
- [internal reference] - Subscription Model Redesign (DEPENDENCY - must complete before Admin UI)
- [internal reference] - User Secrets UI (AI Engineer self-service, separate from Platform Admin UI)

## Strategy (AI Generated by Agentic SDLC Pipeline)
<!-- DO NOT manually modify this section. It is generated and maintained by the pipeline. -->
<!-- Use the Staff Engineer / SME Input section below to provide corrections or guidance. -->
<!-- To be filled by /strategy-refine -->

## Staff Engineer / SME Input

*Add technical corrections, architectural direction, component preferences, or domain expertise below. Write in declarative, cumulative form — statements that remain valid across refinement iterations. This input takes priority over architecture context when they conflict. After review: address findings, then remove the needs-attention label from Jira.*
