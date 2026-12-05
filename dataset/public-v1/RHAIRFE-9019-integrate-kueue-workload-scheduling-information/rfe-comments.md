# Comments: RHAIRFE-9019

## SME (1) — 2025-09-16

some notes at [internal reference removed]

## SME (2) — 2025-09-25

Passing on to AI core platform team as discussed to coordinate with the dashboard and workbench teams.

## SME (3) — 2025-10-09

**Assessment:** Accepted

**Primary team:** Dashboard (Workbench/IDE)

**Impacted:** AI Core Platform, Workbench/Notebooks controller

**High-level direction**

- There is significant overlap between this feature and [internal reference], so I recommend that the teams involved share experiences (and code) to avoid rework.
- For the Data Scientist persona, we should add Kueue information directly on the workbench listing.
- For the Platform Operator/Team Lead persona, we should discuss with Eng, PMs, and UX if it would be possible to consolidate all the Kueue RHOAI info into a single "Kueue Insights" admin view, with condensed information for all workloads (training, deployments, and workbenches) - shared with [internal reference]. We also need to verify whether OpenShift is planned or if it has a similar UI.

**Other related work:** [internal reference], [internal reference], future observability RFEs

## automation bot — 2026-04-05

*[automation bot]* This RFE has been flagged for human review:

Feasibility review flags scope expansion concerns (estimated wait time has no Kueue-native support, historical analytics requires Prometheus integration) and significant overlap with [internal reference] that should be resolved during strategy.
