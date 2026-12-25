# Financial Privacy Gateway

The **Financial Privacy Gateway (FPG)** is a separate, isolated FastAPI service
that is the only process allowed to send approved typed DTOs to an external model
provider. It has its own database and **no access to the ledger database, token
vault or raw documents**. It validates consent, policy, DTO shape, disclosure
budget and risk independently of the API/compiler, then captures the exact
outbound request for local inspection.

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
4. Atomic disclosure-budget reservation; window/request limits.
5. Only if all pass: egress through the hostname allowlist to the selected
   provider. Denial → no provider call, reason codes, audit event.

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
