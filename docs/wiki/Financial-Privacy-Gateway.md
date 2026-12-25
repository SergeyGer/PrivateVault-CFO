# Financial Privacy Gateway

The **Financial Privacy Gateway (FPG)** is a separate, isolated FastAPI service
that is the only process allowed to send approved typed DTOs to an external model
provider. It has its own database and **no access to the ledger database, token
vault or raw documents**. It validates consent, policy, DTO shape, disclosure
budget and risk independently of the API/compiler and independently of n8n, then
captures the exact outbound request for local inspection. A signed consent token
is required for **every** hybrid request — whether n8n or a direct caller invokes
the API.

Architecture and exact sequence:
[System Architecture](System-Architecture) ·
[Hybrid AI Data Flow](Hybrid-AI-Data-Flow) ·
[Privacy Gateway docs](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/privacy-gateway.md).

## Components

* **Privacy Compiler (inside the local API)** — sees the local snapshot; builds
  a fresh typed, coarse-grained DTO from a versioned allowlist: calculations,
  bands, risk context, purpose and destination. It never redacts a document and
  never passes free text; raw statements, identifiers, merchant text and exact
  balances are excluded. It prepares the consent preview and signed consent
  claims.
* **Gateway (separate service, own DB)** — validates signed consent claims,
  policy digest, DTO allowlist/schema, destination, request freshness and
  disclosure budget/risk; fails closed before egress; reserves disclosure
  atomically; validates provider response schema; records decisions and audit.
* **Gateway DB & audit head** — consents, decisions, disclosure uses, budget
  locks, hash-chained policy events, audit head; separate from the ledger DB.
* **Egress proxy** — CONNECT hostname allowlist; only the gateway has the
  provider egress path; the API is separately allowed through the proxy only for
  allowlisted ECB market data.
* **Provider adapters** — mock (offline, deterministic), OpenRouter and
  DeepSeek; live calls require explicit live-cloud enablement, a key and a
  selected provider. OpenRouter uses a dedicated project key and approved Azure
  routes.
* **Capture** — exact outbound body + redacted headers with TTL, plus digest in
  audit; the API audit records digests and decision metadata, not raw provider
  bodies.
* **Local response validation** — gateway schema-checks the response; the API
  deterministic validator checks IDs/ranges/allocation constraints and
  recalculates. Invalid output is rejected or degraded to local-only. The
  provider response is never trusted as truth.

## Fail-closed checks before egress

1. Caller authentication/service token and signed consent token (short-lived,
   policy/digest bound).
2. Strict JSON parsing; DTO size/field allowlists; no raw PII/free text.
3. Policy/schema/destination allowlist; risk context; request freshness.
4. Disclosure-budget check window/request limits, then atomic reservation
   (after the preceding checks); a budget denial here is pre-egress.
5. Only if all checks pass: egress through the hostname allowlist to the
   selected provider. The approved DTO may then already be sent.

## Pre-egress denial vs post-egress fallback

* **Pre-egress denial (`DENIED`):** a consent, policy, schema, destination, risk
  or budget failure before approval returns reason codes with **no provider
  call, no DTO sent and no disclosure reserved**; the API returns a local-only
  answer and audit records the denial.
* **Post-egress fallback/rejection (`DEGRADED_LOCAL` / `REJECTED_RESPONSE`):**
  after approval the budget is reserved before the call, so the approved DTO may
  already have been sent. Provider timeout/unavailable/429/5xx/error (including
  circuit-open after reservation) falls back locally; a malformed, schema-invalid
  or semantically invalid proposal is rejected/recalculated locally. In both
  cases disclosure may already have occurred and remains reserved/audited — local
  fallback does not undo it. A circuit-open short-circuit may occur after
  reservation with no provider attempt, but it is still a post-approval outcome,
  not a pre-egress denial.
* n8n's `Hybrid Consent Present?` gate is an additional orchestration control;
  the gateway's consent/policy validation does not depend on n8n being used.

## Claims and claim scope (v1.0.0)

* **PV-1301 PASS:** 18/18 checks; **6 API/gateway-verified** (request config,
  effective key-scoped `zdr_required` true for all five model groups, paid/free
  training disabled, exact two-model allowlist with canonical slugs/Azure
  routes, gateway key match, no fallbacks) and **12 owner-attested** (dedicated
  `PrivateVault-CFO-Privacy` guardrail assigned directly to the target key, not
  workspace-wide; Safety Retention/logging/publication/inheritance/key
  exclusivity; exclusive account/key use). No Management Key was provided.
* **Guarantee scope is the dedicated project key only.** No account-wide ZDR,
  independent-audit or absolute-confidentiality claim is made; key-scoped API
  cannot prove absence of external use.
* **Residual USD 0.01252510** is accepted as documented unresolved.
* Mock/replay is the default; live cloud is disabled by default; no live calls
  were made for v1.0.0. Historical live evidence is under `evidence/v1.0.0-rc.2/`
  and `evidence/v1.0.0-rc.3/`.
* **Threats/residual risk:** owner-attested properties, key-scope limitations,
  risk heuristic (synthetic fixtures; not an anonymity/DP proof), host firewall
  not applied (pre-existing UFW), no independent audit. See
  [Security & Threat Model](Security-and-Threat-Model),
  [Known Limitations](Limitations) and
  [docs/risk-evaluation.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/risk-evaluation.md).

**Code layout:** `pvcfo/gateway/{app,service,store,validation,provider,capture,clock}.py`,
`pvcfo/privacy/*` (compiler/risk), `services/privacy-gateway/main.py`; evidence:
`evidence/v1.0.0-rc.4/security/openrouter_*`, `evidence/v1.0.0-rc.4/security/controls.json`.
