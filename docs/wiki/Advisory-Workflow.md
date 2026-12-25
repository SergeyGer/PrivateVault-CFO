# Advisory Workflow — PVC_Workflow_C_Advice

**Purpose:** accept an advisory request over a webhook, validate it, enforce the
consent gate, and run local-only or consent-gated hybrid advice through the
local API. **Local-only is the default.** n8n calls only the local API; the
Financial Privacy Gateway is a **separate service** and is not an n8n node.

**Export:** [`workflows/n8n/pvcfo_workflow_c_advice.json`](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/workflows/n8n/pvcfo_workflow_c_advice.json)
· **Screenshots:** [compact overview](https://raw.githubusercontent.com/SergeyGer/PrivateVault-CFO/main/docs/screenshots/n8n/workflow-c-advice-overview-compact.png) · [full overview 3840×2160](https://raw.githubusercontent.com/SergeyGer/PrivateVault-CFO/main/docs/screenshots/n8n/workflow-c-advice-overview.png) · [compact detail](https://raw.githubusercontent.com/SergeyGer/PrivateVault-CFO/main/docs/screenshots/n8n/workflow-c-advice-detail-compact.png) · [full detail](https://raw.githubusercontent.com/SergeyGer/PrivateVault-CFO/main/docs/screenshots/n8n/workflow-c-advice-detail.png)
· [capture notes](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/screenshots/n8n/README.md).

![PVC_Workflow_C_Advice overview](https://raw.githubusercontent.com/SergeyGer/PrivateVault-CFO/main/docs/screenshots/n8n/workflow-c-advice-overview-compact.png)

## Trigger and input contract

`POST /webhook/pvcfo/advice` (JSON, `responseMode: responseNode`, loopback
only; local API still enforces its service token). Fields:

| Field | Required | Rules |
| --- | --- | --- |
| `intent` | yes | non-empty string (typed advisory intent) |
| `mode` | no | `local_only` (default), `strict_hybrid`, `controlled_hybrid`; unknown → 400 |
| `consent_token` | only for hybrid | caller-supplied preview-issued token; workflow never mints consent |
| `question` | no | optional local question; kept local by the API; never sent to a cloud provider |
| `params` | no | typed parameters validated by the local API |

## Node-by-node

1. **Advice Webhook** — receives JSON; delegates response to a Respond node.
2. **Normalize Input** — projects fields and defaults `mode` to `local_only`.
3. **Input Valid?** — enforces non-empty `intent` and a known mode; false → **Respond Invalid** (HTTP 400 `INVALID_REQUEST`, `run_id: null`).
4. **Hybrid Consent Present?** — `true` when mode is `local_only` **or** a caller-supplied `consent_token` is non-empty. For `local_only`, no DTO/consent/token is created; no provider call is possible. For hybrid without a token, `false` → **Respond Consent Required** (HTTP **403** `{run_id: null, status: "CONSENT_REQUIRED", degraded: false, mode, answer: null, ...}`); the API is not called and **no hybrid processing occurs**.
5. **Preview Advice** — `POST {PVC_FO_API_URL}/v1/advice/preview` with `{intent, question?, params, mode, grant_consent: false}` + service bearer. `grant_consent:false` means the workflow never mints consent for the caller; any preview error → **Respond Preview Error** (clean error body, API status or 502).
6. **Preview OK?** — non-2xx → preview error; otherwise continue.
7. **Build Run Request** — constructs the `/v1/advice/runs` body. If preview reports `local_only_required: true` (e.g. required coarse feature unavailable or risk/policy conditions), the workflow **downgrades to `local_only` and drops the caller token** (fail-safe). Otherwise it passes the caller's consent token for permitted hybrid runs and deliberately omits its own preview_id so the API validates the token's claims directly.
8. **Create Advice Run** — `POST {PVC_FO_API_URL}/v1/advice/runs` with `Idempotency-Key` derived from the n8n execution id; bounded retries; error → **Respond Run Error**.
9. **Run OK?** — non-2xx → run error; otherwise continue.
10. **Summarize Run** — projects `{run_id, status, degraded, mode, answer, audit_url, http_status}`.
11. **Respond Run Result** — returns JSON with `http_status` (201 new run, 200 replay, 4xx/5xx relayed, 502 transport failure); errors add `error`, `answer`/`audit_url` may be null.

## Local-only default and consent explanation

* Default `mode` is `local_only`. The workflow calls the local API preview/run;
  the API builds a local snapshot, optional masked RAG evidence, deterministic
  calculations/answer and a local audit event. No DTO, consent token or provider
  egress is created.
* **Hybrid requires explicit consent.** A caller must first obtain a consent
  token from an authorised preview with explicit consent; the workflow only
  forwards it. Without a token, the n8n consent gate returns `CONSENT_REQUIRED`
  before calling the hybrid API. The token requirement applies to **every**
  hybrid request, whether it comes through this workflow or directly to the
  local API.
* **Defence in depth:** even with a token, the gateway independently validates
  signed consent claims, policy, DTO schema, disclosure budget and risk, and
  fails closed before egress. This validation runs independently of n8n and is
  not conditional on Workflow C being used. The workflow's
  `local_only_required` downgrade is an additional fail-safe, not the only
  privacy control.
* **Pre-egress vs post-egress:** a gateway denial before approval makes no
  provider call and reserves no disclosure. Once approved, the gateway reserves
  budget before the call; a provider failure or invalid proposal is post-egress
  and may follow an already-sent approved DTO and an already-reserved disclosure.
* n8n never sees the OpenRouter key and has no provider egress; the gateway is a
  separate service. The local-only path is **not** a degraded state; it is the
  documented default.

## Success / rejection / error paths

| Outcome | Where | HTTP / status |
| --- | --- | --- |
| Local-only success | API preview/run; no DTO/consent | 201/200 with `mode: local_only`, local answer, audit URL |
| Consent-gated hybrid success | preview → run → gateway allows → schema/validator accepts/recalculates | 201/200 with `mode` hybrid, answer, audit URL; gateway audit + API audit |
| Missing/invalid consent | `Hybrid Consent Present?` false | **403** `CONSENT_REQUIRED`, no API call, no hybrid processing |
| Invalid input | `Input Valid?` false | **400** `INVALID_REQUEST` |
| Preview error | API 4xx/5xx / transport | API status or 502, `ERROR` body; no run |
| Local-only required / downgrade | preview indicates; run downgraded | `local_only` run; caller token dropped |
| Gateway denial / budget / policy (pre-egress) | gateway `DENIED` | no provider call, no DTO sent, no disclosure reserved; reason codes + audit |
| Provider failure / invalid proposal (post-egress) | gateway `DEGRADED_LOCAL` / `REJECTED_RESPONSE`; API local validator | approved DTO may already have been sent and budget already reserved; local fallback/rejection; reason codes; disclosure not undone |
| Run error | API 4xx/5xx / transport | API status or 502; `run_id` when known |

## Retry and timeout policy

* Built-in HTTP retries: bounded (`retryOnFail`, `maxTries: 3`, 1 s backoff);
  HTTP nodes use `neverError:true`, `fullResponse:true`,
  `onError:continueRegularOutput`, so failures reach clean Respond nodes.
* No polling loop in Workflow C; the run is synchronous from n8n's perspective
  (API/gateway timeouts and provider circuit/retry policy live in the local
  services). Workflow execution timeout 300 s; n8n container timeout 360 s.
* `Idempotency-Key` on run creation prevents duplicate runs on retry; `local_only`
  is used whenever hybrid conditions are unmet.

## Output contract

```json
{
  "run_id": "run-...",
  "status": "completed",
  "degraded": false,
  "mode": "local_only",
  "answer": {},
  "audit_url": "/v1/audit/run-...",
  "http_status": 201
}
```

`CONSENT_REQUIRED` response has `run_id: null`, `status: "CONSENT_REQUIRED"`,
`degraded: false`, mode from input, `answer: null` (plus error/audit-reference
fields as emitted). `answer` and `audit_url` may be null on errors.

## Privacy restrictions

* Synthetic data only; no real financial data or credentials.
* The question is local context only; no raw statement, identifier, merchant
  text or exact balance is sent to a cloud provider. Only typed, coarse features
  cross the gateway boundary.
* n8n payload persistence disabled (success/error execution data off, manual
  and progress off, redaction all); HTTP nodes only to the local API; no cloud
  credentials; n8n loopback-only; editor never exposed.
* The gateway — not n8n — is the provider-egress control point; the API never
  holds the provider key; provider output is untrusted and locally validated.

**Caveats:** screenshots are real local editor captures; the generic "Personal"
workspace label/avatar initials are visible. n8n `CONSENT_REQUIRED` refusal is
not a substitute for gateway policy enforcement. See [n8n Workflows](n8n-Workflows),
[Financial Privacy Gateway](Financial-Privacy-Gateway),
[Hybrid AI Data Flow](Hybrid-AI-Data-Flow), and
[docs/n8n-workflows.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/n8n-workflows.md).
