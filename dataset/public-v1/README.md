# Public eval dataset v1

This directory ships a **public, redacted copy of the strat-creator eval's curated
anchor set** so the evaluation can run end-to-end without access to internal data.

- **Origin**: the 24-case curated anchor set (`CURATED` v1) of the strat-creator
  refine→review eval, built from production RFE/strategy/review triples and then
  redacted for public release.
- **Composition**: 24 cases spanning the full reference-score range —
  bands {8: 3, 7: 5, 6: 3, 5: 3, 4: 4, 3: 2, 2: 1, 1: 3} on the 0–8
  assess-strat total (feasibility/testability/scope/architecture, 0–2 each),
  sizes {S: 2, M: 11, L: 2, XL: 3, unset: 6}, recommendations spanning
  approve / revise / reject.
- **Case structure**: each case directory holds 7 files —
  `input.yaml` (case metadata), `rfe-original.md` (the RFE input the pipeline
  consumes), `rfe-comments.md` (SME/automation comments), `stub.md` (the
  refine-step input stub), `reference/strategy.md` (reference strategy,
  calibration only — never fed to the pipeline under test),
  `reference/scores.yaml` (reference scores), `annotations.yaml`
  (expected scores, tolerance, tags).

## Redaction scheme

Every case was derived from internal content and passed through a documented
redaction pipeline (multi-model clean + independent cross-model review +
mechanical verification). The classes:

1. **Ticket/system identifiers** — internal RFE/strategy keys renumbered into a
   synthetic `RHAIRFE-90xx` range (with `STRAT-`/`RHAISTRAT-` derivatives);
   cross-references to other internal tickets replaced with
   `[internal reference]`; run ids replaced with `redacted`.
2. **Customer names** — replaced with stable sector-token pseudonyms
   (`Fintech001`, `Telco002`, `Defense001`, `PublicSector003`, …). The same
   token always denotes the same (undisclosed) real customer across the whole
   dataset; the mapping is not published. Scale facts attached to a customer in
   the source (e.g. "Fintech002 - 300k documents") are retained because they are
   technically load-bearing. They stay attached to the stable pseudonym, so a
   given pseudonym's scale profile is linkable across cases — an accepted,
   deliberate property of this release, not an accidental attribution leak.
3. **Person names** — comment authors become `SME (n)`; automation accounts
   become `automation bot`; names in prose become role references or
   `[name removed]`.
4. **Internal process metadata** — release-cycle label lines removed.
5. **Internal links** — internal tracking/docs/chat/whiteboard links removed or
   replaced with `[internal reference removed]`. Public documentation and
   open-source links are kept verbatim.

Technical content (problem statements, requirements, architecture, test cases,
public URLs, scores, dates) is otherwise preserved as close to byte-identical
as redaction allows, so the cases remain faithful eval inputs.

## Calibration caveat

`annotations.yaml` / `reference/scores.yaml` carry the production reference
scores of the **unredacted** inputs. Redaction changes the input text, so the
reference scores are approximate for the public variants: treat them as
calibration anchors with the documented `score_tolerance`, and tag runs against
this dataset as their own series (`public-v1`) — do not mix them into
longitudinal comparisons with internal-dataset runs.

**Known weak anchor — RHAIRFE-9003.** This case's input (stub) carries the
full "MaaS Platform Admin UI" RFE, while its reference strategy covers the
Loki-based showback migration (user-scoped dashboards, 30-day retention,
loki-user-auth-proxy). The mismatch is pre-existing in the internal source
data — the curated anchor's resolved triple pairs an evolved RFE text with a
strategy of narrower scope — and is not a redaction artifact. The case remains
a valid pipeline exercise, but treat its reference scores as a weak
calibration anchor.

## Provenance and versioning

- `MANIFEST.sha256` records the checksum of every file in this dataset.
- This dataset is versioned as a unit (`public-v1`). Future refreshes land as
  `public-v2` alongside, never by mutating `public-v1`, so results stay
  comparable over time.
- The redaction key map (original↔synthetic keys and customer tokens) is
  private and is not, and will not be, published.

Weak anchors are also flagged machine-readably: `calibration.weak_anchor: true`
in the case's `annotations.yaml`, with the reason inline.
