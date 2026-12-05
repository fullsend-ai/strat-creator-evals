---
strat_id: STRAT-9007
title: 'Document processing at scale: Enable scalability and concurrency for handling
  a lot of users and processing a large set of documents'
source_rfe: RHAIRFE-9007
jira_key: null
priority: Critical
status: Draft
workflow: null
latest_diff: null
---
## Business Need (from RFE)
# RHAIRFE-9007: Document processing at scale: Enable scalability and concurrency for handling a lot of users and processing a large set of documents

**Priority:** Critical
**Status:** Pending Approval

## Description

**Overview:**

We provide different mechanisms (to both end-users and the field for POCs) of engaging with docling and processing documents. With RHEL AI 1.x, this was covered during the 'ilab data generate' process. For POCs and debugging, users were able to install the library directly using the CLI and convert and chunk documents with that or programmatically interact with the docling-serve API to convert documents. With OpenShift AI, users are again free to interact with the library with workbenches and build different conversion pipelines or trigger API calls to docling-serve. There has also been work done by Red Hatters and the docling team to build a community operator for docling which is now available in Operator Hub on OpenShift. 

Through consistent customer feedback and requests (as well as popularity of the project upstream), we have determined that users see significant value in docling and want to use it for RAG, SDG, NLP use cases, document classification use cases - at scale. 

**Goal**: 

Provide a solution for users to do data processing at scale. Achieve scalability and concurrency for handling a lot of users and processing a large set of documents (tens to thousands), while providing customization of conversion pipelines and chunkers for different documents and use cases.

**Use Cases:** 

1. Customers want a supported solution to use docling at scale (Fintech006)
2. Customers want chunked outputs for RAG
3. Customers need chunked outputs for SDG as well as additional processing after that to build a seed.jsonl (or other SDG inputs)
4. Customers need converted documents for document categorization, metadata extraction etc.

**Requirements:** 

1. Provide a **supported** solution (Defense001, Fintech002, ConsumerGoods001, Fintech006, ITConsulting002 - want a supported version of docling), while addressing concerns for disconnected environment support (PublicSector001, Fintech007), ensuring dependencies (like VLMs) are downloaded from secure locations  (customers are concerned about downloading models from HF (Fintech008), or having to download models themselves for these tasks (Fintech007)
2. Scale: Able to process thousands of documents (Fintech007 - thousands, Fintech002 - 300k, PublicSector001, Fintech006 -' millions of docs, hundreds-thousands - 10 participants from Document survey by UXR)
3. Able to handle multiple concurrent users (PublicSector001 - scale to 1500 users, Fintech006), and parallel requests from each potentially
4. Real-time document processing (i.e. benchmark and provide guidance on real-time processing availability based on number of pages/document size/available RAM) (PublicSector003, ) - allow this to be user-driven or triggered through an application/event (limited: up until a certain tested number/size of documents)
5. Batch processing for larger scale of documents - allow this to be user-driven or triggered through an application/event (Fintech006)
6. Solution should provide instrumentation and telemetry - provide insight into processing times expected
7. Enable **customization**: 

  1. visibility and control over customizable knobs in conversion and chunking
  2. Allow users to bring their own custom models, functions, custom chunkers based on use cases (Fintech002, Fintech003, RAG team)
  3. Ensure users are able to use different versions of docling in the same cluster. This is pertinent because some namespaces might require a stable version of docling for critical use cases vs some might have more tolerance for the recent releases for experimentation (PublicSector001)

**Acceptance Criteria:** 

1. Clear definition of what artifact we'll distribute, support and how, while meeting customer requirements
2. Clear documentation of how to deploy and customize docling and the final artifact
3. Test and get feedback from customers - early customers could be potentially
4. Solution works across on-prem, cloud, for disconnected environments

**Potential Solutions:** 

1. Extend the docling operator to support these use cases and requirements
2. Distribute docling and related orchestration as a helm chart or a container with queuing services etc
3. Eventually, provide ability to programmatically interact with docling through the llama-stack API

**Nice to haves:** 

1. Can we generate a conversion report of the pipelines used for the documents? (ConsumerGoods001 wanted conversion pipelines to be supported, documented, maintained for long-term use)
2. Establish data lineage through the process

**Additional Resources:** [Customer Interview Repository|[internal reference removed]]

## Strategy (AI Generated by Agentic SDLC Pipeline)
<!-- DO NOT manually modify this section. It is generated and maintained by the pipeline. -->
<!-- Use the Staff Engineer / SME Input section below to provide corrections or guidance. -->
<!-- To be filled by /strategy-refine -->

## Staff Engineer / SME Input

*Add technical corrections, architectural direction, component preferences, or domain expertise below. Write in declarative, cumulative form — statements that remain valid across refinement iterations. This input takes priority over architecture context when they conflict. After review: address findings, then remove the needs-attention label from Jira.*
