# Architecture decision records

ADRs capture decisions that shape the `v1.0.0-rc.1` implementation baseline.
Each record states context, the decision, consequences, alternatives,
requirement IDs and implementation files. Status "Accepted" here means it
describes the current implementation baseline; it does not mean the associated
release evidence has been executed.

| ADR | Decision | Status |
| --- | --- | --- |
| [ADR-001](ADR-001-single-user-read-only-scope.md) | Single-user, externally read-only scope | Accepted |
| [ADR-002](ADR-002-separate-compiler-gateway-local-default.md) | Separate compiler/gateway, local-only default, explicit hybrid consent | Accepted |
| [ADR-003](ADR-003-ui-ocr-model-choices.md) | React UI, Tesseract/PyMuPDF, hashing embeddings default, optional local models, mock provider default | Accepted |
| [ADR-004](ADR-004-retention-disclosure-budget-thresholds-licence.md) | Disclosure budgets, thresholds, retention targets and licensing | Accepted provisionally; calibration/legal review pending |
| [ADR-005](ADR-005-synthetic-demo-replay-live-evidence.md) | Synthetic demo/replay default, live evidence separate | Accepted; public deployment and AC-11/12 pending |

## How to add an ADR

1. Copy the structure of an existing record: title, status, decision owner,
   related requirements, context, decision, consequences, alternatives,
   implementation files, verification.
2. State the pre-existing behaviour and any trade-off you are knowingly
   accepting. Link requirement IDs from the specification (for example
   `SEC-06`, `FR-12`) and the threat model where relevant.
3. Update this index. Do not rewrite an accepted ADR's decision; supersede it
   with a new ADR that links the old one.
4. If the decision changes a policy, schema, budget or threshold, update the
   versioned policy automatically validated against its digest, and describe
   approval in the ADR.

For decisions about requirement interpretation, privacy calibration and
licensing, avoid claims that the implementation has not earned ("verified",
"anonymous", "audited", "air-gapped").
