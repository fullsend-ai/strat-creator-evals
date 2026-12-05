# Comments: RHAIRFE-9013

## automation bot — 2026-04-04

*automation bot* This RFE has been flagged for human review:

Feasibility identifies that agentic skills are undefined as a platform artifact and the registry implies a new SaaS hosting model distinct from all current RHOAI components; human review recommended before strategy refinement.

## SME (1) — 2026-04-15

**Questions about this RFE**

A few questions and concerns as this goes through review.

**1. What is the operational model for this service?**

This is the question I keep coming back to. RHOAI today is primarily an on-cluster product. This RFE proposes a Red Hat-operated external registry service (analogous to Operator Hub or the container catalog), but doesn't address who would operate it, how it fits into Red Hat's existing content distribution infrastructure, or whether an existing channel (Quay, an OCI registry, a package registry) could serve this purpose instead of building something new. Understanding the hosting and operational model seems like a prerequisite for evaluating the scope and cost of this RFE.

**2. Is there a content strategy?**

The RFE describes the registry serving "Red Hat product skills, partner-published skills, and community extensions." I'd like to understand whether there's a plan for populating this registry -- is there a team or initiative responsible for creating Red Hat product skills at scale, or a partner program for onboarding third-party skills? A registry is only as valuable as what's in it, and I want to make sure the supply side has been thought through alongside the infrastructure side.

**3. The MLflow component tag may be incorrect.**

The discussion on the parent RFE ([internal reference]) about building on MLflow was specifically about the in-cluster registry (now [internal reference]), where MLflow is already deployed on the cluster. MLflow doesn't seem like a fit for backing an externally-hosted public service. This tag may have been carried over during the automated split from [internal reference].

## SME (1) — 2026-04-17

Assessment: Declined

Justification: Having a public repository of skills for use with Red Hat products seems like a good idea, and we would recommend GitHub as a place to host such a repository. GitHub is well-established and widely used for this purpose. As we understand it, this RFE is not focused on actually curating and publishing skills, but rather on building custom infrastructure on which a registry would be built. Since GitHub already provides the capabilities needed to host and distribute skills, we do not see a strong need for building an alternative platform.

## SME (2) — 2026-04-17

Thank you for the questions. Please see responses below...

1. I imagine this as analogous to how Red Hat offers signed container images or other trusted artifacts. Of course under the hood the trusted skills could be offered either as a) a first-class citizen within RHOAI similar to the model catalog or b) a hosted at [skills?].registry.redhat.com. I agree that this first requires a content strategy...

2. - this might not be a question for the RHOAI team but rather a content offering question. Can you help route accordingly?

3. I think this integration discussion is premature. Let's revisit this part when a content strategy exists so we can better understand where the skills may live.
