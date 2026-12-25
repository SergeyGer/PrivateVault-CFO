# Hybrid AI Data Flow

This page explains the protection mechanism for financial data in the hybrid
path. **AI proposes. Code verifies. Privacy policies enforce.** Local-only is
the default; hybrid requires explicit consent and passes independent gateway
controls before any provider egress.

![Hybrid AI data flow — consent-gated financial reasoning](https://raw.githubusercontent.com/SergeyGer/PrivateVault-CFO/main/docs/architecture/hybrid-ai-data-flow.png)

*Editable source:* [hybrid-ai-data-flow.svg](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/architecture/hybrid-ai-data-flow.svg)
· *Full system context:* [System Architecture](System-Architecture)
· *Capture/caveat notes:* [docs/architecture/README.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/architecture/README.md).

## Actual sequence (v1.0.0)

1. **User submits a financial question** — UI Advisor, optionally via n8n
   Workflow C; typed intent + validated parameters; synthetic data in the demo.
2. **Local API retrieves relevant data** — ledger snapshot, deterministic
   calculations and masked RAG evidence; raw records remain local.
3. **Deterministic engine prepares financial calculations** — numbers, bands and
   risk context computed in code; no LLM arithmetic; local-only is the default.
4. **Privacy Compiler builds a typed, coarse-grained DTO** — allowlisted fields
   only (calculations, bands, risk context, purpose, destination); consent
   preview + signed consent claims; no raw statements, identifiers or exact
   balances.
5. **Financial Privacy Gateway checks** — consent, policy, DTO schema,
   disclosure budget and risk; atomic disclosure reservation; fails closed
   before any egress (`DENIED` → reason codes, no provider call). The gateway is
   a separate service with its own DB; no ledger/vault access; provider key only
   in this process.
6. **Egress Proxy** — only after approval; CONNECT hostname allowlist; only the
   gateway has the provider egress path.
7. **Cloud LLM returns a structured proposal** — OpenRouter/approved Azure
   routes; provider output is untrusted; key-scoped ZDR; no account-wide claim.
8. **Local validation** — gateway response schema validation and retries/circuit
   rules; then API deterministic validator checks IDs, ranges and allocation
   constraints and recalculates locally; accept / reject / degrade to local-only.
9. **Deterministic engine produces or validates the final answer** — accepted
   numbers only; rejected proposals are never treated as truth; local calculation
   remains authoritative.
10. **Audit trail** — API decision event + gateway hash-chained audit: digests,
    provider/model, fallback, budget use, reason codes; no raw provider body in
    the API audit.

## Refusal and safe fallback

The refusal/local-only path is triggered when consent is missing or invalid, a
required feature is unavailable, a policy/schema/risk check fails, the
disclosure budget is exhausted, or the provider errors. In that case **no DTO
leaves the private environment and no disclosure is reserved**; the API returns
a local-only answer with reason codes and records the refusal. The deterministic
engine still produces validated local calculations. Workflow C's
`Hybrid Consent Present?` gate and the gateway's independent checks are both
required for a hybrid call.

## Two independent consent checks

* **n8n Workflow C** refuses hybrid preview/run when the caller does not supply
  a consent token (`403 CONSENT_REQUIRED`, no hybrid processing) and downgrades
  to `local_only` if a preview says local-only is required. It never mints
  consent (`grant_consent:false`).
* **Financial Privacy Gateway** independently verifies signed consent claims
  (TTL, policy/digest binding) and policy/schema/budget/risk before egress, even
  when a workflow or direct caller supplies a token.

## What is claimed — and not claimed

* ZDR request configuration is API/gateway-verified; guardrail scope, Safety
  Retention/logging, inheritance and key exclusivity are owner-attested where
  not API-visible (no Management Key). The guarantee is **key-scoped**.
* **No account-wide ZDR, independent audit, absolute anonymity or absolute
  confidentiality claim.** The risk evaluation is a policy heuristic on
  synthetic fixtures, not an anonymity/differential-privacy proof.
* Mock/replay is the default; no live cloud calls were made for v1.0.0.
  Historical live evidence is under `evidence/v1.0.0-rc.2/` and
  `evidence/v1.0.0-rc.3/`; the residual USD 0.01252510 is accepted as documented
  unresolved.

See [Financial Privacy Gateway](Financial-Privacy-Gateway),
[Security & Threat Model](Security-and-Threat-Model),
[docs/privacy-gateway.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/privacy-gateway.md)
and [docs/architecture.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/architecture.md).
