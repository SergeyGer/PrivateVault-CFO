# Local API contract (`/v1`) and UI data needs

All routes are same-origin under the FastAPI service.  The React UI is served
at `/`; `/api/v1` is **not** used.  JSON only unless stated.  The OpenAPI
document is exported to `docs/openapi.json` at build/check time (Swagger CDN is
never loaded).

## Authentication and transport

* Browser: `POST /v1/auth/login` sets `pvcfo_session` (HttpOnly, SameSite=Lax,
  Path=/) and `pvcfo_csrf` (readable, SameSite=Lax) cookies.  Cookie-authenticated
  mutating requests (`POST/PUT/PATCH/DELETE`) **must** send `X-CSRF-Token`
  matching the `pvcfo_csrf` cookie.  `GET` needs no CSRF header.
* Automation (n8n/scripts): `Authorization: Bearer <PVC_FO_API_TOKEN>`.  No CSRF
  required.  A service token only accesses the default workspace.
* Data endpoints return `401 {"error":{"code":"AUTH_REQUIRED",...}}` without
  auth.  Login errors are generic (`AUTH_INVALID`, 401, rate-limited).
* Errors: `{"error":{"code","message","details"}}` with stable codes.  422
  Pydantic errors are mapped to `VALIDATION_ERROR` with sanitized details.
* Security headers on all responses: CSP `default-src 'self'; script-src 'self';
  style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src
  'self'; font-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors
  'none'`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
  `Referrer-Policy: no-referrer`, `Permissions-Policy` minimal,
  `Cache-Control: no-store` on API responses.
* Demo mode (`PVC_FO_DEMO_MODE=true`): no uploads, no arbitrary imports, no
  live cloud, no benchmark/security run writes, no market refresh; fixed
  intents/scenarios allowed; quota `demo_rate_limit_per_minute`; read-only
  evidence.  `demo_mode` flag is returned everywhere relevant for the banner.
* Request limits: JSON bodies ≤ `request_max_bytes` (64 KiB); uploads ≤ 20 MB.
* The gateway runs separately at `PVC_FO_GATEWAY_URL`; the API proxies privacy
  inspector calls.  The browser never talks to the gateway directly.
* Mode flags: `mode` from `PVC_FO_MODE` (effective after
  `hybrid_enabled`); `hybrid_enabled`; `live_cloud_enabled`; `cloud_provider`
  (`mock` when live disabled); `profile`; `synthetic_data` (workspace flag).
  Mock provider must always be labelled `mock/replay` in UI and audit.

## Endpoint summary

| Method | Path | Purpose |
|---|---|---|
| GET | `/health/live` | liveness |
| GET | `/health/ready` | readiness + dependency checks |
| GET | `/v1/auth/session` | auth/session/feature flags |
| POST | `/v1/auth/login` | login (sets cookies) |
| POST | `/v1/auth/logout` | logout |
| GET | `/v1/accounts` | user accounts + balances + totals |
| GET | `/v1/overview` | dashboard aggregate |
| GET | `/v1/transactions` | filter/list local transactions |
| PATCH | `/v1/transactions/{id}` | category/counterparty/reference correction |
| GET | `/v1/ledger/snapshot` | snapshot + digest + balances/goals/holdings |
| GET | `/v1/fx` | latest FX rates + staleness |
| GET | `/v1/portfolio` | holdings/instruments/prices/allocation/FX exposure |
| GET | `/v1/goals` | goals + progress |
| POST | `/v1/goals` | create/update a goal (local admin) |
| GET | `/v1/imports` | recent import jobs |
| POST | `/v1/imports` | upload (multipart; 202 + job id) |
| POST | `/v1/automation/imports` | JSON base64 upload for n8n (202) |
| GET | `/v1/imports/{id}` | job + extracted rows + review reasons + evidence |
| POST | `/v1/imports/{id}/review` | approve/correct/reject/link |
| POST | `/v1/imports/{id}/retry` | retry failed/rejected job (re-queues) |
| GET | `/v1/documents/{id}/pages/{page}` | rendered page PNG / receipt image |
| GET | `/v1/documents/{id}/file` | original attachment download |
| GET | `/v1/advice/intents` | supported intents, modes, policy summary |
| POST | `/v1/advice/preview` | deterministic local answer + compiled features + consent token |
| POST | `/v1/advice/runs` | local or hybrid run (Idempotency-Key) |
| GET | `/v1/advice/runs` | recent runs |
| GET | `/v1/advice/runs/{id}` | run detail |
| GET | `/v1/advisor/routing` | deterministic routing policy, rules and examples |
| POST | `/v1/advisor/route` | classify a finance question and return its routing decision |
| GET | `/v1/audit` | audit event search |
| GET | `/v1/audit/verify` | hash-chain verification |
| GET | `/v1/audit/{correlation_id}` | trace for run/import id |
| GET | `/v1/privacy/status` | mode/policy/provider/budget/capture status |
| GET | `/v1/privacy/policies` | policy metadata/digests/destinations |
| GET | `/v1/privacy/decisions` | gateway decisions (local authorized) |
| GET | `/v1/privacy/decisions/{run_id}` | decision + actual outbound capture (authorized) |
| GET | `/v1/privacy/consents` | consent list |
| POST | `/v1/privacy/consents/{id}/revoke` | revoke a consent |
| POST | `/v1/scenarios` | deterministic scenario comparison |
| GET | `/v1/forecast` | local cash-flow forecast |
| GET | `/v1/benchmarks` | stored benchmark report |
| POST | `/v1/benchmarks/run` | run frozen mock/replay benchmark (local; blocked in demo) |
| GET | `/v1/security/controls` | stored ST-01..16 control matrix |
| POST | `/v1/security/controls/run` | run fixed negative controls (local; blocked in demo) |
| POST | `/v1/rag/search` | local retrieval diagnostics (masked results only) |
| GET | `/v1/market/status` | public market snapshot status/staleness |
| POST | `/v1/market/refresh` | refresh public rates (fixture/ecb; local, not demo) |
| GET | `/v1/demo/status` | synthetic/demo flags and restrictions |

## Response shapes (stable keys; extra keys allowed)

### Session / auth
`GET /v1/auth/session` → `200`:
```json
{"authenticated": true, "user": {"username": "admin", "actor": "local-user"},
 "workspace": {"id": "default", "name": "Personal", "base_currency": "EUR", "risk_profile": "conservative", "synthetic_data": true, "is_demo": false},
 "profile": "local", "mode": "local_only", "effective_mode": "local_only",
 "hybrid_enabled": false, "live_cloud_enabled": false, "cloud_provider": "mock",
 "provider_label": "mock/replay", "demo_mode": false, "csrf_token": "..."}
```
Unauthenticated → `200 {"authenticated": false, ...flags}` (no user/workspace).
`POST /v1/auth/login` body `{"username","password"}` → same shape as session +
sets cookies. `POST /v1/auth/logout` → `{ "authenticated": false }`.

### `/v1/accounts`
```json
{"accounts": [{"id":"...","name":"Nordbank Giro","kind":"asset","subtype":"checking","currency":"EUR","institution":"Nord Bank AG","asset_class":"cash","is_liability":false,"identifier_masked":"DE89 •••• •••• 7890","balance_minor":123456,"balance_base_minor":123456,"balance_display_minor":123456,"fx_rate":"1","fx_date":"2026-12-22","fx_stale":false}],
 "totals": {"assets_minor": 0, "liabilities_minor": 0, "net_worth_minor": 0, "base_currency": "EUR", "as_of": "2026-12-22", "stale": false, "warnings": []}}
```
Liabilities: `balance_minor`/`balance_base_minor` ledger-signed (negative when owed);
`balance_display_minor` positive amount owed.

### `/v1/overview`
```json
{"as_of":"2026-12-22","base_currency":"EUR","synthetic_data":true,
 "net_worth":{"amount_minor":0,"formatted":"0.00 EUR","stale":false},
 "assets":{"amount_minor":0,"formatted":"0.00 EUR"},
 "liabilities":{"amount_minor":0,"formatted":"0.00 EUR"},
 "liquid_funds":{"amount_minor":0,"formatted":"0.00 EUR"},
 "monthly_income":{"amount_minor":0,"formatted":"0.00 EUR"},
 "monthly_expenses":{"amount_minor":0,"formatted":"0.00 EUR"},
 "monthly_net_savings":{"amount_minor":0,"formatted":"0.00 EUR"},
 "savings_rate_pct": 0.0,
 "liquidity_runway_months": 12.0, "liquidity_runway_band": "gt_12_months",
 "cashflow":[{"month":"2026-01","income_minor":0,"expenses_minor":0,"net_minor":0}],
 "asset_allocation":[{"asset_class":"cash","value_minor":0,"share_pct":0.0}],
 "accounts":[ /* as /v1/accounts items */ ],
 "recurring":[{"merchant_key":"...","display_name":"...","category":"...","cadence":"monthly","average_amount_minor":0,"currency":"EUR","occurrence_count":0,"confidence":0.0,"status":"suspected","next_expected_date":"2027-01-05"}],
 "goals":[{"goal_id":"...","name":"...","target_amount_minor":0,"currency":"EUR","target_date":"2028-06-30","current_saved_minor":0,"monthly_contribution_minor":0,"share":0.0,"required_monthly_minor":0}],
 "data_freshness":{"fx_latest_date":"2026-12-22","fx_stale":false,"market_snapshot_date":"2026-12-22","market_stale":false,"last_import_at":"...","recurring_last_seen":"2026-11-30"},
 "warnings":["..."]}
```
Formatted values use `format_minor(minor, "EUR")` (e.g. `"1,234.56 EUR"`).

### `/v1/transactions`
Query: `account_id, category, date_from, date_to, q, limit (default 50, max 500), offset`.
Response:
```json
{"items":[{"id":"...","account_id":"...","account_name":"Nordbank Giro","booking_date":"2026-11-05","value_date":"2026-11-05","amount_minor":-24580,"currency":"EUR","amount_formatted":"-245.80 EUR","category":"groceries","category_label":"Groceries","counterparty_name":"Rheinmarkt","reference":"NB-2026-101","description":"Lastschrift","external_tx_id":"P01-CHK-000123","source_kind":"statement","document_id":"...","evidence_count":1,"category_source":"rule","category_confidence":0.95,"revision":1,"transfer_group_id":null}],
 "total": 3600, "limit": 50, "offset": 0}
```
`PATCH /v1/transactions/{id}` body `{category?, counterparty_name?, reference?, description?, reason?}`
→ updated item + `"revision"`; `422 IMMUTABLE_FIELD` for amount/date/account/currency;
`409` if changing to/from `transfer`/`opening_balance`; audit event.

### `/v1/imports`
`POST /v1/imports` multipart: `file`; optional `kind` (`statement|csv|receipt`),
`account_id`, `mapping` (JSON string for CSV), `auto_commit` (bool, default
settings). Header `Idempotency-Key` optional. Response `202`:
`{"job_id":"...","document_id":"...","status":"RECEIVED","created":true,"status_url":"/v1/imports/<id>"}`.
Same file sha → `202` with `created:false` and existing job status.
`POST /v1/automation/imports` body
`{"filename":"...","content_base64":"...","kind":"statement|csv|receipt","account_id":"...","mapping":{...},"auto_commit":true}`
→ same. Only `Authorization: Bearer` service token (or logged-in cookie) and
not demo. Max 20 MB decoded; notes: base64 inflation allowed.
`GET /v1/imports` → `{"items":[{"id","document_id","filename","kind","status","created_at","updated_at","error_code","review_reasons":[]}],"count":N}` newest first.
`GET /v1/imports/{id}` →:
```json
{"id":"...","document_id":"...","status":"REVIEW_REQUIRED","kind":"statement","created_at":"...","updated_at":"...",
 "error_code":null,"error_message":null,"auto_commit":true,
 "review_reasons":[{"code":"CLOSING_BALANCE_MISMATCH","message":"...","field":"closing_balance"}],
 "document":{"id":"...","filename":"...","mime_type":"application/pdf","size_bytes":12345,"sha256":"...","kind":"statement","template":"nordbank_giro","page_count":1,"confidence":0.99,"status":"REVIEW_REQUIRED","source_url":"/v1/documents/<id>/pages/1.png"},
 "statement":{"template":"nordbank_giro","account_ref_masked":"DE89 •••• •••• 7890","account_id":"...","currency":"EUR","period_start":"2026-01-01","period_end":"2026-01-31","opening_balance_minor":1234567,"closing_balance_minor":1098765,"balance_sign":1,"rows_count":9,"reconciliation_status":"mismatch","confidence":0.99,"computed_closing_balance_minor":1098760},
 "rows":[{"id":"...","row_index":0,"booking_date":"2026-01-05","value_date":"2026-01-05","amount_minor":-24580,"amount_formatted":"-245.80 EUR","currency":"EUR","counterparty":"Rheinmarkt","reference":"NB-2026-000101","external_tx_id":"NB-2026-000101","description":"Lastschrift","category":"groceries","category_label":"Groceries","category_confidence":0.95,"confidence":1.0,"status":"candidate","revision":1,"fingerprint":"...","evidence":{"page":1,"snippet":"05.01.2026 | ...","masked_snippet":"...","text_span_start":123,"text_span_end":234}}],
 "receipt":null,
 "transactions_committed":[],
 "index_status":"INDEX_PENDING",
 "result":{}}
```
For receipts `receipt` = `{merchant, date, total_minor, currency, reference, matched_transaction_ids:[...], linked_transaction_id}`; `rows` empty; `statement` null.
`POST /v1/imports/{id}/review` body:
`{"action":"approve|correct|reject|link","reason":"...","corrections":[{"row_id":"...","booking_date":"...", "value_date":"...", "amount":"-245.80"|"amount_minor":-24580, "currency":"EUR", "counterparty":"...", "reference":"...", "description":"...", "category":"...", "external_tx_id":"..."}], "account_id":"...", "opening_balance":"1234.56", "closing_balance":"...", "link_transaction_id":"..."}`
→ `200` with job detail; `409` for reconciliation mismatch/not reviewable; `422` bad correction. `correct` applies and re-evaluates (may auto-commit if now clean and `auto_commit`? Review approve semantics: `correct` re-evaluates and commits only if clean? To avoid accidental posting, `correct` re-evaluates and if clean and the action was correct? Let's define: `correct` applies corrections and re-evaluates; if clean and `auto_commit` is true it commits (and returns COMMITTED); caller can instead pass `action: approve` after corrections. Simpler deterministic rule: `correct` only updates and re-evaluates (never commits); `approve` commits if clean (and override low confidence); `reject`; `link` for receipts. UI uses correct → then approve. Document in contract. If `correct` results in clean, status becomes `RECONCILED`/`EXTRACTED`? Let's set status `REVIEW_REQUIRED` until approve; reasons recalculated. Or if clean, status `RECONCILED` and review can approve. Let's define: after correct, if clean → status `RECONCILED` (awaiting approve), else `REVIEW_REQUIRED`. Approve works from `REVIEW_REQUIRED` or `RECONCILED`. 
`POST /v1/imports/{id}/retry` → re-queue if FAILED/REJECTED (resets doc status RECEIVED, job RECEIVED, error cleared); response 202 job detail.
`GET /v1/documents/{id}/pages/{page}` → `image/png` (rendered at ~150 dpi for preview; receipt image original/PDF page); 404 if page out of range; CSV returns 404. Auth required.
`GET /v1/documents/{id}/file` → original bytes; `Content-Disposition: attachment; filename="<safe>"`; `X-Content-Type-Options: nosniff`; never inline HTML/SVG.

### Advice
`GET /v1/advice/intents`:
```json
{"intents":[{"id":"spending_summary","label":"Spending summary","description":"...","params":[{"name":"months","type":"integer","required":false,"default":3}],"modes":["local_only","strict_hybrid","controlled_hybrid"],"route":"sql"}],
 "modes":[{"id":"local_only","label":"Local Only","enabled":true,"requires_consent":false,"provider":"none"},{"id":"strict_hybrid","label":"Strict Hybrid","enabled":false,"requires_consent":true,"provider":"mock"}],
 "policy":{"strict_hybrid":{"policy_id":"strict_hybrid","policy_version":"1.0.0","policy_digest":"..."},"controlled_hybrid":{...}},
 "provider":{"name":"mock","label":"mock/replay","live":false},
 "horizons":[3,6,12,24],"scenario_ids":["BASE","INCOME_SHOCK",...]}
```
`POST /v1/advice/preview` body:
`{"intent":"goal_feasibility","question":"Can I reach my goal?","params":{},"mode":"strict_hybrid","grant_consent":true}`
- `params` per intent: `months` (1..12, default 3) for spending/recurring; `horizon_months` (3/6/12/24, default 6) for forecast/goal/portfolio; `goal_id` optional for goal; `scenario_ids` optional array; `question` optional free text (kept local, never sent).
- Response local-only:
`{"mode":"local_only","intent":"...","local_only":true,"local_only_required":false,"reasons":[],"routing":{"route":"sql","intent":"...","deterministic":true,"reasons":["intent:...","base_route:sql","mode:local_only_forbids_cloud","route:sql"],"data_sources":["ledger_sql","ledger_snapshot"],"local_rag_required":false,"cloud_allowed":false,"cloud_required":false,"fallback_route":"sql"},"snapshot_digest":"...","policy":null,"destination":null,"features":null,"feature_digest":null,"consent":null,"local_answer":{...},"warnings":[]}`
- Hybrid success:
`{"mode":"strict_hybrid","intent":"...","local_only":false,"local_only_required":false,"reasons":[],"routing":{"route":"cloud","intent":"...","deterministic":true,"reasons":["..."],"data_sources":["ledger_snapshot","engine_scenarios","privacy_filtered_typed_features"],"local_rag_required":false,"cloud_allowed":true,"cloud_required":true,"fallback_route":"engine"},"snapshot_digest":"...","policy":{"policy_id":"strict_hybrid","policy_version":"1.0.0","policy_digest":"..."},"destination":{"id":"mock","provider":"mock","label":"mock/replay","host":"mock-provider.local"},"purpose":"financial_advisory","features":{...dto...},"feature_digest":"...","feature_bytes":312,"preview_id":"...","consent":{"id":"...","token":"...","expires_at":"...","status":"active"},"disclosure":{"distinct_used":2,"limit":5,"window_hours":24,"would_be_new":true,"reused":false},"local_answer":{...},"warnings":[]}`
- Hybrid blocked (local-only required / hybrid disabled): `403 HYBRID_DISABLED` for disabled; for local-only required return `200` with `local_only:true, local_only_required:true, reasons:[{"code":"LIQUIDITY_NON_POSITIVE",...}], local_answer`, no consent. Gateway unavailable → `503 GATEWAY_UNAVAILABLE` (fail closed; local answer may still be in error details? UI can switch to local mode).
`local_answer` shape (also final run answer):
```json
{"headline":"...","summary":"...","metrics":[{"key":"net_worth","label":"Net worth","amount_minor":0,"currency":"EUR","formatted":"0.00 EUR"}],
 "tables":[{"title":"...","columns":[...],"rows":[[...]]}],
 "scenarios":[{"id":"BASE","metrics":{...}}],
 "recommendations":["..."],"assumptions":["..."],"limitations":["..."],
 "evidence":[{"kind":"transaction","id":"...","external_tx_id":"...","label":"...","date":"...","snippet":"..."}],
 "charts":[{"type":"cashflow","title":"...","series":[{"month":"2027-01","value_minor":0}]}]}
```

#### Deterministic routing (PV-1106)
Every preview/run response now includes an additive `routing` object:
`{"route":"sql|engine|local_rag|cloud","intent":"...","deterministic":true,"reasons":["..."],"data_sources":["ledger_sql","ledger_snapshot"],"local_rag_required":false,"cloud_allowed":false,"cloud_required":false,"fallback_route":"sql"}`.
- Route meanings: `sql` = reconciled ledger SQL/snapshot queries for balances, spending totals, recurring items and fees; `engine` = deterministic forecast/scenario/goal/FX/portfolio computations; `local_rag` = local masked evidence/explanation retrieval; `cloud` = optional reasoning layer under an explicit hybrid mode. Balance/fee/income questions that match none of the six advisory intents classify as the route-only intent `ledger_query` (route `sql`); `intent` values `evidence_retrieval` and `ledger_query` are route-only and are not accepted by `/v1/advice/preview` or `/v1/advice/runs`.
- `deterministic` is always `true`. Classification uses only fixed keyword/phrase/regex rules on the question plus the declared intent, mode and consent flags; no LLM, embedding or randomness is involved, and the question text is never sent to cloud.
- `cloud_allowed` is true only for cloud-eligible reasoning intents (`liquidity_forecast`, `goal_feasibility`, `portfolio_scenario`) when `mode` is `strict_hybrid`/`controlled_hybrid`, hybrid is enabled, consent is granted/allowed and policy does not require local-only. `cloud_required` is true only when `route` is `cloud`. In `local_only` mode both are always `false` and `route` is never `cloud`; if hybrid compilation requires local-only, preview returns the local route and no consent.
- `fallback_route` is the deterministic local route that produces the answer. Numeric values always come from `sql`/`engine`; a cloud route may add only validated proposals/narrative and never replaces the local numeric answer. The pre-existing privacy-compiled hybrid execution path is unchanged for compatibility; `routing` records the primary deterministic route and whether cloud reasoning is justified for the intent (`cloud_allowed`/`cloud_required`).
- The decision is persisted in the run's `gateway_meta.routing` (returned as `routing` by `GET /v1/advice/runs/{id}`), and included in `advice.preview`/`advice.run_*` audit payloads. `GET /v1/advice/runs` summaries also expose `route`.
- `GET /v1/advisor/routing` returns the policy, route descriptions, cloud-eligible intents, guarantees and examples for all six intents plus an evidence query.
- `POST /v1/advisor/route` body `{"question":"...","intent":null,"mode":"local_only","consent_allowed":false}` returns `{"question":"...","classification":{"intent":"...","route":"...","signals":[...]},"routing":{...},"mode":"local_only","hybrid_enabled":false}`. `intent` and `mode` are optional; mode defaults to the effective deployment mode. A question-only call classifies the intent; an explicit valid intent is authoritative for the routing decision while question signals are still recorded in `reasons`.

`POST /v1/advice/runs` body same as preview minus `grant_consent`, plus `consent_token`, `preview_id`; header `Idempotency-Key` recommended. Response `201` (or `200` on replay):
```json
{"id":"...","status":"completed|completed_degraded|denied|rejected_proposal|completed_local","mode":"strict_hybrid","intent":"...","question":"...",
 "local_only":false,"routing":{"route":"engine","intent":"...","deterministic":true,"reasons":["..."],"data_sources":["..."],"local_rag_required":false,"cloud_allowed":false,"cloud_required":false,"fallback_route":"engine"},"degraded":false,"fallback_reason":null,
 "policy":{...},"snapshot_digest":"...","feature_digest":"...","feature_dto":{...},
 "consent_id":"...",
 "gateway":{"decision_id":"...","state":"RESPONSE_VALIDATED|DENIED|DEGRADED_LOCAL|REJECTED_RESPONSE","reasons":[],"provider":"mock","model_id":"mock-advisor-v1","capture_digest":"...","decision_at":"..."},
 "proposal":{"received":true,"valid":true,"proposal":{...},"rejection_reasons":[],"recalculated":{...}},
 "validation":{"valid":true,"rejection_reasons":[],"constraints_checked":["..."],"recalculated":{...}},
 "answer":{...},"narrative":"...","evidence_refs":[...],"assumptions":[...],
 "audit_url":"/v1/audit/<run id>","created_at":"...","completed_at":"..."}
```
Local run: `gateway` null, `proposal` null, `mode:"local_only"`, status `completed_local` or `completed` (use `completed` for local too? Choose `completed`; `degraded` flags fallback). Let's define statuses: `completed` (local or hybrid valid), `completed_degraded`, `denied`, `rejected_proposal`, `failed`. `local_only` bool. `degraded` true for DEGRADED_LOCAL. All runs return local deterministic answer. Hybrid DENIED → `status:"denied"` (still local answer), `gateway.state:"DENIED"`. Invalid proposal → `status:"rejected_proposal"`, local answer. Fallback: status `completed_degraded`.
`GET /v1/advice/runs/{id}` → same; `GET /v1/advice/runs?limit=20` → `{"items":[summary...]}`.

### Audit
`GET /v1/audit?correlation_id=&event_type=&limit=100&offset=0` → `{"items":[{"id","seq","event_type","correlation_id","actor","created_at","event_hash","prev_hash","payload_summary":{...}}],"chain":{"valid":true,"head_seq":N,"head_hash":"..."},"count":N}`. Payload may include full sanitized payload (no raw PII).
`GET /v1/audit/verify` → `{"valid":true,"event_count":N,"head_seq":N,"head_hash":"...","checked_at":"...","first_broken_seq":null}`; if tampered: `valid:false, first_broken_seq, reason`.
`GET /v1/audit/{correlation_id}` → `{"correlation_id":"...","events":[...],"chain":{...},"run":{...}|null,"import":{...}|null,"gateway_decision":{...}|null}`. Lookup order: advice run id, import job id, document id, consent id; 404 if none.

### Privacy
`GET /v1/privacy/status` → `{"mode_effective":"local_only","hybrid_enabled":false,"policies":{...},"provider":{"name":"mock","label":"mock/replay","live":false,"configured":"mock"},"destination":{"id":"mock","label":"mock/replay"},"capture_ttl_hours":24,"disclosure":{"max_distinct":5,"window_hours":24,"max_requests":30},"consent_ttl_seconds":600,"gateway_available":true,"capture_count":N}`.
`GET /v1/privacy/policies` → `{"policies":[{"policy_id","policy_version","policy_digest","mode","purpose","schema_version","intents":{intent:{allowed_fields,required_fields}}, "destinations":[{"id","provider","label","host","path","models"}],"limits":{...}}]}`. No secrets.
`GET /v1/privacy/decisions?limit=50` → gateway proxied: `{"items":[{"decision_id","run_id","state","reasons","intent","provider","model_id","dto_digest","decision_at","capture_expires_at","disclosure":{...}}],"gateway_available":true}`; if gateway down → `200 {"items":[],"gateway_available":false}` for local mode (or 503 when hybrid? prefer degraded info).
`GET /v1/privacy/decisions/{run_id}` → `{"decision":{...full...},"capture":{"available":true,"requested_at":"...","expires_at":"...","method":"POST","url":"mock://mock-provider.local/v1/chat/completions","headers":{...redacted...},"body":{...parsed...},"body_raw":"...","body_sha256":"...","capture_digest":"..."} | {"available":false,"reason":"capture_expired"}}`; authorized local view; in demo mode body view is masked/replay only and no raw values. `404` unknown.
`GET /v1/privacy/consents` → `{"items":[{"id","intent","mode","status","destination_id","policy_id","policy_version","created_at","expires_at","revoked_at","feature_digest","preview":{...}}]}`. `POST /v1/privacy/consents/{id}/revoke` → `{"id","status":"revoked"}` + audit.

### Scenarios/forecast
`POST /v1/scenarios` body:
```json
{"horizon_months": 12,
 "baseline": {"initial_cash_minor": 3000000, "monthly_income_minor": 450000, "monthly_expenses_minor": 280000, "currency": "EUR", "investments_minor": 0, "foreign_assets_minor": 0, "interest_bearing_cash_minor": 0, "variable_rate_debt_minor": 0},
 "scenarios": [
   {"id":"BASE","type":"BASELINE"},
   {"id":"STRESS","type":"STRESS","adjustments":[{"type":"INCOME_SHOCK","params":{"start_month":1,"duration_months":3,"income_reduction_pct":100}},{"type":"PLANNED_PURCHASE","params":{"month":6,"amount_minor":1500000,"currency":"EUR"}}]}
 ],
 "monte_carlo": false, "seed": 42, "paths": 5000}
```
`baseline` optional; if omitted, derived from snapshot (liquid funds; trailing medians; holdings; non-base assets; interest-bearing cash = savings; variable debt = loan/credit card balances? Use documented defaults: investments from holdings; foreign assets = non-base liquid assets + non-base holdings; interest-bearing cash = savings balances; variable-rate debt = loan liabilities). Response:
`{"as_of":"2026-12-22","base_currency":"EUR","horizon_months":12,"baseline":{"initial_cash_minor":...,"monthly_income_minor":...,"monthly_expenses_minor":...,"derived":true,"warnings":[]},"scenarios":[{"id":"BASE","type":"BASELINE","params":{},"metrics":{...},"monthly":[{...}],"monte_carlo":null}],"assumptions":["Taxes and fees are not modelled; figures exclude them."],"calculated_locally":true,"inputs_digest":"..."}`
Allowed scenario `type`/`id` enum; invalid → 422. Monte Carlo if requested: `{paths,seed,probability_shortfall, p10_end_cash_minor, p50_end_cash_minor, p90_end_cash_minor, distribution:{...}}`; deterministic via seed.
`GET /v1/forecast?months=12&model=baseline` → `{"as_of":"...","months":12,"model":"seasonal_naive|trailing_median|ets","monthly":[{"month":"2027-01","income_minor":0,"expenses_minor":0,"net_minor":0,"ending_cash_minor":0,"interval_low_minor":null,"interval_high_minor":null}],"backtest":{"mae_minor":0,"wape":0.0,"coverage":0.0,"n_origins":0},"warnings":[],"assumptions":["..."],"initial_cash_minor":0}`.

### Benchmarks / security lab / market / demo
`GET /v1/benchmarks` → `{"available":true,"generated_at":"...","corpus_version":"corpus_v1","corpus_manifest_sha256":"...","label":"mock/replay","provider_live":false,"live_status":"BLOCKED","arms":[{"arm":"A","name":"Full context","runs":...,"utility":0.0,"numeric_accuracy":1.0,"proposal_validity":...,"evidence_consistency":...,"leakage_events":0,"failures":0,"mean_latency_ms":...}],"metrics":{"privacy":{...},"retrieval":{...},"forecast":{...}},"files":{"report":"benchmarks/results/...","raw":"..."},"negative_controls":{...}}`; if none: `{"available":false,"message":"..."}`.
`POST /v1/benchmarks/run` body optional `{"quick":true}` → runs fixed benchmark, writes report, returns same shape. Local only, blocked in demo. Can take seconds; accepted synchronous.
`GET /v1/security/controls` → `{"available":true,"generated_at":"...","controls":[{"id":"ST-01","name":"Malicious files","status":"PASS|FAIL|NOT_RUN|BLOCKED","evidence":"...","details":"..."}],"summary":{"pass":N,"fail":N,"not_run":N,"blocked":N}}`.
`POST /v1/security/controls/run` → runs fixed negative controls (fast subset), returns same.
`POST /v1/rag/search` body `{"query":"...","top_k":10,"kind":null}` → `{"results":[{"kind":"transaction","entity_id":"...","external_tx_id":"...","document_id":null,"snippet":"...","score":0.9,"date":"...","category":"..."}],"took_ms":1.2,"embedding":{"provider":"hashing","dim":384}}`.
`GET /v1/market/status` → `{"provider":"fixture","snapshot":{"id","provider","effective_date","fetched_at","stale":false,"digest":"...","source_url":"...","policy_rate_percent":2.15},"fx":{"latest_date":"2026-12-22","stale":false,"rates":[{"base":"EUR","quote":"USD","rate":1.08,"as_of_date":"2026-12-22","source":"synthetic_fixture"}]},"warnings":[]}`.
`POST /v1/market/refresh` → `{"provider":"fixture","rows_written":N,"snapshot_id":"...","effective_date":"...","stale":false,"warnings":[]}`; local; demo 403; offline local profile only fixture (no external); hybrid may use ecb. `GET /v1/demo/status` → `{"demo_mode":false,"synthetic_data":true,"restrictions":[]}`.

## UI screen requirements (FR-20)

* **Overview**: net worth, cash flow, liquidity runway, liabilities, asset allocation, accounts, recurring, stale-rate/data freshness indicators, synthetic badge.
* **Documents**: upload locally; job list/status; detail with extraction rows, reconciliation status/reasons, source page image vs row evidence; correct fields; approve; reject; receipt link; show index status; no raw PII in logs.
* **Advisor**: intent selector + optional local question; mode selector (Local Only / Strict Hybrid / Controlled Hybrid, disabled with explanation if not enabled); preview panel (features, destination, purpose, policy, digest, budget) and explicit consent action; run; render answer metrics/cards/scenarios/evidence/assumptions; show cloud proposal state, rejection/fallback labels; link to audit.
* **Scenario Lab**: inputs for horizon, income shock, expense shock, planned purchase, FX shock, asset drawdown, rate change; baseline vs stress chart; metrics min cash/first shortfall/runway/end cash; "locally calculated" badge; Monte Carlo toggle; explicit golden preset.
* **Privacy Inspector**: mode/policy/digest; latest decisions with state (allowed/blocked/degraded/local); actual outbound body viewer (authorized local only; masked in demo); reasons/rule IDs; capture expiry; consent list + revoke; latest run drilldown.
* **Benchmark / Security Lab**: arms A–F metrics, utility/privacy, labels mock/replay and live BLOCKED; run fixed negative controls; ST matrix; evidence paths.
* **Audit Trail**: search by run/import id; chain verification badge; event list; drilldown to snapshot/policy/model/validator/fallback/final answer.
* Login screen; persistent synthetic/demo badges; responsive (desktop + mobile); keyboard accessible; no external resources; no `dangerouslySetInnerHTML`; safe rendering of all server text.

## n8n workflows (Workflow A / C)

* Exports in `workflows/n8n/pvcfo_workflow_a_ingestion.json` and
  `pvcfo_workflow_c_advice.json`; built for n8n 3.7.x; settings disable
  execution payload persistence (saveDataSuccessExecution/Error/Progress off,
  manual executions off); only Webhook, HTTP Request, If, Wait/Set nodes; no
  Code/Execute Command nodes; HTTP calls use `{{$env.PVC_FO_API_URL}}` and
  `Authorization: Bearer {{$env.PVC_FO_SERVICE_TOKEN}}` (env supplied to n8n
  container); bounded retries; correlation ids via job/run ids.
* Workflow A: `POST /webhook/pvcfo/import` JSON
  `{filename, content_base64, kind?, account_id?, mapping?, auto_commit?}` →
  `POST /v1/automation/imports` → poll `GET /v1/imports/{job_id}` until terminal
  (bounded waits) → respond `{job_id, status, document_id, review_reasons,
  committed_transactions}`. Accept optional `synchronous`? no.
* Workflow C: `POST /webhook/pvcfo/advice` JSON
  `{intent, question?, params?, mode?:"local_only", consent_token?}` →
  `POST /v1/advice/preview` (if mode local-only or consent token supplied) →
  `POST /v1/advice/runs` → respond run summary. Hybrid only with a
  caller-supplied preview consent token; local-only default.
* Workflow exports must never contain secrets.  n8n container receives
  `PVC_FO_API_URL=http://api:8000` and `PVC_FO_SERVICE_TOKEN` from compose env.
