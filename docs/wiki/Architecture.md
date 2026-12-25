# Architecture

> **Accuracy note (docs/media refinement):** a consent token is required for
> every hybrid request (n8n or direct) and gateway validation is independent of
> n8n. A pre-egress denial makes no provider call and reserves no disclosure;
> once approved, budget is reserved before the provider call and the approved DTO
> may already have been sent. Post-egress provider failure or invalid proposal
> falls back or rejects locally, with disclosure already counted and not undone.
> See [Hybrid AI Data Flow](Hybrid-AI-Data-Flow) and
> [Financial Privacy Gateway](Financial-Privacy-Gateway).

> **Promotion visuals (v1.0.0):** [System Architecture](System-Architecture) ·
> [Hybrid AI Data Flow](Hybrid-AI-Data-Flow) ·
> [n8n Workflows](n8n-Workflows) ·
> [Evaluation & Benchmarks](Evaluation-and-Benchmarks) ·
> [Security & Threat Model](Security-and-Threat-Model) ·
> [Demo & Deployment](Demo-and-Deployment).

## Architecture visualization (v1.0.0)

![End-to-end architecture and trust boundaries](https://raw.githubusercontent.com/SergeyGer/PrivateVault-CFO/main/docs/architecture/end-to-end-architecture.png)

*Editable SVG: [end-to-end-architecture.svg](https://raw.githubusercontent.com/SergeyGer/PrivateVault-CFO/main/docs/architecture/end-to-end-architecture.svg).*

Real n8n editor screenshots (local loopback instance; no external n8n access):

| PVC_Workflow_A_Ingestion | PVC_Workflow_C_Advice |
| --- | --- |
| ![n8n PVC_Workflow_A_Ingestion](https://raw.githubusercontent.com/SergeyGer/PrivateVault-CFO/main/docs/architecture/n8n-workflow-a-ingestion.png) | ![n8n PVC_Workflow_C_Advice](https://raw.githubusercontent.com/SergeyGer/PrivateVault-CFO/main/docs/architecture/n8n-workflow-c-advice.png) |

Capture notes and trust-boundary key: [docs/architecture/README.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/architecture/README.md).

PrivateVault CFO keeps financial records local and separates the system that
computes from the system that may disclose.

## Trust boundaries

```text
Browser (127.0.0.1) -> API (ledger, engine, compiler, ingestion, RAG)
                         |-> PostgreSQL (authoritative ledger + gateway DB)
                         |-> masking-api (extraction, OCR, tokens, vault)
                         |-> Qdrant (masked chunks and embeddings only)
                         |-> privacy-gateway (separate service and DB)
                                |-> egress-proxy -> allowlisted provider
```

* **Local by default.** The default profile is `local_only` with the
  deterministic mock/replay provider; cloud is disabled unless explicitly
  enabled.
* **Construct, not redact.** The privacy compiler builds a fresh typed DTO from
  an allowlist; the gateway independently validates schema, policy, consent,
  destination, freshness, disclosure budget and, since rc.3, high-risk
  disclosure risk before egress.
* **AI proposes; code verifies.** Model output is typed JSON validated against a
  proposal schema and recalculated locally. No model output can execute a
  payment, trade or account change.
* **Ledger is authoritative.** Qdrant is a rebuildable local index of masked
  text; it never computes balances.
* **Separate gateway.** The Financial Privacy Gateway has its own service,
  image and database, with no ledger or token-vault access.

## rc.4 additions

* **RAG evidence/abstention gate (RAG-HARD-01, PASS).** `pvcfo/rag/gate.py` is
  shared by the held-out harness and runtime; it validates relevance, metadata,
  source identifiers, workspace/profile isolation, required entities and target
  document kind, and returns explicit `SUPPORTED`, `NOT_FOUND`,
  `REQUIRES_CLARIFICATION` or `INSUFFICIENT_EVIDENCE` statuses. It never uses
  LLM confidence or fabricates citations. Frozen 235 held-out queries (177
  answerable/58 unanswerable) plus a separate 58-question unanswerable set;
  BGE-M3 primary: Tx R@10 1.000000, Doc R@10 0.994350, precision
  0.988701/0.985876, detection 1.000000, false abstention 0.000000, false
  citations 0, cross-profile 0, oracle 120/120. `POST /v1/rag/answer` exposes
  the same decision. Limits: authoring bias, three `FX Transfer` extra-citation
  queries and one German document-recall miss.
* **Arm E completion (PV-1302, PASS).** 3/3 held-out repeats, 120/120 E and F
  each, combined utility 0.867361, validity 0.469444, failures 0, outbound
  leakage 0, response leakage 192; 7B post-selection reference (12 attempted,
  9 complete, 3 parse errors). Selected model remains 3B.
* **Version metadata.** `pyproject.toml` and `pvcfo/__init__.py` report
  `1.0.0rc4`; evidence labels use `v1.0.0-rc.4`. The rc.4 release tag
  `v1.0.0-rc.4` is published (tested runtime/provenance commit `816a6e6`).

## rc.3 additions (retained)

* **Disclosure-risk gate (PV-1203).** `pvcfo/privacy/risk.py` plus frozen
  `pv-risk-v1` thresholds; compiler hook and gateway deny-before-budget with
  audit. Held-out 16/16 high-risk combinations denied, 17/17 ordinary allowed,
  0 false denials. Policy heuristic, not an anonymity proof. AC-10 continues to
  cite this retained evidence.
* **Extended retrieval (PV-1205).** 180-question v2 set, 203 docs/448 chunks
  including 5 scanned statements and 14 receipts, 0 skipped; historical, with
  lower precision and 0/9 unanswerable abstention. RAG-HARD-01 supersedes it as
  the rc.4 release gate.
* **Security remediation.** Salt rotation, account-number detector, secret scan;
  rc.4 rotates the N8N owner password and removes the obsolete salt backup.

## Cloud path

OpenRouter is the hybrid default; DeepSeek direct is preserved. The key is
injected only into `privacy-gateway`. The request carries explicit provider
routing (`only=["azure"]`, `allow_fallbacks=false`, `require_parameters=true`,
`zdr=true`, `data_collection="deny"`) and strict structured outputs. The rc.4
owner-attested signed evidence confirms the **dedicated PrivateVault CFO
project-key Guardrail Policy in the existing Default Workspace** (not a
workspace-wide default; global account privacy unchanged). App request config
passes; target inference key's effective `zdr_required` is **true for all five
groups** (API-verified 2026-12-25T08:49Z); paid/free training disabled; the two
approved models are available through Azure. Final read-only verification is
`ready_for_closure` / `owner_attested_ready`; PV-1301 is **PASS**; residual
USD 0.01252510 accepted as documented unresolved. No account-wide claim is made.

## Network model

Compose uses an internal backend network, a NAT-disabled relay edge and a
proxy-only egress network. rc.4 active egress checks passed 107/107, redirect
16/16 and isolated nftables netns 8/8. The host firewall is **not applied** and
no host change was made.

## References

* [docs/architecture.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/architecture.md)
* [docs/privacy-gateway.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/privacy-gateway.md)
* [docs/rag-hard-gate.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/rag-hard-gate.md)
* [ADR-002](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/adr/ADR-002-separate-compiler-gateway-local-default.md)
* [ADR-008](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/adr/ADR-008-risk-gate-threshold-freeze.md)
* [ADR-009](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/adr/ADR-009-retrieval-v2-ocr-coverage.md)
