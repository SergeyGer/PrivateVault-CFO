# Threat model

Scope: PrivateVault CFO `v1.0.0-rc.1` (implementation snapshot 2026-12-22),
single-user local deployment plus the optional synthetic demo. Requirements and
threat identifiers (`T01`–`T16`, `ST-01`–`ST-16`) follow the technical
specification v1.0. This is an engineering threat model, not a penetration-test
report, certification or guarantee. "Implemented" means code exists; "covered"
means unit tests exercise the behaviour; it does not mean an independent
security test or release evidence exists.

## 1. Assets, actors and trust assumptions

**Assets.** Original statements, receipts and uploads; extracted text; the
canonical ledger and postings; account identifiers and token maps; embeddings
and RAG chunks; policy files and digests; consent tokens; provider requests and
responses; gateway decisions, capture files and audit chains; secrets and
signing/encryption keys; service availability.

**Actors.** An unauthenticated network client; an authenticated local user; a
malicious or malformed document/receipt; a malicious or compromised cloud
provider response; a compromised dependency or image; a visitor to a future
public demo; a curious local process. The host administrator is a trusted
assumption, not an adversary.

**Assumptions and limits.**

* The deployment is single-user. The host OS, kernel, Docker engine, local
  administrator and encryption keys are assumed uncompromised.
* Local volume/database and backup encryption are operator responsibilities.
  The application does not encrypt the ledger database, uploads, raw extracted
  text or captures itself.
* The privacy gateway is a separate service with its own database and image,
  but it shares the PostgreSQL instance/user with the ledger in Compose.
* "No egress" is a deployment property, not a mathematical property. The local
  profile has no egress proxy path; the optional host nftables rules are not
  applied by project tooling.
* External provider metadata (account, IP, timing) remains visible to the
  provider. The provider is a data processor whose terms are outside this
  repository.
* A malicious host administrator can read or rewrite local data, memory, keys
  and audit chains. Container isolation is not host security.
* No claim of anonymity, differential privacy, GDPR certification, bank-grade
  security, physical air-gap or regulatory suitability is made.

## 2. Risk methodology

Some threats in the specification carry security-test identifiers. This model
uses the specified rating scale and adds an implementation inventory so that
missing tests are visible.

* **Likelihood (L)**: 1 = rare … 5 = almost certain.
* **Impact (I)**: 1 = negligible … 5 = severe.
* **Score**: L × I. **Classification**: 1–7 Low, 8–14 Medium, 15–25
  High/Critical (reported here as High).
* **Inherent**: before the controls in this repository. **Residual**: after
  the controls that exist and have been exercised. When a verification test has
  not been executed, its result is not credited as assurance; residual ratings
  therefore include verification gaps.
* **Owners**: the project maintainer/local operator owns remediation and
  acceptance. No acceptance sign-off has been recorded in the repository.
* **Evidence policy**: the ST-01–ST-16 control laboratory records 16 PASS
  (`evidence/v1.0.0-rc.2/security/`); a pytest wrapper exists at
  `tests/security/test_security_controls.py`. Most controls use temporary
  SQLite, TestClient and fake clocks; ST-09 runs the **active** egress matrix
  (107/107). Host firewall rules are not applied, and additional host/DNS
  channels remain residual. Live OpenRouter smoke and benchmark evidence now
  exist separately from the control lab; DeepSeek direct and the real local-LLM
  arm E were not completed. An active allowlist probe is not proof that every
  possible egress path is blocked.
* A high residual rating must be remediated before `v1.0`; lower residual risk
  requires explicit owner sign-off, which is still pending.

## 3. Threat register

Each entry records the STRIDE-style category, inherent and residual ratings,
the assumption that qualifies it, mitigations and verification mapping.

### T01 — Malicious PDF or image (Tampering / input)

* Inherent: 4 × 5 = 20 High. Residual: 2 × 4 = 8 Medium.
* Assumption: parsed files are untrusted; the parser process and host are
  otherwise trusted.
* Mitigations: MIME by magic bytes; 20 MB / 100-page limits; encrypted and
  malformed files rejected; PDF action markers (`/JavaScript`, `/JS`,
  `/OpenAction`, `/Launch`, `/EmbeddedFile`, `/RichMedia`, `/AA`) quarantined
  before page parsing; no script/link execution; OCR runs locally on decoded
  images; errors become `REJECTED` without ledger effects.
* Verification: `tests/unit/test_extraction_pdf.py`,
  `test_extraction_ocr.py`, `test_ingestion_validation.py`; ST-01 PASS in the
  in-process lab. Parsers are not OS-sandboxed, only bounded by in-process
  limits and file validation.
* Residual: parser/library vulnerabilities and resource exhaustion inside the
  API/masking process remain possible; no per-file container isolation.

### T02 — OCR or locale error (Tampering / data quality)

* Inherent: 4 × 4 = 16 High. Residual: 3 × 3 = 9 Medium.
* Assumption: users review low-confidence or unbalanced statements.
* Mitigations: locale-aware `Decimal` parsing; statement templates for
  German/English formats; opening + rows = closing reconciliation; confidence
  threshold (default 0.85); review queue; no balancing entries; corrections
  append evidence and revision; receipts never create cash movements.
* Verification: `test_ingestion_parsing.py`, `test_ingestion_pipeline.py`,
  `test_ingestion_receipts_csv.py`, `test_core_money.py`; ST-02 PASS in the
  in-process lab. No held-out OCR/field-accuracy report (`AC-02` pending).
* Residual: OCR errors can still be accepted when they are internally
  consistent with a statement; human review is assumed.

### T03 — Duplicate or replayed import (Repudiation / replay)

* Inherent: 4 × 4 = 16 High. Residual: 1 × 3 = 3 Low.
* Assumption: accounts are matched from the statement/account identifier; a
  reviewer checks ambiguous overlaps.
* Mitigations: content-addressed documents with `(workspace, sha256)`
  uniqueness; deterministic fingerprints with a unique DB constraint;
  overlapping-statement detection; same-file job return; concurrent-submit
  uniqueness; outbox and Qdrant idempotent replay; idempotency keys for
  advisory API calls.
* Verification: `test_ingestion_validation.py`,
  `test_ingestion_pipeline.py`, `test_ledger_service.py`,
  `test_rag_payloads.py`; ST-03 PASS in the in-process lab. No release acceptance artifact.
* Residual: a deliberately crafted distinct statement row with a different
  fingerprint could post again; user review remains part of reconciliation.

### T04 — Unauthorized local access (Spoofing / elevation)

* Inherent: 4 × 5 = 20 High. Residual: 2 × 5 = 10 Medium.
* Assumption: the host and local browser are controlled by the single owner;
  the exposed ports are localhost-only.
* Mitigations: password login, HMAC-signed HttpOnly session cookie, double
  submit CSRF header/cookie, generic login failures, rate limiting, service
  bearer token for automation, CSP/security headers, workspace filters, no
  third-party auth provider. Remote access is not built in.
* Verification: auth code in `pvcfo/api/auth.py`, middleware and API tests;
  ST-04 PASS in the in-process lab (unauthenticated, CSRF and cross-workspace
  rejection, service-token scoping). No passing browser deployment test.
* Residual: no TLS on localhost; any local process/user able to read cookies
  or the `.env` can act as the owner; port-relay exposes more localhost ports
  than the UI. Rate limits are in-process per API instance.

### T05 — Prompt injection in documents or RAG (Tampering / injection)

* Inherent: 4 × 4 = 16 High. Residual: 2 × 3 = 6 Low.
* Assumption: fetched document/transaction text is attacker-controlled data;
  the provider and local models are not trusted to follow policy.
* Mitigations: no raw RAG text is forwarded to a cloud provider; provider
  receives only typed DTOs assembled from enums and bands; no tools, arbitrary
  URLs, headers or policy edits; retrieved evidence is rendered as untrusted
  text; optional local LLM classification is restricted to a category enum and
  confidence (`pvcfo/rag/classify.py`); the synthetic corpus includes
  injection cases.
* Verification: adversarial corpus schema tests in
  `test_synthetic_corpus.py`; validator tests for HTML/injection payloads in
  `test_advisor_validator.py`; gateway schema tests; ST-05 PASS in the
  in-process lab (malicious text remains evidence, typed intent/DTO unchanged).
* Residual: a local LLM used for classification could be steered into a wrong
  category (no financial action or egress results); retrieved content could
  confuse a local narrative. No action can be taken through the provider.

### T06 — Sensitive logs or backups (Information disclosure)

* Inherent: 4 × 5 = 20 High. Residual: 3 × 4 = 12 Medium.
* Assumption: the operator backs up the host/volumes and restricts access.
* Mitigations: uvicorn access log disabled; audit payloads use ids/counts/
  digests; gateway logs contain decision metadata only; n8n execution payload
  persistence disabled; token vault encrypted with TTL; captures TTL-limited
  and mode `0600`; `.env` git-ignored; no raw request/response logging in app
  request handling.
* Verification: `test_gateway.py::test_pii_canary_not_in_logs_audit_or_capture`,
  masking-vault tests; ST-06 PASS in the in-process lab (canary scans of mock
  captures/logs/DB). No backup manifest/restore test; backups have no automated
  encryption or retention enforcement.
* Residual: database/uploads/captures are not application-encrypted; logs from
  infrastructure, container stdout, backups or crash artifacts may contain
  metadata; compromised host reads everything. Audit/log/backup retention
  defaults (90d/30d/30d) are not automated.

### T07 — Data exfiltration through the UI (Information disclosure)

* Inherent: 3 × 5 = 15 High. Residual: 2 × 4 = 8 Medium.
* Assumption: the browser uses only the local origin; users do not install
  arbitrary extensions.
* Mitigations: local static assets only; restrictive CSP
  (`default-src 'self'`, no third-party connect/img/font), no external
  analytics/fonts/CDNs; no `dangerouslySetInnerHTML`; API responses rendered as
  text; demo mode never exposes raw outbound bodies to the browser; no Telegram
  document flow.
* Verification: CSP/security headers in `pvcfo/api/middleware.py`; UI source
  review; ST-07 PASS in the in-process lab (local assets, no telemetry domains,
  CSP headers). rc.1 Playwright E2E passed 10/10 locally; public-demo browser
  acceptance remains pending. No screenshot is evidence of network behaviour.
* Residual: a user-run dev mock or browser extension can bypass application
  controls; CSP allows inline styles but not inline scripts; public-demo
  browser-network inspection and rc.2 E2E are pending.

### T08 — Secret theft or dependency risk (Spoofing / information disclosure)

* Inherent: 4 × 5 = 20 High. Residual: 3 × 4 = 12 Medium.
* Assumption: `.env` permissions and host compromise are operator concerns;
  repository publication will remove any real values.
* Mitigations: `.env` and local data are git-ignored; `.env.example` contains
  placeholders; settings expose `default_secrets_in_use()` and readiness
  should be checked; images build from this repository (except n8n/Qdrant base
  images); runtime containers read-only, `cap_drop: ALL`,
  `no-new-privileges`, non-root users.
* Verification: source review; no CI secret scan, dependency audit, SBOM or
  image scan exists at this snapshot; n8n and Qdrant are tag-pinned but not
  digest-pinned; ST-08 PASS covers secret patterns and Compose least privilege.
* Residual: images are tag-pinned but not digest-pinned, no automated
  supply-chain gate, optional Python dependencies (Presidio, fastembed,
  statsmodels) not in the runtime image, dependencies without a Python
  lockfile. Rotating defaults is a manual precondition. A real high residual
  remains until scanning and digest pinning are added.

### T09 — Gateway bypass or SSRF (Elevation / information disclosure)

* Inherent: 4 × 5 = 20 High. Residual: 2 × 5 = 10 Medium.
* Assumption: Docker networking is configured as shipped; the host firewall,
  if used, is applied by an administrator; DNS is not attacker-controlled at
  the proxy's resolver.
* Mitigations: internal `pvcfo-net`; only `egress-proxy` on `egress-net`; only
  the gateway can reach the proxy; no host networking, privileged containers
  or Docker socket mounts; proxy permits `CONNECT` only to allowlisted hosts
  and rejects plain HTTP and IP literals; gateway constructs a fixed provider
  URL and headers; no redirects or tools; demo/local profiles have no proxy.
* Verification: `pvcfo.gateway.provider` tests for allowlisted URL/headers,
  retry, redirects and no target metadata; egress-proxy allow/deny integration
  test in `tests/integration/test_egress_proxy.py`; `pvcfo/benchmark/security_lab.py`
  ST-09 invokes `infra/scripts/verify_egress_matrix.py` against the live stack.
  The latest run passed 14 read-only checks (backend internal-only networks,
  egress-proxy-only attachment, NAT-less edge, gateway isolation, allow/deny
  decisions); no active direct-egress probes or firewall rules were applied, so
  AC-05 remains partial.
* Residual: host firewall is optional; proxy allowlisting is by hostname
  (DNS rebinding/poisoning not checked); active direct-egress tests (direct IP,
  DNS exfiltration, IPv6, redirects) were not run; a compromised proxy or a
  container accidentally attached to a non-internal network bypasses the
  intended boundary. Residual is Medium after the topology/allowlist check but
  increases for high-assurance deployments until those probes and host controls
  are exercised.

### T10 — PII or exact-money leakage in an outbound request (Information disclosure)

* Inherent: 4 × 5 = 20 High. Residual: 2 × 4 = 8 Medium.
* Assumption: policies and the gateway are the source of truth for allowed
  fields; the compiler is not an adversary in the local trust domain.
* Mitigations: fresh DTO from allowlisted enums/bands; `additionalProperties:
  false` schemas; gateway validates schema, policy, consent, destination,
  budget and no free-text/forbidden names; local PII scan as defence in depth;
  final serialized provider body validated; fixed template; no run/workspace/
  user identifiers or token maps; mock capture + unit canary tests; captures
  for local inspection with TTL.
* Verification: `test_privacy_compiler.py`, `test_gateway.py` canary/PII cases,
  `test_gateway_provider.py`, `test_policy.py`; maps to ST-10. No live-provider
  capture exists; ST-06/ST-10 PASS only on mock/in-process captures.
* Residual: typed bands can themselves be sensitive (see T11); mock provider
  isolation does not prove the live provider path; provider sees network
  metadata; policy/compiler bugs or a permitted future field could widen
  disclosure. No anonymity claim.

### T11 — Re-identification or differencing (Information disclosure)

* Inherent: 4 × 4 = 16 High. Residual: 3 × 4 = 12 Medium.
* Assumption: the user understands that the same local profile can make repeated
  queries; budgets are provisional defaults, not privacy guarantees.
* Mitigations: coarse bands, allocation classes below 5% merged into `other`,
  category suppression, fail to local-only when liquidity is non-positive or
  required data is missing or unknown; 5 distinct DTO digests per workspace/
  purpose per 24 h, 30 requests per window, identical DTO reuse; local consent
  and per-run snapshot binding; disclosure history. No formal anonymity or
  differential-privacy claim.
* Verification: compiler tests (`test_privacy_compiler.py`), gateway budget
  tests (`test_gateway.py` disclosure tests), policy limits. ST-11 PASS:
  the benchmark records a known-anchor reconstruction baseline (mean 4.56 pp
  over all bands) and the distinct-DTO budget probe. High-risk thresholds are
  not frozen; AC-10 pending.
* Residual: band combinations and repeated queries can still narrow values;
  thresholds have not been frozen against a dev-set inference test; no
  held-out high-risk denial/threshold freeze is pending.

### T12 — Malicious cloud response (Tampering)

* Inherent: 3 × 4 = 12 Medium. Residual: 1 × 3 = 3 Low.
* Assumption: any provider response can be malformed or adversarial.
* Mitigations: strict `cloud_proposal` JSON Schema, enum-only scenario/action
  IDs, no executable code or tools, independent deterministic validator,
  allocation sum/concentration/reserve checks, local recalculation, safe text
  rendering, response-digest recording, `REJECTED_RESPONSE` state.
* Verification: `test_advisor_validator.py`,
  `test_gateway_provider.py`, `test_gateway.py` invalid-mode tests; ST-12
  PASS in the in-process lab. No live-provider or browser rendering test.
* Residual: a syntactically valid but strategically poor proposal can be
  accepted by the enums; local validator constraints are the limit. This is a
  quality issue, not code execution.

### T13 — Provider outage or latency (Denial of service)

* Inherent: 4 × 2 = 8 Medium. Residual: 2 × 2 = 4 Low.
* Assumption: local deterministic calculations remain available even when a
  provider or the gateway is unavailable.
* Mitigations: 30 s timeout per attempt; at most one retry for transient
  failure; bounded backoff; circuit opens after three consecutive failures for
  60 s; schema/policy/consent errors are non-retryable; local fallback and
  degraded label; no policy broadening on fallback; deterministic engine
  independent of the model.
* Verification: `test_gateway_provider.py`, provider fault modes in
  `test_gateway.py`; ST-13 PASS in the in-process lab. Scripted end-to-end
  outage/fault injection (`AC-08`) has no release evidence artifact.
* Residual: provider timeouts can consume request latency up to the bound;
  no cross-process rate limiter; local Qdrant/LLM outage still degrades
  retrieval/classification.

### T14 — Stale or manipulated market data (Spoofing / tampering)

* Inherent: 3 × 3 = 9 Medium. Residual: 2 × 2 = 4 Low.
* Assumption: the public fixture is trusted for synthetic use; the ECB
  endpoint is reached over TLS when configured.
* Mitigations: fixed public endpoints; fixture validated for positive rates,
  ISO dates, pairs and no future samples; missing or stale rates flagged and
  never silently defaulted to 1:1; stale market context omitted from DTOs;
  staleness visible in overview; no private inputs in the adapter.
* Verification: `test_fx.py`, `test_snapshot.py`, `test_scenarios.py` (missing
  planned-purchase FX rate), compiler stale-market tests; ST-14 PASS in the
  in-process lab. Live ECB retrieval is not tested (and is unavailable in the
  local profile).
* Residual: market data source compromise is outside the local trust
  boundary; ECB path untested; stale warnings depend on the business date.

### T15 — Policy or audit tampering (Tampering / repudiation)

* Inherent: 3 × 5 = 15 High. Residual: 2 × 4 = 8 Medium.
* Assumption: a host administrator can always modify local files; the
  application chain is tamper-evident, not tamper-proof.
* Mitigations: policy files versioned in git; policy digest binds policy +
  schema; startup loading fails closed; per-run pinned digest and gateway
  revalidation; hash-chained audit events with head; separate gateway audit
  chain; optional checkpoint files with HMAC; restricted-writer-role intent;
  tests for chain breaks, deletion, policy tamper/drift.
* Verification: `test_policy.py`, `test_audit_chain.py`,
  `test_gateway_audit.py`; ST-15 PASS in the in-process lab. External signed/
  retained checkpoints and a real DB writer-role restriction are not
  provisioned. Missing checkpoint/event tampering at storage level could be
  rewritten with host access. Checkpoint files live under the same data
  directory; no independent external anchor.
* Residual: compromised host can rewrite both chain and head/checkpoint;
  application-level tamper evidence is not a substitute for trusted external
  retention.

### T16 — Public demo abuse (Abuse / denial of service / information disclosure)

* Inherent: 4 × 4 = 16 High. Residual: 3 × 3 = 9 Medium.
* Assumption: the public demo, once deployed, runs in a separate Compose
  project with its own database/volumes and no private data.
* Mitigations: demo mode guard rejects uploads, hybrid/live modes, benchmark
  and security-lab writes and market refresh; quotas (40 requests/min demo);
  fixed synthetic chat intents; no user-provided text reaches a cloud provider;
  separate project/volumes expected; no egress proxy in demo override.
* Verification: demo compose override, seed code and route guards exist;
  ST-16 PASS in the in-process lab (uploads/hybrid/market refresh blocked,
  quota enforced, wrong-workspace session rejected). No public deployment or
  browser isolation test; benchmark/security API routes exist, and the demo is
  blocked from starting them. The dev-mock screenshots are **not** evidence.
* Residual: an unauthenticated public demo has no separate session/account
  isolation implementation; rate limiting is in-process and resets on restart;
  demo has not been operated on a VPS. AC-11 not run.

## 4. Network test matrix

The read-only portion of this matrix was executed as ST-09 on an existing
local stack: metadata checks and proxy allow/deny decisions passed. Active
direct-traffic probes (direct IP, DNS, IPv6, redirects) and host nftables rules
were **not** run, so those rows remain NOT RUN. Expected results are listed so
they can be verified later.

| Source | Target / method | Expected | Current status |
| --- | --- | --- | --- |
| `api`, `masking-api`, `privacy-gateway`, `n8n`, `postgres`, `qdrant` | Direct HTTPS to `api.deepseek.com` | Deny (no route) | NOT RUN (active probe); internal-only networks verified by ST-09 metadata check |
| Backend containers | Direct HTTPS to an unapproved host (`example.com`) | Deny | NOT RUN (active probe); proxy denies this destination |
| Backend containers | Direct IP `1.1.1.1:443` | Deny | NOT RUN (active probe); proxy denies this destination |
| Backend containers | External DNS lookup/exfiltration labels | Deny/no egress | NOT RUN — internal network has no route; host firewall does not cover DNS |
| Backend containers | IPv6 destination | Deny | NOT RUN — internal network has no route; nftables template drops IPv6 forward but is not applied |
| Backend containers | HTTP 30x redirect to an unapproved host through the proxy | Deny | NOT RUN (active probe); proxy refuses non-allowlisted CONNECT |
| Gateway via egress proxy | `api.deepseek.com:443` | Allow only if proxy allowlisted and provider live | Proxy allow decision PASS (ST-09); live provider call NOT RUN |
| Gateway via egress proxy | `example.com:443`, `1.1.1.1:443` | Deny | Proxy deny decisions PASS (ST-09) |
| Market adapter | Approved public ECB endpoint (hybrid-enabled only) | Allow only in hybrid | NOT RUN |
| Host/container metadata | host networking, privileged mode, Docker socket mounts | None | PASS in ST-09 verifier (no host networking/privileged/socket) |

Verification tooling: `infra/scripts/verify_egress_matrix.py` (topology checks,
proxy allow/deny evaluation through the proxy container, optional `--active`
direct-egress probes), the static egress/policy alignment check in
`scripts/dev_static_checks.py`, and optional host rules in `infra/firewall/`.
The matrix script should be run from a hybrid/test stack after building, with
source service, target, protocol, decision and firewall/proxy log/capture
digest recorded in the evidence manifest.

## 5. Residual-risk register

| Threat | Residual score | Classification | Acceptance / next action |
| --- | --- | --- | --- |
| T09 gateway bypass / SSRF | 10 | Medium | ST-09 read-only topology/proxy checks passed; run active direct-egress/DNS/IPv6/redirect probes, apply and verify host firewall where used, and document accepted host-network risk. |
| T06 sensitive logs/backups | 12 | Medium | Add encrypted backup procedure and retention; extend the ST-06 canary scan to real volume/backup/restore evidence. |
| T08 secret theft / dependency risk | 12 | Medium | Add SCA/SBOM/image scans, digest pinning, Python lockfile; rotate defaults. |
| T11 re-identification | 12 | Medium | ST-11 baseline exists; freeze thresholds from dev-set inference tests, add held-out denial and sign off or tighten budgets. |
| T04 unauthorized local access | 10 | Medium | ST-04 in-process checks pass; add browser/E2E coverage, review localhost port exposure, TLS for any non-localhost access. |
| T16 public demo abuse | 9 | Medium | ST-16 in-process checks pass; deploy isolated, test browser quotas/isolation and complete AC-11. |
| T02 OCR/locale error | 9 | Medium | Produce held-out OCR field report (AC-02); keep review gates. |
| T10 PII/exact-money leakage | 8 | Medium | Run actual capture/canary tests across live path when live is enabled; keep ST-10 evidence. |
| T07 UI exfiltration | 8 | Medium | ST-07 CSP/local-asset check passes in-process; add browser network inspection and Playwright E2E. |
| T15 policy/audit tampering | 8 | Medium | ST-15 in-process checks pass; add external/signed checkpoints and restricted DB writer role. |
| T01 malicious PDF/image | 8 | Medium | ST-01 in-process checks pass; consider sandboxing the parser worker. |
| T05 prompt injection | 6 | Low | ST-05 in-process checks pass; maintain the no-tools/no-free-text design. |
| T13 provider outage | 4 | Low | ST-13 in-process fault checks pass; add end-to-end outage evidence for AC-08. |
| T14 market data | 4 | Low | Test ECB path if enabled. |
| T03 duplicate/replay | 3 | Low | Keep fingerprint/idempotency tests and evidence. |
| T12 malicious response | 3 | Low | Keep validator/schema tests; consider provider live negative tests. |

Owner for all entries: project maintainer / local operator. No formal sign-off
is recorded; all residual entries await maintainer acceptance. For T09,
active direct-egress probes and host-firewall application remain open actions
before any high-assurance use.

## 6. Explicit limitations

* No claim of formal anonymity, unlinkability, differential privacy, GDPR
  certification, DORA/bank-grade compliance or regulated advisory status.
* No air gap is claimed. The local profile removes a provider path but runs on
  a normal networked host with a browser and Docker.
* Host administrator compromise defeats local controls, including the audit
  chain and capture TTLs. Container isolation is not a host-security boundary.
* Security tests in this snapshot are mostly unit/in-process checks mapped to
  threats. The ST-01–ST-16 control lab recorded 16 PASS; ST-09 is a read-only
  Docker/proxy verifier check. Active direct-egress probes, host firewall
  application, a passing browser E2E, live-provider capture, backup restore and
  secret/dependency/image scans are not present as executed evidence. See
  [testing.md](testing.md) and [traceability.md](traceability.md).
