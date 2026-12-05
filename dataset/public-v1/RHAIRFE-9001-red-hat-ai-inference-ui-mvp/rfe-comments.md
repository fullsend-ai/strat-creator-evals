# Comments: RHAIRFE-9001

## SME (1) — 2026-01-23

If above scope is approved, this can help resolve the feature requested by Telco004 on a MaaS Portal

## SME (2) — 2026-01-25

Assume "observability" is via integration with the xKS providers observability stack (if one exists) or an external one and not standardized through a stack that we own and deploy (like COO in RHOAI).

How would you go about making that integration to the dashboard?   

That's true for both MaaS showback and workload observability.

## SME (3) — 2026-01-25

We can probably deliver something similar to LiteMaaS without the [usage tab](https://litellm-prod-frontend.apps.maas.redhatworkshops.io/usage) at first. For metering / billing we'd have to figure out the storage story first.

## SME (4) — 2026-01-27

**Assessment**: Accepted  
**Primary component:** RHOAI Dashboard / Platform
**Impacted components:** MaaS, 'Observability team'
**High-level architecture plan:**
MaaS UI is a microfrontend (modular architecture) with the 'maas API' as its backend, so it should be straightforward to reuse in xks.
For Observability, at the first iteration, I recommend that we don't invest in 'integration with the xKS providers' observability stack', but instead use our current solution based on Perses, based on Prometheus data. Currently, our Perses 'architecture' is based on Observability Operator. If this is not available  on xks, we would need to sort out how to fetch Perses data sources. Also, is 'MaaS team' responsibility to generate this data.
With our migration to the Gateway API and the addition of BYOIDC support in Dashboard, we should be in a good position from an authz perspective.  The quickest way to find out is to try things out via a POC
During the STRAT/POC phase, we also need to explore our strategy: whether to build a new Kubernetes-native data plane or adapt RHOAI to run on xks. Both approaches have their pros and cons, which I can elaborate on in the refinement phase with the platform folks.

## SME (5) — 2026-01-27

The RFE is in status "PENDING APPROVAL". 

The next step is for the Product Manager to change the status to  "APPROVED" and to manually clone the RFE to create a Feature in the RHAISTRAT Jira project.
