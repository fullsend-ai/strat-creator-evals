# Comments: RHAIRFE-9007

## SME (1) — 2025-07-21

- **Assessment:** Accepted
- **Primary component:** Data Processing
- **Impacted components:** RAG, TBD
- **High level architecture plan:** The data processing team is currently evaluating which tools we aim to include in our product. Our goal will be to enable document processing at scale but we will likely be more generic than docling alone. At the minimum, KFP will be our orchestrator but we do not have a compute engine decided.
- **Other related work:** Feast, KFP, RAG, and Ray teams have all done work in data processing.

## SME (2) — 2025-07-22

Impacted components: RAG, llama-stack-core, agentic/MCP potentially, SDG, Dashboards team. For MVP we have enough product and customer signals that the core application should be docling.

## automation bot — 2026-04-10

*[automation bot]* This RFE has been flagged for human review:

Feasibility review flags scope as needing splitting into 3 distinct deliverables despite rubric scoring right_sized 2/2; docling is not a shipped RHOAI component requiring significant supply chain onboarding.
