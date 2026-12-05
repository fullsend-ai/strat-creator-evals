# Comments: RHAIRFE-9018

## SME — 2026-07-22

Hi  [name removed],

After reviewing this PR, I believe the scope for this RFE is too large. Could you please narrow it down and split it out into the specific individual features being requested? I think it would make sense to stage the features across separate releases after assessing the value of each individual optimization being proposed against the complexity added to vLLM.


Some thoughts after the review:

- Supporting backpressure detection and handling it is clearly a high priority and will be approved given that it's placed in its own RFE.
- Tier priority policies are closely tied to the backpressure detection and may be handled at the same time.
- Eager prefetching requires very specific circumstances to show performance benefit. We should scope if those circumstances are likely to occur in reasonable customer environments and also scope the complexity added to the vLLM scheduler before approving this PR.
- Static load vs recompute thresholds should likely be avoided in favor of hints at the llm-d level

## automation bot — 2026-07-23

This RFE has been flagged for human review:

Stakeholder (SME) explicitly requests splitting into separate features; eager prefetching is independently valuable and could be prioritized separately from back-pressure and load-vs-recompute.

## automation bot — 2026-07-23

This RFE has been automatically transitioned to Approved status based on passing rubric scoring and technical feasibility checks. Approval does not constitute a commitment to customers until this RFE is prioritized into a product release by product management.