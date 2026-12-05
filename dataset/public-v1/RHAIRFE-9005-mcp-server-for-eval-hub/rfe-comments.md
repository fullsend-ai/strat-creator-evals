# Comments: RHAIRFE-9005

## SME (1) — 2026-02-04

as an early assessment comment, kindly let's consider leveraging the mcp sdk on top of the intended eval-hub-sdk[client]

## SME (1) — 2026-02-10

added spike research result, as Jira link, can find more details at [internal reference removed] / [https://github.com/eval-hub/eval-hub-sdk/pull/37](https://github.com/eval-hub/eval-hub-sdk/pull/37) I will follow-up for Approval of RFE with the suggested plan based on these findings.

## SME (1) — 2026-02-11

- **Assessment:** Accepted
- **Requires architecture review:** Not necessary, but recommended refinement involving Arch for the deployment topology
- **Primary component:** "AI Evaluations" EvalHub
- **Impacted components:** none, the feature is about providing capabilities currently available as eval-hub-sdk[client] through an MCP Server
- **High level architecture plan:** ***proposed plan***: wrap eval-hub-sdk[client] and expose those capabilities in the form of an MCP Server, with sensible mapping to MCP-Resources, MCP-Tools, etc.; some unknowns for required dependencies (modelcontextprotocol/python-sdk) to be clarified during internal refinement
- **Other related work:** [https://github.com/eval-hub/eval-hub-sdk/pull/37](https://github.com/eval-hub/eval-hub-sdk/pull/37)

## automation bot — 2026-02-11

The RFE is in status "PENDING APPROVAL". 

The next step is for the Product Manager to change the status to  "APPROVED" and to manually clone the RFE to create a Feature in the RHAISTRAT Jira project.

## SME (2) — 2026-04-01

This was cloned to [internal reference removed] but status was not updated
