# RHAIRFE-9008: Display and update AI Asset provenance

**Priority:** Critical
**Status:** Stakeholder review

## Description

#### **Problem Statement** 

As businesses place more AI workloads into their production environment more security rigor is needed.  Understanding the provenance of an AI Asset is essential for security and debugging.  

#### **Proposed Solution/Rationale**

Red Hat AI will be able to ingest provenance, if it is available, from external repositories and display the contents to users.  Red Hat AI will also be able to generate new provenance entries when an asset has been acted upon inside one of Red Hat AI's components to maintain a current view of the provenance for any future audits/investigations.

It may make the most sense to elevate this request to an Outcome and have discrete strats for teams that will have to do this work, specifically for the generation of new provenance entries.

#### **Acceptance Criteria**

1. If an AI Asset provenance exists when an asset is imported into the environment (from our Model Catalog or Hugging Face for example) that provenance comes with the asset and is registered to some location
2. Provenance should be displayed to users in places where information about the AI Asset is presented
3. During any action where the provenance should be changed the new information will be added to the provenance information
4. Administrators should be able to determine when generation of provenance entries will be mandatory and when it is optional
5. Red Hat AI UI must support the display of AI Asset Provenance and addition of entries where appropriate.
