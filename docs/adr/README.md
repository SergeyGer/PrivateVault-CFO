# Architecture decision records

ADRs capture decisions that shape the implementation baseline. rc.1 established
the architecture; rc.2 added ADR-006 (OpenRouter/key isolation/ZDR) and ADR-007
(CPU-only local runtime: fastembed, Ollama measurements, optional ASUS NUC).
rc.3 adds ADR-008 (high-risk disclosure gate and frozen thresholds) and ADR-009
(extended retrieval query set v2 and OCR-seeded coverage). Each record states
context, the decision, consequences, alternatives, requirement IDs and
implementation files. Status "Accepted" here means it describes the current
implementation baseline; it does not mean the associated release evidence has
been executed or that `v1.0.0` is authorized.

| ADR | Decision | Status |
| --- | --- | --- |
| [ADR-001](ADR-001-single-user-read-only-scope.md) | Single-user, externally read-only scope | Accepted |
| [ADR-002](ADR-002-separate-compiler-gateway-local-default.md) | Separate compiler/gateway, local-only default, explicit hybrid consent | Accepted |
| [ADR-003](ADR-003-ui-ocr-model-choices.md) | React UI, Tesseract/PyMuPDF, hashing embeddings default, optional local models, mock provider default | Accepted |
| [ADR-004](ADR-004-retention-disclosure-budget-thresholds-licence.md) | Disclosure budgets, thresholds, retention targets and licensing | Accepted provisionally; calibration/legal review pending |
| [ADR-005](ADR-005-synthetic-demo-replay-live-evidence.md) | Synthetic demo/replay default, live evidence separate | Accepted; public quick-tunnel acceptance passed (AC-11), durable deployment and AC-12 pending |
| [ADR-006](ADR-006-openrouter-provider-key-isolation-zdr.md) | OpenRouter provider with gateway-only key, explicit allowlists, ZDR/data-collection routing; DeepSeek direct preserved; live evidence separate | Accepted for rc.2; rc.3 account/ZDR verification FAIL/BLOCKED |
| [ADR-007](ADR-007-local-runtime-fastembed-ollama-vps.md) | Local embeddings via fastembed ONNX MiniLM; hashing fallback; Ollama measured/retained; ASUS NUC optional | Accepted for rc.2; full local-LLM arm still incomplete |
| [ADR-008](ADR-008-risk-gate-threshold-freeze.md) | High-risk disclosure gate with DEV-calibrated frozen thresholds, compiler hook, gateway deny-before-budget and audit | Accepted for rc.3; policy heuristic, not anonymity proof |
| [ADR-009](ADR-009-retrieval-v2-ocr-coverage.md) | 180-question v2 retrieval set, OCR-seeded scans/receipts, honest precision/unanswerable reporting | Accepted for rc.3; precision <0.90 and unanswerable weakness |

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
