# Hybrid AI Data Flow

This page explains the protection mechanism for financial data in the hybrid
path. **AI proposes. Code verifies. Privacy policies enforce.** Local-only is
the default; hybrid requires a consent token for **every** hybrid request and
passes independent gateway controls before any provider egress. Pre-egress
denial and post-egress fallback have different disclosure consequences.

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
   disclosure budget and risk; fails closed before any egress. A pre-egress
   `DENIED` returns reason codes with no provider call, no DTO sent and no
   disclosure reserved. If approved, the gateway reserves disclosure budget
   atomically **before** calling the provider; the approved DTO may then already
   have left. The gateway is a separate service with its own DB; no ledger/vault
   access; provider key only in this process. Its checks apply independently of
   n8n and to every hybrid request (n8n or direct caller).
6. **Egress Proxy** — only after approval; CONNECT hostname allowlist; only the
   gateway has the provider egress path.
7. **Cloud LLM returns a structured proposal** — OpenRouter/approved Azure
   routes; provider output is untrusted; key-scoped ZDR; no account-wide claim.
8. **Local validation** — gateway response schema validation and retries/circuit
   rules; then API deterministic validator checks IDs, ranges and allocation
   constraints and recalculates locally; accept / reject / degrade to local-only.
   A provider failure (`DEGRADED_LOCAL`) or malformed/schema/semantic-invalid
   proposal (`REJECTED_RESPONSE`) is a **post-egress** outcome: the approved DTO
   may already have been sent and the disclosure budget was already reserved.
9. **Deterministic engine produces or validates the final answer** — accepted
   numbers only; rejected proposals are never treated as truth; local calculation
   remains authoritative.
10. **Audit trail** — API decision event + gateway hash-chained audit: digests,
    provider/model, fallback, budget use, reason codes; no raw provider body in
    the API audit.

## Pre-egress denial vs post-egress fallback

These are different outcomes and must not be conflated.

**Pre-egress denial — no provider call, no disclosure reserved.** Missing or
invalid consent, policy/schema/risk failure, destination denial, or disclosure
budget exhaustion before approval returns `DENIED` with reason codes. **No DTO
leaves the private environment and no disclosure budget is reserved**; the API
returns a local-only answer and records the refusal. Workflow C's
`Hybrid Consent Present?` gate and its `local_only_required` fail-safe downgrade
can also stop a hybrid run before any gateway request.

**Post-egress fallback/rejection — disclosure may already have happened.** Once
the gateway approves, it reserves disclosure budget atomically and then calls
the provider; the approved DTO may already have been sent. A provider timeout,
unavailable/429/5xx/error (`DEGRADED_LOCAL`, including circuit-open after
reservation) or a malformed/schema/semantic-invalid proposal
(`REJECTED_RESPONSE`) therefore falls back to local reasoning or rejects and
recalculates locally **after the disclosure was counted**. The API records
reason codes and audit; local fallback is not a claim that nothing was
disclosed, and it does not undo or refund the disclosure. A circuit-open
short-circuit can occur after reservation with no provider attempt; it is still
a post-approval outcome, not a pre-egress denial.

The deterministic engine always produces validated local calculations; provider
output is never treated as truth.

## Two independent consent checks

* **n8n Workflow C (optional orchestration)** refuses hybrid preview/run when
  the caller does not supply a consent token (`403 CONSENT_REQUIRED`, no hybrid
  processing) and downgrades to `local_only` if a preview says local-only is
  required. It never mints consent (`grant_consent:false`). This gate is an
  additional control, not a requirement for the gateway to run.
* **Financial Privacy Gateway** independently verifies signed consent claims
  (TTL, policy/digest binding) and policy/schema/budget/risk before egress. It
  does so for **every hybrid request** — whether invoked through n8n or directly
  — and its validation is independent of n8n. A missing/invalid token is a
  pre-egress denial; a provider failure or invalid proposal after approval is a
  post-egress fallback/rejection.

## What is claimed — and not claimed

* ZDR request configuration is API/gateway-verified; guardrail scope, Safety
  Retention/logging, inheritance and key exclusivity are owner-attested where
  not API-visible (no Management Key). The guarantee is **key-scoped**.
* **No account-wide ZDR, independent audit, absolute anonymity or absolute
  confidentiality claim.** The risk evaluation is a policy heuristic on
  synthetic fixtures, not an anonymity/differential-privacy proof.
* **Post-egress fallback is not a no-disclosure guarantee.** A provider failure
  or invalid proposal can happen after the approved DTO was sent and the
  disclosure budget was reserved; the disclosure is not undone.
* Mock/replay is the default; no live cloud calls were made for v1.0.0.
  Historical live evidence is under `evidence/v1.0.0-rc.2/` and
  `evidence/v1.0.0-rc.3/`; the residual USD 0.01252510 is accepted as documented
  unresolved.

See [Financial Privacy Gateway](Financial-Privacy-Gateway),
[Security & Threat Model](Security-and-Threat-Model),
[docs/privacy-gateway.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/privacy-gateway.md)
and [docs/architecture.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/architecture.md).
