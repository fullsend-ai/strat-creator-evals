# Comments: RHAIRFE-9021

## SME (1) — 2025-11-04

, one quick note about this requirement. Customers will almost certainly want to bring their own key storage, so, in addition to our default first-class support, we'll need a pluggable architecture that allows customers to bring their own key management solution.

## SME (2) — 2025-11-18

what component teams are involved in this one? It will help EMs connect and help align on priorities too.

## SME (3) — 2025-11-18

Added same components from [internal reference] as we are reliant upon that work.  I believe the secrets management will be linked to it (Ticket linked to this one)

## SME (4) — 2026-03-23

is this still considered a blocker?

## automation bot — 2026-04-05

*automation bot* This RFE has been flagged for human review:

Feasibility raises significant architectural concerns: no existing user-scoped resource model in K8s, potential overlap with [internal reference], and non-trivial authorization decisions needed for per-user secret isolation in shared namespaces.
