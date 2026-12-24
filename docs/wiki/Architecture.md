# Architecture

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

## rc.3 additions

* **Disclosure-risk gate (PV-1203).** `pvcfo/privacy/risk.py` plus frozen
  `pv-risk-v1` thresholds; compiler hook and gateway deny-before-budget with
  audit. Held-out 16/16 high-risk combinations denied, 17/17 ordinary allowed,
  0 false denials. Policy heuristic, not an anonymity proof.
* **Extended retrieval (PV-1205).** 180-question v2 set, 203 docs/448 chunks
  including 5 scanned statements and 14 receipts, 0 skipped.
* **Local LLM pilot (PV-1204).** 3B dev pilot selected; full 120-task run is
  incomplete (1/3 repeats).
* **Version metadata.** `pyproject.toml` and `pvcfo/__init__.py` report
  `1.0.0rc3`; evidence labels use `v1.0.0-rc.3`.

## Cloud path

OpenRouter is the hybrid default; DeepSeek direct is preserved. The key is
injected only into `privacy-gateway`. The request carries explicit provider
routing (`only=["azure"]`, `allow_fallbacks=false`, `require_parameters=true`,
`zdr=true`, `data_collection="deny"`) and strict structured outputs. The
account/guardrail must itself be ZDR-only; rc.3 account verification is
FAIL/BLOCKED, so no ZDR-only claim is made.

## Network model

Compose uses an internal backend network, a NAT-disabled relay edge and a
proxy-only egress network. Active egress checks passed 107/107, redirect 16/16
and isolated nftables netns 8/8. The host firewall is **not applied**.

## References

* [docs/architecture.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/architecture.md)
* [docs/privacy-gateway.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/privacy-gateway.md)
* [ADR-002](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/adr/ADR-002-separate-compiler-gateway-local-default.md)
* [ADR-008](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/adr/ADR-008-risk-gate-threshold-freeze.md)
* [ADR-009](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/adr/ADR-009-retrieval-v2-ocr-coverage.md)
