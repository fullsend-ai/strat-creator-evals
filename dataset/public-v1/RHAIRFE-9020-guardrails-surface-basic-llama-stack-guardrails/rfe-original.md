# RHAIRFE-9020: Guardrails – Surface Basic Llama Stack Guardrails in playground (MVP)

**Priority:** Major
**Status:** Approved

## Description

### **Problem Statement**

Generative AI outputs can contain unsafe, offensive, or privacy-sensitive content and may be manipulated through jailbreak or prompt-injection attacks. For RHOAI gen AI studio, it is critical to provide **basic, out-of-the-box guardrails** that create a safe experimentation environment in the playground.

This RFE tracks the work of **surfacing existing Llama Stack guardrails** inside the playground as toggleable options. The MVP does not include guardrail creation or management, but instead focuses on exposing what is already available and straightforward to implement.

*Note: Llama Stack is actively extending the* *Responses API* *to support* *shields* {*}at multiple touchpoints (llm_input{*}*,* *llm_output{*}*,* *tool_input{*}*,* *tool_output{*}*). For the Playground MVP, scope is limited to* *llm_input* *and* *llm_output* *only. Tool-level guardrails remain out of scope until frameworks like LlamaFirewall or MCP Gateway w/ ToolGuard are adopted.*

This ensures RHOAI can deliver a **safe-by-default developer experience**, meeting baseline enterprise expectations and paving the way for more advanced guardrails in future releases.

### **Goals**

- Provide enterprise users with immediate access to **basic safety filters** in the playground.
- Reduce risk of offensive, harmful, or privacy-violating generations.
- Build trust in the platform by surfacing **responsible AI defaults**.
- Lay the groundwork for a future guardrail lifecycle (creation, management, custom policies).

### **Requirements**

- Integrate existing guardrails provided by Llama Stack:

1. **Content Safety (Llama Guard)** – categories such as hate, violence, sexual content, self-harm, criminal activity, privacy.
2. **Prompt Injection / Jailbreak Detection (Prompt Guard)** – detects user attempts to override system or tool behavior.
3. **Privacy Awareness** – classify possible PII, surfaced as flags (no masking/redaction in MVP).

- Provide a way to **toggle guardrails on/off** in the playground interface.
- Ensure guardrail enforcement applies consistently to **inputs and outputs**.
- Keep guardrail configuration minimal — no policy editing, creation, or management in MVP.
- Note in documentation that **LlamaFirewall** is a forward-looking framework for advanced agent security but is not part of the MVP.

### **Acceptance Criteria**

- Users can enable/disable **basic guardrails** in the playground.
- When enabled, unsafe content (as defined by Llama Guard categories) is flagged or blocked.
- Prompt Guard is available to flag jailbreak/prompt-injection attempts.
- Privacy-related flags (possible PII) surface to the user without automated redaction.
- Guardrail enforcement is applied at **llm_input** and **llm_output** touchpoints only.
- Documentation clearly states that this is an **MVP surface of existing guardrails**, with **LlamaFirewall and MCP Gateway/ToolGuard** noted as potential future enhancements.
