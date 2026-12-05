# RHAIRFE-9001: Red Hat AI Inference UI MVP

**Priority:** Critical
**Status:** Approved

## Description

**Problem Statement**

Red Hat AI Inference as a SKU must exist because enterprise customers adopting "neo-cloud" strategies require a certified, supported application layer to manage production-grade distributed inference—such as tensor parallelism and llm-d—without the complexity and brittleness of manual setup on vanilla Kubernetes.

A dedicated UI is essential to this SKU, starting with providing a complete MaaS consumer experience for MVP, allowing developers to discover assets and manage keys through a streamlined interface while abstracting the underlying infrastructure. Future additions to the UI like model serving, full observability (cluster, gpu-aas), and model catalog should be expected.

**Business Alignment** 

- Business Value of Red Hat AI Inference: unblocks revenue from customers who will not migrate their infrastructure to OpenShift by offering a "workload-first" product.
- Driver of UI: Helps position Red Hat AI as top of the line Inference Stack, with MaaS showback, llm-d observability OOTB
  - Acts as "neutral territory," providing a consistent UX whether the model runs on AKS, EKS, or GKE.

**Proposed Solution/Rationale** Develop a dedicated UI for **Red Hat AI Inference (RHAII)** that abstracts the K8 complexity for new ITOps/MLOps admins in setting up services for their users. For MVP, the primary focus is a UI that enables MaaS model discovery and self-service API key management, and BYOIDC access for users without OpenShift credentials. 

**Core Capabilities:**

 MaaS:

- Admin:
  - Create and manage policies/subscriptions/tiers.
  - Able to manage users and user groups assigned to tiers
  - Observe MaaS and showback
  - Create and manage keys of all users with API Key management
- Consumer:
  - Create and manage user keys with API key management
  - Discover available models and endpoints via AI Asset Endpoints

Observability:

- MaaS Observability (see above for showback)
- llm-d observability
- vllm Model observability (kserve-vllm metrics) [Stretch]
- cluster observability [Stretch]

User Authentication: 

- Consumers of MaaS should be able to log into the UI without having an Openshift login
  - BYOIDC: integrate with external OIDC

**Acceptance Criteria**

- UI functions consistently across certified 3rd party Kubernetes engines. For RHAII TP, this is AKS, EKS and OpenShift.
- MVP feature set: includes MaaS (Consumer/Admin) and Observability.
- Documentation: UI installation, configuration
- User authentication with external OIDC must be secure, enabling external consumers to access the MaaS portal without an OpenShift login.

**Affected Customers/Partners & Scope**

- **Target Audience:** Enterprise customers adopting multi-cloud strategies who need a certified MaaS layer to govern and distribute AI Assets on their own infrastructure.
  - **Platform Engineers (Admin):** Focus on multi-tenant governance—managing subscription tiers, usage policies, and global API keys while using "showback" metrics to justify AI spend.

- 
  - **AI Consumers (Developers):** Focus on rapid integration—requiring a secure, OIDC-based login to discover model endpoints and independently manage API keys without needing Kubernetes expertise or OpenShift credentials.

- **Scope:** This initiative prioritizes the **Consumer-facing UI** and **Admin policy management** for the Summit timeframe, while technical optimizations for distributed serving (llm-d/vLLM) are supported via code-based templates and documentation.

**Alternatives Approaches Considered**

- **No UI:** Rejected as the full inference stack offered includes MaaS, and MaaS customers are requesting a UI (lite-maas like experience), which is also considered for MaaS GA in RHOAI as well. See [internal reference]. POCs would also be improved with a UI for showing llm-d metrics.
- **Status Quo (OpenShift AI Enterprise UI):** Rejected for this SKU because it is tied to the full OpenShift stack; the RHAII SKU targets customers who require a lightweight, portable solution on other K8s engines.

**Reference Documents/Links**

- [internal reference removed]
