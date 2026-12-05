# RHAIRFE-9002: View Source Files in Gen AI Studio Playground Chat Sources and in-line RAG Solution

**Priority:** Normal
**Status:** New

## Description

**Problem Statement** When using the RAG workflow in the Gen AI Studio Playground, users are shown a list of source files that contributed to a chat response. Today, this view is limited to displaying only the file name, with no way to access or inspect the underlying source content. This makes it difficult for users to validate responses, understand context, or verify grounding.

In addition, the file upload and ingestion experience does not expose any file status or progress information. Users have no visibility into whether a file is uploading, processing, completed, or failed, which creates confusion and uncertainty during experimentation.

Together, these gaps reduce transparency, trust, and usability of the RAG experience in the Playground.

**Business Justification**

Source traceability and ingestion status visibility are baseline expectations in RAG tooling. Competing platforms (e.g., AWS Bedrock Knowledge Bases, Azure AI Studio) surface source references and upload progress as standard capabilities. The absence of these features in Gen AI Studio creates a gap that affects user confidence during evaluation and prototyping, particularly for enterprise teams assessing RAG readiness for production use.

This capability was identified as a prompt lab parity requirement — users familiar with existing prompt lab workflows expect equivalent transparency in the Playground RAG experience. File status visibility was explicitly requested by stakeholders to reduce confusion during the ingestion process.

**Goals**

- Improve transparency of RAG responses by allowing users to access the source files referenced in Playground chat sources

- Enable users to better understand and validate how their data is being used to ground responses

- Provide visibility into file upload and processing state during the RAG workflow

- Improve overall developer confidence and usability of the Playground RAG experience

**Non-Goals**

- Defining how or where files are stored

- Introducing new storage backends or file management systems

- Designing or committing to a specific UI interaction or rendering approach

- Adding advanced file lifecycle management beyond basic status visibility

**User Personas**

- AI Engineer experimenting with RAG in the Playground

- Application Developer validating grounded responses during prototyping

- Platform Engineer troubleshooting data ingestion issues

**Acceptance Criteria**

- Playground chat sources clearly indicate the originating source file for each grounded response

- Users can access the referenced source file from the Playground context

- File uploads surface a visible status indicating progress and completion state

- Users can distinguish between files that are uploading, processing, completed, or unavailable

- The experience is consistent for non-streaming Playground interactions

**Notes / Context**

- Current APIs do not expose a file URL or equivalent reference for source access

- This RFE is intended to establish requirements and scope before evaluating upstream (Llama Stack) versus downstream handling

- File status visibility was explicitly requested to improve usability and reduce user confusion during ingestion
