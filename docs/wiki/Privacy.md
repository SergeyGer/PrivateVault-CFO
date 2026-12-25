# Privacy

> **Accuracy note:** a consent token is required for every hybrid request;
> gateway validation is independent of n8n. Pre-egress denial reserves no
> disclosure; post-egress provider failure/invalid proposal can fall back/reject
> only after budget reservation and possible DTO transmission, and does not undo
> disclosure. See [Financial Privacy Gateway](Financial-Privacy-Gateway) and
> [Hybrid AI Data Flow](Hybrid-AI-Data-Flow).

> Gateway boundaries, consent, budget and validation: [Financial Privacy Gateway](Financial-Privacy-Gateway) ·
> [Hybrid AI Data Flow](Hybrid-AI-Data-Flow).

PrivateVault CFO is designed so that raw statements, identifiers, merchant text
and exact balances never go to a cloud provider. Only typed, coarse features
constructed by the compiler may cross the gateway.

## Privacy pipeline

1. **Local ingestion.** PDFs/scans/receipts/CSV are parsed and OCRed locally;
   deterministic masking tokens replace identifiers.
2. **Compiler.** Builds a fresh DTO from an allowlist of typed fields (bands,
   enums, scenario IDs). It never redacts a document and never forwards free
   text, names, account numbers or exact amounts.
3. **Consent.** The user sees the exact preview (features, destination, policy
   digest, budget) and grants a short-lived consent bound to the DTO, snapshot
   and policy digests.
4. **Gateway.** Separately validates schema, policy, consent, TTL, destination,
   disclosure budget and the rc.3 risk gate; fails closed on any failure.
5. **Local validation.** Any returned proposal is schema-checked and recalculated
   locally; no external action is possible.

## rc.3 risk gate (PV-1203)

Frozen `pv-risk-v1` thresholds (config SHA-256 `ce397c05…`, frozen
2026-12-24T12:46:10Z) detect known-anchor reconstruction, narrow-band+anchor
combinations, differencing and cross-request linkability before budget/provider
calls. Held-out evidence: 16/16 high-risk combinations denied (4/4 per class),
17/17 ordinary requests allowed, 0 false denials, `policy_relaxed=false`, audit
chain valid. Known-anchor approved mean error 3.0087 pp vs the ST-11 baseline
3.7589 pp; linkability top-1 0.3333 after gate. Budget concurrency: 10 requests
→ 5 allowed/5 denied, overspend 0; restart preserved the budget; mock arm D
utility unchanged.

**This is a calibrated policy heuristic, not an anonymity, unlinkability or
differential-privacy proof.** The held-out suite is synthetic and small (N=16).

## Disclosure budget and retention

* 5 distinct DTOs per profile/purpose per rolling 24 h; repeated identical DTOs
  reuse the record; requests are atomically reserved.
* Captures are local, 24 h TTL, mode 0600, redacted headers; not
  application-encrypted.
* Audit chains are tamper-evident, not immutable against a host administrator.
* Masking salt was rotated in rc.3 (fingerprints
  `033db5b2b7c5d3d8` → `50205bab5ed7b0dd`); in rc.4 the obsolete old-salt
  backup was validated (101/101 docs, 210/210 chunk hashes, 4/4 identifier
  hashes, audit valid, isolated restore test) and securely removed. The active
  salt remains `50205bab5ed7b0dd`; historical audit events remain valid.

## OpenRouter account caveat

The application-side request config passes (allowlist
`openai/gpt-4.1-mini, openai/gpt-4.1-nano`, provider `azure`, `zdr=true`,
`data_collection=deny`, `allow_fallbacks=false`, `prompt_logging=false`,
`safety_retention=false`). But account verification is **FAIL/BLOCKED**:
`OPENROUTER_MANAGEMENT_KEY` is absent and the account key info reports
`zdr_required=true` for all five groups and `free_model_training_disabled=true`
(API-verified 2026-12-25T08:49Z); paid training is disabled; `/models/user`
returns exactly the two approved models and Azure routes are available. The
owner reports the dedicated `PrivateVault-CFO-Privacy` guardrail in the Default
Workspace, Safety Retention exceptions off, logging/Broadcast off and exclusive
key use; key exclusivity is owner-confirmed. The signed owner evidence (2026-12-25T09:30:17.963Z; all 8 confirmations
supplied) confirms the guardrail, Safety Retention exceptions off,
logging/Broadcast/data-use discount off, prompt publication off, inheritance
and exclusive account/key use; final read-only verification is
`ready_for_closure` / `owner_attested_ready` and PV-1301 is **PASS**. The rc.3
residual USD 0.01252510 is reviewed and accepted as documented unresolved. No
Management Key was required for this sanitized path and no account-wide ZDR
claim is made.

## References

* [docs/privacy.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/privacy.md)
* [docs/privacy-gateway.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/privacy-gateway.md)
* [docs/risk-evaluation.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/risk-evaluation.md)
* [OpenRouter privacy evidence](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/evidence/v1.0.0-rc.4/security/openrouter_privacy.json)
