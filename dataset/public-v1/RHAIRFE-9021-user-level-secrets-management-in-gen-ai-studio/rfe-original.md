# RHAIRFE-9021: User-Level Secrets Management in Gen AI Studio

**Priority**: Critical
**Status**: Stakeholder review

### **Problem Statement**

Currently, secrets in RHOAI are:

- Shared across all users in a namespace.

- Visible to any user with access to that namespace's resources.

- Managed outside of the user experience, requiring cluster or project admin permissions to modify.

This model breaks the principle of **least privilege** and introduces security, usability, and compliance concerns for teams working in shared environments.

As RHOAI expands into **multi-user Gen AI workflows** (e.g., agent development, prompt engineering, and tool testing within the Playground), users need an isolated mechanism to manage sensitive credentials without requiring cluster-level access or coordination with administrators.

### **Proposed Enhancement**

Implement **User-Scoped Secrets Management** within **Gen AI Studio (Playground)** that allows users to:

1. **Create and manage personal secrets** (API keys, tokens, passwords) from within the Playground UI.

1. **Scope those secrets to the authenticated user**, not to the namespace, ensuring privacy and separation from other users.

1. **Leverage RHOAI's existing security and authentication mechanisms** (e.g., OAuth/OIDC) to associate secrets with user identity.

1. **Integrate with a future centralized secrets backend** (e.g., MaaS Secrets service) when available--but operate locally until that system exists.

1. Provide both:

- 
  - **Inline creation and selection modals** within Playground and AI Asset Endpoints.

- 
  - **Dedicated "My Secrets" management page** under user settings for review, rotation, and deletion.

### **Functional Requirements**

| **Category** | **Requirement** |
| --- | --- |
| **Scoping** | Secrets must be stored and retrievable only by the creating user. |
| **Visibility** | No other user within the namespace can view or use another user's secrets. |
| **Authentication** | Secret access tied to user identity (OAuth/OIDC). Re-authentication may be required for expired sessions. |
| **Lifecycle** | Users can create, update, and delete their own secrets without admin intervention. |
| **UI Integration** | Inline secret creation modals available in Playground and AI Asset Endpoints when an API key or credential is required. |
| **Future Compatibility** | Must be easily redirectable to a Vault-backed or MaaS secrets service once available. |

### **Goals**

- Enable secure, private secret storage and usage per user.

- Remove dependency on namespace-level secrets for personal credentials.

- Improve user experience by keeping secret creation and management within the Playground.

- Align with Red Hat's zero-trust and least-privilege security principles.

- Ensure forward compatibility with MaaS or Vault-based secrets infrastructure.

### **Acceptance Criteria**

- Users can create personal secrets directly from the Playground or AI Asset Endpoints page.

- Created secrets are **visible only to the user** who created them.

- Other users in the same namespace cannot view or use those secrets.

- Users can update or delete their own secrets via a "My Secrets" page.

- Authentication is handled via RHOAI's existing OAuth/OIDC identity.

- Implementation supports transition to Vault-based backend once MaaS Secrets Management is available.
