# Financial Privacy Gateway (FPG)

## Purpose and architecture

The Financial Privacy Gateway is a separate, isolated FastAPI service that is the
only process allowed to send approved typed DTOs to an external model provider.
It has no access to the ledger database, the token vault or raw documents. It
validates consent, policy, DTO shape and disclosure budget independently of the
API/compiler, then captures the exact outbound request for local inspection.

```
API / advisor ──(service token, signed consent token)──▶ FPG (FastAPI)
                                                            │
             ┌──────────────────────────────────────────────┼─────────────────────────────┐
             ▼                                              ▼                             ▼
  gateway DB (own engine)                     capture_path/<run_id>.json       provider adapter
  consents, decisions, disclosure budget,     exact body + redacted headers     mock (offline),
  hash-chained policy events, audit head                                        DeepSeek or OpenRouter (live)
```

Code layout:

| Path | Responsibility |
| --- | --- |
| `pvcfo/gateway/app.py` | FastAPI factory, auth dependency, raw-body handling, routes, safe errors |
| `pvcfo/gateway/service.py` | Fail-closed pre-send pipeline, decision persistence, response shapes |
| `pvcfo/gateway/store.py` | Separate SQLAlchemy metadata/engine, gateway tables, audit chain, session helpers |
| `pvcfo/gateway/validation.py` | Strict JSON parsing, DTO/policy validation, PII scan, fixed provider template, proposal validation |
| `pvcfo/gateway/provider.py` | `MockProvider`, `DeepSeekProvider`, `OpenRouterProvider`, retry and circuit breaker |
| `pvcfo/gateway/capture.py` | Capture write/read/TTL cleanup, digest and header redaction |
| `pvcfo/gateway/clock.py` | Injectable clock and UTC ISO helpers |
| `services/privacy-gateway/main.py` | Thin process entry (`app` / `create_app`) |

The gateway DB is configured only through `gateway_database_url`
(`PVC_FO_GATEWAY_DATABASE_URL`). SQLite is the default and PostgreSQL is
supported through the same SQLAlchemy models. No ledger table or ledger engine
is imported. Tables (prefix `gw_`): consents, decisions, disclosure records,
disclosure uses, disclosure budget locks, policy events, audit head and
optional audit checkpoints.

## Configuration

Relevant environment variables (all prefixed `PVC_FO_`):

* Storage: `GATEWAY_DATABASE_URL`, `CAPTURE_DIR`, `CAPTURE_TTL_HOURS` (24).
* Auth/consent: `GATEWAY_SERVICE_TOKEN`, `CONSENT_SECRET`.
* Policy/schema: `POLICY_DIR`, `SCHEMA_DIR`, `DTO_MAX_BYTES`,
  `REQUEST_MAX_BYTES`.
* Budget/TTL: `DISCLOSURE_BUDGET_MAX`, `DISCLOSURE_WINDOW_HOURS`,
  `DISCLOSURE_MAX_REQUESTS`, `REQUEST_TTL_SECONDS`. Policy limits are
  authoritative; gateway configuration may only tighten them.
* Provider: `CLOUD_PROVIDER` (`mock`|`deepseek`|`openrouter`), `LIVE_CLOUD_ENABLED`,
  `DEEPSEEK_API_KEY`, `CLOUD_BASE_URL`, `CLOUD_MODEL`,
  `CLOUD_TIMEOUT_SECONDS`, `CLOUD_MAX_RETRIES` (capped at 1),
  `CLOUD_BACKOFF_SECONDS` (0.5), `CIRCUIT_BREAKER_FAILURES` (3),
  `CIRCUIT_BREAKER_RESET_SECONDS` (60), `EGRESS_PROXY_URL`.
* OpenRouter (gateway process only): `OPENROUTER_API_KEY`,
  `OPENROUTER_BASE_URL` (default `https://openrouter.ai/api/v1`),
  `OPENROUTER_MODEL_ALLOWLIST` (comma-separated, default
  `openai/gpt-4.1-mini`), `OPENROUTER_PROVIDER_ALLOWLIST` (default `azure`),
  `OPENROUTER_ZDR` (default true), `OPENROUTER_DATA_COLLECTION` (default
  `deny`), `OPENROUTER_PROMPT_LOGGING` (default false),
  `OPENROUTER_SAFETY_RETENTION` (must remain false),
  `OPENROUTER_STRUCTURED_OUTPUTS` (default true), and optional
  `OPENROUTER_PRICING` JSON (`{"model": {"prompt": USD/1M, "completion": USD/1M}}`)
  for cost audit when `usage.cost` is absent. `OPENROUTER_API_KEY` must be
  injected only into `privacy-gateway`, never API/masking.
* Test switch: `MOCK_PROVIDER_MODE` (`valid`, `invalid_allocation`,
  `invalid_schema`, `invalid_ids`, `invalid_response`, `timeout`,
  `unavailable`, `rate_limit`, `bad_json`).

## HTTP API

All `/v1` endpoints require `X-Service-Token`; comparison is constant-time and
the configured token must be non-empty. `GET /health/live` and
`GET /health/ready` are unauthenticated. Safe errors have the shape
`{"error":{"code","message"}}` and never include raw payloads or stack traces.

### `POST /v1/consents`

Register/upsert a gateway consent record keyed by `jti`:

```json
{
  "jti": "abc123",
  "workspace_id": "default",
  "policy_id": "strict_hybrid",
  "policy_version": "1.0.0",
  "policy_digest": "…",
  "mode": "strict_hybrid",
  "purpose": "financial_advisory",
  "destination_id": "mock",
  "intent": "goal_feasibility",
  "dto_digest": "…",
  "snapshot_digest": "…",
  "expires_at": "2025-01-15T12:10:00Z",
  "scope": {"preview_id": "…"}
}
```

Returns `{"consent_id":"…","status":"active"}`. An already-revoked `jti` stays
revoked on re-registration. `scope`, when supplied, may constrain the same
scope fields as the consent record plus `preview_id`; constraints are checked
against the request and token at execution time.

### `POST /v1/consents/{jti}/revoke`

Marks the record revoked (idempotent) and returns
`{"consent_id":"…","status":"revoked"}`; unknown `jti` returns 404.

### `POST /v1/gateway/execute`

Request envelope (read as raw bytes; size-limited; UTF-8 strict; duplicate
keys, NaN and Infinity rejected):

```json
{
  "run_id": "run-42",
  "workspace_id": "default",
  "profile_key": "optional-profile-key",
  "purpose": "financial_advisory",
  "policy_id": "strict_hybrid",
  "policy_version": "1.0.0",
  "policy_digest": "…",
  "consent_token": "base64url-payload.signature",
  "destination_id": "mock",
  "dto": { "schema_version": "1.0", "intent": "goal_feasibility", "…": "…" },
  "dto_digest": "…",
  "snapshot_digest": "…",
  "requested_at": "2025-01-15T12:00:00Z"
}
```

Decision outcomes return HTTP 200 with one of
`RESPONSE_VALIDATED`, `DENIED`, `DEGRADED_LOCAL`, `REJECTED_RESPONSE`.
Example validated response:

```json
{
  "decision_id": "…",
  "run_id": "run-42",
  "state": "RESPONSE_VALIDATED",
  "reasons": [],
  "policy_id": "strict_hybrid",
  "policy_version": "1.0.0",
  "policy_digest": "…",
  "dto_digest": "…",
  "destination_id": "mock",
  "provider": "mock",
  "model_id": "mock-advisor-v1",
  "proposal": { "schema_version": "1.0", "proposal_type": "compare_scenarios", "…": "…" },
  "response_digest": "…",
  "capture_digest": "…",
  "capture_expires_at": "2025-01-16T12:00:00Z",
  "disclosure": {
    "record_id": "…", "reused": false, "distinct_used": 1, "limit": 5, "window_hours": 24
  },
  "provider_attempts": 1,
  "latency_ms": 2,
  "retries": 0,
  "circuit_open": false,
  "decision_at": "2025-01-15T12:00:00Z"
}
```

`proposal`, `response_digest`, `capture_digest` and `capture_expires_at` are
present only when applicable. `REJECTED_RESPONSE` never returns a proposal.
Malformed envelopes, auth failures and oversized bodies return 4xx with the
safe error shape; policy/consent/schema denials always return HTTP 200.

### Read/audit endpoints

* `GET /v1/gateway/decisions?limit=50&workspace_id=…` — decision summaries,
  newest first.
* `GET /v1/gateway/decisions/{run_id}` — full decision plus
  `{"decision": {…}, "capture": {…}, "capture_expired": bool}`. An unexpired
  capture contains `requested_at`, `expires_at`, `method`, `url`, redacted
  `headers`, parsed `body`, `body_raw`, `body_sha256`, `capture_digest`. After
  expiry the file is deleted and the view is
  `{"available":false,"reason":"capture_expired"}` with `capture_expired:true`.
* `GET /v1/audit/verify` — recomputes the hash chain and compares it with the
  audit head: `{"valid":bool,"events":N,"checked":N,"first_broken_seq":N|null,
  "reason":null,"head":{"seq":N,"event_hash":"…"},"genesis_hash":"…",
  "verified_at":"…"}`. `first_broken_seq` is the first seq that fails
  verification (tampered event, sequence gap, missing tail or head mismatch).
* `GET /health/live` → `{"status":"live"}`;
  `GET /health/ready` → 200 `{"status":"ready","database":true,"policies":[…]}`
  or 503.

## Fail-closed pre-send pipeline

Order of checks (any failure denies before any provider call):

1. Envelope parsing/validation and safe `run_id`; idempotency lookup.
2. Policy load from `policies/`, version and digest must match the request;
   purpose must match the policy.
3. DTO validation: byte limit, PII/canary scan of every key/value, forbidden
   field names recursively, JSON Schema Draft 2020-12 validation against the
   policy's outbound schema, per-intent allowed/required fields,
   enum/cardinality checks, and DTO digest.
4. Consent token HMAC signature/expiry/claims via
   `pvcfo.privacy.consent.verify_consent_token`; then gateway consent record
   exists, is active, unexpired, unrevoked and scope-equal (workspace, policy
   id/version/digest, mode, purpose, destination, intent, DTO digest, snapshot
   digest, optional scope constraints).
5. Destination is in the policy and equals the gateway's active destination
   for the effective provider; model and URL are allowlisted.
6. `requested_at` within the policy TTL and max future skew.
7. Fixed provider body/header validation: exact template (fixed system prompt,
   canonical DTO once as user content, `temperature:0`, JSON response format,
   max tokens), size limit, fixed header allowlist and no metadata.
8. Atomic disclosure reservation per `(workspace, purpose)`:
   `max_distinct_per_window` distinct DTO digests (5), rolling `window_hours`
   (24) and `max_requests_per_window` (30). An identical digest reuses its
   record/`record_id`; new requests are denied with
   `DISCLOSURE_BUDGET_EXCEEDED` or `REQUEST_BUDGET_EXCEEDED`. Reservation is
   committed before the provider call.
9. Write capture, call provider, validate response.

Response validation parses JSON strictly, requires an OpenAI-compatible
`choices[0].message.content` JSON object, validates it against
`schemas/cloud_proposal.schema.json`, and additionally enforces allocation
semantics for `allocation_plan` (only for `portfolio_scenario`, unique classes,
sum 100 ±0.1%, max concentration by risk profile, minimum cash by liquidity
band). Invalid/malformed content becomes `REJECTED_RESPONSE` with
`INVALID_RESPONSE` or `INVALID_JSON`, and the response digest is still stored.

## States and reason codes

States: `RESPONSE_VALIDATED`, `DENIED` (pre-send or budget denial),
`DEGRADED_LOCAL` (provider timeout/unavailable/429/5xx/error after bounded
retry, or open circuit), `REJECTED_RESPONSE` (malformed/schema/semantics
invalid provider response).

**Pre-egress vs post-egress:** `DENIED` is a pre-egress outcome — no provider
call, no DTO sent and no disclosure reserved. Once approved, step 8 reserves the
disclosure budget before the provider call; therefore `DEGRADED_LOCAL` and
`REJECTED_RESPONSE` are post-egress outcomes: the approved DTO may already have
been sent and the disclosure budget was already reserved. Local fallback or
rejection does not undo or refund the disclosure; audit records the budget use.
A circuit-open short-circuit can occur after reservation with no provider
attempt, but it is still a post-approval outcome, not a pre-egress denial.

Reason codes used: `POLICY_UNAVAILABLE`, `POLICY_DIGEST_MISMATCH`,
`SCHEMA_INVALID`, `DTO_DIGEST_MISMATCH`, `UNKNOWN_FIELD`,
`FIELD_NOT_ALLOWED_FOR_INTENT`, `MISSING_REQUIRED_FIELD`, `INVALID_ENUM`,
`PAYLOAD_TOO_LARGE`, `CARDINALITY_EXCEEDED`, `PII_DETECTED`,
`FORBIDDEN_FIELD`, `CONSENT_MISSING`, `CONSENT_INVALID`, `CONSENT_EXPIRED`,
`CONSENT_REVOKED`, `CONSENT_SCOPE_MISMATCH`, `REQUEST_EXPIRED`,
`DESTINATION_DENIED`, `DESTINATION_NOT_CONFIGURED`,
`DISCLOSURE_BUDGET_EXCEEDED`, `REQUEST_BUDGET_EXCEEDED`,
`PROVIDER_UNAVAILABLE`, `PROVIDER_TIMEOUT`, `PROVIDER_RATE_LIMITED`,
`PROVIDER_5XX`, `PROVIDER_ERROR`, `CIRCUIT_OPEN`, `INVALID_RESPONSE`,
`INVALID_JSON`, `DUPLICATE_KEY`, `NON_FINITE_NUMBER`, `RUN_ID_CONFLICT`.

Parser errors (`DUPLICATE_KEY`, `NON_FINITE_NUMBER`, `INVALID_JSON`) are
returned as 4xx envelope errors, not decisions.

## Idempotency, budget and audit semantics

* Idempotency is keyed by `run_id`. A retry with the same workspace and actual
  DTO digest returns the previously persisted decision without consuming
  budget or re-checking current consent state. A different digest/workspace
  returns `DENIED` `RUN_ID_CONFLICT`; the prior decision and its capture remain
  untouched. The conflict attempt is hash-chained as a `decision_conflict`
  policy event (primary decisions stay unique by `run_id`).
* Disclosure reservation is a short transaction using a process write lock +
  SQLite serialization, plus a `FOR UPDATE` lock row per
  `(workspace, purpose)` on PostgreSQL. It counts only uses inside the rolling
  window; an old-window digest counts as a new disclosure.
* Every consent registration/revocation and every persisted decision is
  appended to the SHA-256 hash chain (`gw_policy_events`) atomically with the
  state change; `gw_audit_head` points at the tail. Event content is
  `{seq, event_type, event_id, created_at, prev_hash, payload}` and
  `event_hash = sha256_json(content)`. The chain is keyless and stores no raw
  DTO, consent token or PII.

## Provider adapters

* `MockProvider`: no network. Builds a deterministic proposal from the parsed
  DTO for every intent; `portfolio_scenario` returns an `allocation_plan`
  satisfying risk/liquidity constraints. Modes force each invalid response or
  transient failure. Capture is handled by the service for all providers.
* `DeepSeekProvider`: OpenAI-compatible chat completions via `httpx` at
  `https://<policy destination host><policy destination path>`; requires
  `cloud_base_url` to be the same allowlisted host, HTTPS, bare origin, and
  port 443. Fixed headers (`Content-Type`, `Accept`, `User-Agent`,
  `Authorization: Bearer …`), fixed system prompt, canonical DTO as user
  content, JSON response format, no tools, no redirects, fixed timeout, optional
  egress proxy. It refuses to run unless `cloud_provider=deepseek`,
  `live_cloud_enabled=true` and `deepseek_api_key` is set; otherwise the active
  provider falls back to mock and deepseek requests are denied as
  `DESTINATION_NOT_CONFIGURED`.
* `OpenRouterProvider`: OpenAI-compatible Chat Completions at
  `https://openrouter.ai/api/v1/chat/completions`. It is selected when
  `cloud_provider=openrouter` and `live_cloud_enabled=true`; provider selection
  deliberately does not require the key so the API/advisor process can route to
  the OpenRouter destination without ever receiving
  `OPENROUTER_API_KEY`. The gateway fails closed before any egress if the key
  is missing. Before any egress the gateway resolves and validates the OpenRouter
  configuration: `cloud_model` must be in `openrouter_model_allowlist`, every
  provider slug must be known and in `openrouter_provider_allowlist`,
  `openrouter_safety_retention` must be false, `openrouter_zdr` must be true and
  `openrouter_data_collection` must be `deny`. Empty/invalid allowlists,
  unknown models, unknown providers and Safety Retention providers (including
  Google/Google Vertex/Vertex slugs) fail closed (no HTTP) as
  `PROVIDER_CONFIG_INVALID`; a model outside the destination policy is denied.
  When native structured outputs are enabled, the configured model must be in
  the verified structured-output allowlist (the default
  `openai/gpt-4.1-mini` is) and the body carries
  `response_format={type:"json_schema", json_schema:{name, strict:true, schema}}`
  using a strict-mode projection (all properties required, provider-unsupported
  constraints removed) of the fixed cloud-proposal contract schema; local
  validation still runs against the full contract including min/max/uniqueness
  and allocation semantics. Otherwise the request falls back to
  `json_object`; DeepSeek keeps `json_object`.
  The outbound body is the fixed system prompt plus canonical DTO only and
  always includes
  `provider: {only:[allowlisted slugs], zdr:true, data_collection:"deny",
  allow_fallbacks:false, require_parameters:true}`. No `models` fallback list,
  no `provider.order`/auto-routing, no run id, workspace, profile key, user
  metadata or prompt-logging field is sent. `OpenRouter` account/guardrail
  privacy settings must be set to **ZDR only** with Safety Retention excluded:
  request-level `zdr=true` follows the account/guardrail choice, so the
  runtime provider allowlist is the fail-closed backstop. `openrouter_prompt_logging`
  defaults to false and is recorded in the decision/audit model configuration;
  prompt logging, if ever enabled, is an account-level setting, not a request
  field. The gateway prefers OpenRouter's `usage.cost` and can also compute cost
  from optional `openrouter_pricing`; provider-, model-, usage- and cost-audit
  details are stored in the gateway decision (`detail.provider_audit`) and the
  hash-chained audit event. `openrouter_preflight(settings)` is an optional
  operator-invoked helper that queries OpenRouter's public per-model endpoint
  metadata to verify allowlisted providers and structured-output support; the
  import path and request pipeline never call it, so importing the gateway
  performs no network call.
* Retry/circuit: at most one retry for timeout/unavailable/429/5xx with a 0.5s
  backoff (settings may reduce retries); no retry for policy, consent, schema or
  malformed 2xx responses. Three consecutive transport-level failures open the
  circuit for 60s; a probe after the reset window either closes it on success
  or re-opens it. Circuit state is in-memory per provider instance/process.
  A circuit-open call is `DEGRADED_LOCAL` with `CIRCUIT_OPEN`, no attempt and
  no capture.

## Capture

The gateway writes `capture_path/<run_id>.json` atomically (0600) before invoking
the provider. It stores the exact serialized provider body (`body_raw`) and
parsed body, fixed redacted headers (`Authorization: ***REDACTED***`),
`body_sha256 = sha256_hex(body_raw)`, and
`capture_digest = sha256_json({method,url,headers,body_raw})` over the redacted
headers. `expires_at = requested_at + capture_ttl_hours` (default 24h). Reads
verify the digest, return `capture_missing`/`capture_unreadable` safely, and
delete expired files on access. Captures record provider traffic, not the
gateway decision; the decision stores digests and metadata.

## Running and testing

```bash
# from the repository root, using the project virtualenv
export PVC_FO_GATEWAY_DATABASE_URL=sqlite:///data/gateway.db
export PVC_FO_CAPTURE_DIR=data/captures
export PVC_FO_GATEWAY_SERVICE_TOKEN=replace-me
export PVC_FO_CONSENT_SECRET=replace-me
.venv/bin/uvicorn pvcfo.gateway.app:app --host 127.0.0.1 --port 8002
# or: .venv/bin/python services/privacy-gateway/main.py
```

Tests are offline (FastAPI `TestClient`, temporary SQLite DB/capture directory,
injected fake clock/providers):

```bash
.venv/bin/python -m pytest tests/unit/test_gateway*.py tests/unit/test_policy*.py
```

Tests set `PVC_FO_GATEWAY_DATABASE_URL`, `PVC_FO_CAPTURE_DIR`,
`PVC_FO_GATEWAY_SERVICE_TOKEN`, `PVC_FO_CONSENT_SECRET`,
`PVC_FO_MOCK_PROVIDER_MODE`, etc., call `reload_settings()` and issue consent
tokens with `pvcfo.privacy.consent.issue_consent_token`. No external server or
network call is required. The service entry point is intentionally thin;
container/Dockerfile management belongs to infrastructure.

## Security properties

* Separate process/DB with no ledger or token-vault access; only gateway tables
  are created/queried.
* Constant-time service-token check; all `/v1` routes authenticated.
* Raw-body limits, strict UTF-8, duplicate-key/NaN/Infinity rejection before
  validation; safe error bodies without raw input.
* Independent policy/digest/schema validation; fail closed on unknown or changed
  policy files.
* DTO allowlists and recursive schema enforcement; immutable typed bands only
  (no names, identifiers, free text, amounts, URLs, embeddings or tools).
* Defense-in-depth PII/canary scanner for IBAN, Luhn card candidates, email,
  long digit runs and `CANARY` markers.
* Consent HMAC token + gateway-side registry (active/expiry/revocation/scope)
  with single-use-run binding and TTL/skew checks.
* Destination allowlist matched to the gateway's active provider; no
  user-controlled URL, headers or bearer credential; live provider fail-closed.
* Fixed provider template validated before send; run id, workspace, profile key,
  user alias and consent token are never sent to the provider.
* Response is untrusted: strict JSON parse, schema and allocation-semantic
  validation; invalid response yields no proposal.
* Disclosure budget atomically reserved before egress and hash-chained audit of
  every decision/consent change; tampering is detected via
  `first_broken_seq`.
* Capture is digest-verified, authorization-redacted, TTL-bounded and cleaned
  on access; logs contain only safe identifiers/state/reason codes.

## Residual risks and limitations

* The hash chain is keyless and local. It detects accidental or simple DB
  tampering, but an actor with DB write access could rewrite the entire chain
  and head; checkpoints are optional and no external anchoring/WORM storage is
  provided. Protect the gateway DB and capture directory with OS permissions.
* The mock provider is a deterministic replay/test double, not a model. Live
  DeepSeek and OpenRouter output remains untrusted and must still pass the
  gateway schema and advisor proposal validator (numeric/semantic checks) before
  being shown as a recommendation.
* Gateway DB and capture files are not encrypted at rest by the service;
  captures contain the approved coarse DTO and fixed prompt for the TTL window.
  Encrypted storage/backups are an infrastructure responsibility.
* `X-Service-Token` is a shared bearer secret; any holder can register/revoke
  consents and execute within policy. Use TLS/loopback-only binding and rotate
  the token. There is no mTLS or fine-grained caller authorisation in this
  service.
* Circuit breaker and retry state are per process and reset on restart; multiple
  gateway replicas do not share a circuit. Rate limiting is limited to the
  disclosure/request budget, not a general per-caller rate limiter.
* Provider calls trust the allowlisted host's DNS/TLS and (when configured) the
  egress proxy operator. The gateway validates URL host/path/scheme/port and
  disables redirects, but does not pin certificates.
* Captures are written before send; a crash can leave a capture file for a
  decision that was never persisted. Budget reservations committed before a
  crash remain consumed (fail-closed). Conversely, a crash after send before
  decision persistence loses the decision record while leaving the capture.
* Idempotent replay intentionally bypasses current consent revocation/expiry
  and returns the prior decision; it does not re-send or re-charge budget.
  Conflicting `run_id` attempts are audited but not stored as primary
  decisions.
* Scope dictionaries only constrain known scope keys (plus `preview_id`);
  unknown scope keys are ignored. Callers must not rely on unsupported scope
  keys for authorisation.
* PII scanning is pattern-based defense in depth, not a replacement for the
  compiler's construct-don't-redact design; any new DTO field or enum must be
  reviewed in `pvcfo/privacy/spec.py`, policy files and schemas together.
* Settings can tighten policy budget/TTL limits but cannot raise them; policy
  files and schemas are trusted local inputs whose integrity must be protected
  by deployment controls.
