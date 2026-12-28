# Synthetic demo

## Current demo (v1.0.1 candidate, 2026-12-28)

The isolated synthetic demo is the supported way to try PrivateVault CFO:

```bash
make demo-up       # isolated pvcfo-demo project; UI/API http://127.0.0.1:28000
make demo-seed     # seed synthetic P10 data through the real pipeline
# login: demo / synthetic-demo-2026 (intentionally public synthetic credentials;
# override with PVC_FO_DEMO_UI_* in docker-compose.demo.yml)
make demo-down     # stop the demo (volumes preserved)
```

The video is published on [YouTube](https://youtu.be/G3Ae4k0_Zo0);
durable MP4/posters/captions are archived in
[docs/video/README.md](video/README.md). No durable public demo is claimed.
The rc.4 public acceptance used an ephemeral Quick Tunnel that is **retired**
and not a durable URL; its historical record is under
`evidence/v1.0.0-rc.4/public-demo/` and the 22 screenshots are in
[docs/screenshots/rc4/](screenshots/rc4/README.md) (historical rc.4 record).

**Demo limits:** synthetic P10 only, `mock/replay`, demo-mode guarded, no
OpenRouter key, forced `local_only`; shared workspace without per-visitor reset
or per-session isolation; stateless login cookies; no live cloud calls or
network-blocking claim; several demo writes remain blocked (review/retry,
transaction metadata, goals). See [Known limitations](known-limitations.md).

**Historical status (rc.4, 2026-12-25):** local acceptance 15/15, 22 real-stack
screenshots, no console/page errors; public acceptance 15/15 via an ephemeral
Quick Tunnel with 22 public screenshots and 16 HTTP checks. Evidence:
`evidence/v1.0.0-rc.4/`. The 60-second rc.4 video was produced/verified; the
published YouTube video is the later v2 with a real n8n scene; the Social
Preview artwork remains approved with manual upload optional.

## 1. What the demo is

A one-command synthetic deployment for reviewing the user journey:

* **Overview / Accounts:** reconciled balances, cash flow, liquidity runway,
  allocation, recurring items and freshness indicators.
* **Documents:** preloaded synthetic statements/receipts with extraction
  evidence, reconciliation and review status.
* **Advisor:** typed intents and deterministic local answers (local-only mode
  in the demo).
* **Scenario Lab:** deterministic shocks and cash-flow comparisons calculated
  locally.
* **Privacy Inspector:** seeded read-only mock/replay decisions, consents and
  decision detail. One allowed mock decision exposes the already-masked typed
  DTO; two blocked decisions were denied before any provider call. New hybrid
  runs remain blocked by demo mode.
* **Benchmark & Security Lab:** read-only stored benchmark/security evidence
  (mock/replay; ST-01-ST-16 controls at capture time from the rc.4 evidence
  directory). The demo cannot start a new run.
* **Audit Trail:** local hash-chained events; the seeded allowed replay run has
  a correlation trace through the gateway decision.

It is not a live cloud assistant, not a public self-service account system and
not a showcase of live-provider quality. Hybrid/live calls and uploads are
disabled by design.

## 2. Run it

Prerequisites: Docker + Compose v2 and an operator `.env` for the base
services. The `Makefile` uses a separate Compose project (`pvcfo-demo`),
separate named volumes, a container prefix and non-default localhost ports so
it can run next to the local stack.

```bash
make demo-up            # isolated pvcfo-demo project, 127.0.0.1:28000 for the UI/API
make seed-demo          # seed the running pvcfo-demo stack from corpus v1 (P10)
```

Expected API/UI address: `http://127.0.0.1:28000` (masking 28001, gateway
28002). Use `make demo-up`; a plain `docker compose up` without a service
list also starts `n8n`, which is not part of the demo stack. The seed action
imports 100 synthetic documents (100 imports/statements/receipts), posts 955
transactions into 28 accounts, adds 5 holdings and 3 goals, and seeds the
mock/replay privacy evidence. It may take several minutes.

### Demo login

The public demo uses a **dedicated, intentionally public** synthetic-demo login,
not the private `.env` credentials:

```text
username: demo
password: synthetic-demo-2026
```

Both values can be overridden with `PVC_FO_DEMO_UI_USERNAME` /
`PVC_FO_DEMO_UI_PASSWORD`; defaults live in `docker-compose.demo.yml`. This
credential is public by design and must never be reused for a private vault or
with real financial data.

The override also forces a dedicated demo masking salt
(`pvcfo-demo-synthetic-salt-v1`, override with `PVC_FO_DEMO_MASKING_SALT`) so a
private-stack `MASKING_SALT` rotation cannot invalidate demo fingerprints, sets
`PVC_FO_AS_OF_DATE=2026-12-22`, blanks provider API keys, sets a 720-hour capture
TTL for the synthetic mock replay and mounts stored benchmark/security evidence
read-only. It still inherits base-service infrastructure values from `.env`
(database/Qdrant/internal service tokens); those are not exposed by the public
UI and a durable public deployment should use separate infrastructure secrets.

The demo profile is defined by `docker-compose.demo.yml` on top of the base
Compose file. It forces:

```text
PVC_FO_PROFILE=demo
PVC_FO_DEMO_MODE=true
PVC_FO_MODE=local_only
PVC_FO_HYBRID_ENABLED=false
PVC_FO_LIVE_CLOUD_ENABLED=false
PVC_FO_CLOUD_PROVIDER=mock
PVC_FO_MARKET_PROVIDER=fixture
PVC_FO_IMPORT_AUTO_COMMIT=false
```

Only the base services needed for the UI/API are started by the Makefile
(postgres, qdrant, api, masking-api, privacy-gateway, port-relay). Egress proxy
and n8n are not part of the demo stack. The queue worker remains enabled to
process the seeded import/index jobs. The public demo request quota is
`PVC_FO_DEMO_RATE_LIMIT_PER_MINUTE=240` (demo override; the private-demo default
is 40), and the login limiter is 10/min per client.

## 3. Synthetic dataset used

`pvcfo/demo/seed.py` defaults to corpus profile **P10** (held-out test profile,
36 months, EUR base, CHF FX account, investment holdings, 951 statement rows).
P10 exists only for synthetic evaluation; do not tune models or privacy
thresholds on it. The corpus has 10 fictitious profiles; only P10 is imported
by default. The seed path uses the real ingestion pipeline, then adds holdings,
goals, public market fixtures and recurring candidates. No network is needed
beyond the local Qdrant/DB.

Regeneration/traceability of the synthetic data is documented in
[`synthetic-corpus.md`](synthetic-corpus.md) and the corpus README. The source
corpus is released under CC0-1.0; the generator is Apache-2.0.

## 4. Demo walkthrough

1. **Open** the demo. The UI shows the synthetic-data/demo-mode badges and
   `mock/replay` provider label. No live cloud is configured.
2. **Overview** — confirm net worth, asset/liability split, cash-flow chart,
   liquidity runway, accounts, recurring list and source-date freshness. The
   demo uses `as_of = 2026-12-22` and frozen synthetic history ending
   2026-11-30.
3. **Documents** — open a seeded statement/receipt, inspect extracted rows,
   reconciliation status, source page/evidence and import status. In demo mode
   creating imports/uploads is blocked. Review/retry and other local mutation
   routes (for example transaction/goal corrections) are **not** all covered by
   the demo guard; an authenticated visitor can still call them. Do not assume
   the whole workspace is read-only. Do not expect upload to work.
4. **Advisor** — select an intent and preview or run in **Local Only** mode. The
   answer is deterministic and evidence-backed. Strict/Controlled modes are
   rejected in demo mode; this is intentional.
5. **Scenario Lab** — adjust an income/expense shock or planned purchase and
   compare metrics. Values are calculated locally; the golden preset is a good
   smoke test.
6. **Privacy Inspector** — seeded read-only evidence is available:
   * Allowed: `3e0ebc56f5f04adbacb127ca842c6999` (`RESPONSE_VALIDATED`,
     mock/replay, spending summary). The capture panel is labelled
     `DEMO · MASKED ONLY` and shows the fixed outbound request with the typed
     DTO bands (`dominant_category`, `horizon_months`, `intent`,
     `net_savings_band`, `schema_version`, `spending_pace_band`). Headers and
     `body_raw` are not returned in demo mode.
   * Blocked: `demo-replay-blocked-forbidden-field` (`FORBIDDEN_FIELD`, an
     attempted extra `merchant` field) and
     `demo-replay-blocked-missing-consent` (`CONSENT_MISSING`). No capture is
     created for a blocked attempt.
   * New hybrid runs cannot be started. The seeded consent is historical and
     expires; the replay decision/capture remains inspectable for the capture
     TTL.
7. **Benchmark & Security** — shows stored evidence mounted read-only. At
   capture time the benchmark report was labelled `mock/replay` with
   `live: BLOCKED`, and the security controls showed stored ST-01-ST-16
   evidence from release **`v1.0.0-rc.4`**. The demo cannot run either. Public-
   visible benchmark data must be synthetic replay/mock evidence, not live
   claims.
8. **Audit Trail** — search by run/import/document correlation id and inspect
   events and chain verification. The seeded allowed run provides a correlation
   trace with the gateway decision; the chain verified valid at capture time.
9. **Reset** — there is no per-session reset. To reset all demo state, stop the
   demo project and delete its named volumes (destructive, operator-only), then
   start and seed again. For a data-only schema reset, the seed CLI supports
   `--reset`; it drops and recreates the application schema and must be used
   only on a disposable demo instance. Named volumes are preserved by `make
   demo-down`.

## 5. Demo-mode restrictions

The API enforces (not just the UI):

* no uploads or imports (`not_demo` dependency; `/v1/imports` returns
  `DEMO_RESTRICTED`);
* no hybrid advisory requests; only local-only advice;
* no live cloud (provider and live flags are forced off by the override; the
  effective provider is still mock);
* no benchmark/security lab runs, no market refresh, no evidence writes;
* read-only stored benchmark/security evidence;
* request quota `PVC_FO_DEMO_RATE_LIMIT_PER_MINUTE` (240/min for the public
  demo override; 40/min private-demo default), plus a 10/min login limiter.

The demo's provider label remains `mock/replay`. Displayed evidence does not
imply live cloud calls. The API `/v1/demo/status` reports the restrictions and
`demo_mode`.

## 6. AC-11 acceptance status (`v1.0.0-rc.4`)

### Local isolated demo

`node tests/e2e/rc4-demo.mjs` (with `RC4_BASE_URL=http://127.0.0.1:28000`)
logged in through the UI, inspected a synthetic checking statement and its
reconciliation, ran the golden Scenario Lab preset, viewed allowed/blocked
privacy payloads, opened the audit trace, checked benchmark/security evidence,
and verified access restrictions from both desktop and mobile contexts.

All 15 checks passed, with zero browser console/page errors:

`demo_mode`, `synthetic_data`, `anonymous_denied`, `anonymous_no_data_leak`,
`session_cookie_isolation`, `csrf_enforced`, `demo_guards_enforced`,
`replay_labels_visible`, `allowed_payload_inspected`,
`blocked_payload_inspected`, `decision_trace_verified`,
`benchmark_evidence_verified`, `security_controls_verified`,
`scenario_changed_and_recomputed`, `no_browser_errors`.

Evidence:

* [`evidence/v1.0.0-rc.4/screenshots/local-acceptance.json`](../evidence/v1.0.0-rc.4/screenshots/local-acceptance.json)
* [`evidence/v1.0.0-rc.4/screenshots/manifest.json`](../evidence/v1.0.0-rc.4/screenshots/manifest.json)
* [`evidence/v1.0.0-rc.4/screenshots/version-and-build-verification.json`](../evidence/v1.0.0-rc.4/screenshots/version-and-build-verification.json)
  — local/demo image labels, health `1.0.0rc4`, frontend meta `1.0.0-rc.4`,
  topbar release label, and demo login session (`live_cloud_enabled=false`)
* [`docs/screenshots/rc4/README.md`](screenshots/rc4/README.md)

### Historical public quick-tunnel demo (retired)

The rc.4 harness was run with `RC4_MODE=public` against an ephemeral Quick
Tunnel after starting a local tunnel (the old tunnel URL is retired and not a
durable link; `RC4_BASE_URL` must be supplied explicitly):

```bash
cloudflared tunnel --url http://127.0.0.1:28000 --no-autoupdate \
  --edge-ip-version 4 --protocol http2
```

The public run passed the same 15 checks for desktop and mobile, captured 22
public-URL screenshots, and passed 16 independent HTTP checks
(`evidence/v1.0.0-rc.4/public-demo/http-checks.json`). The public URL returned
200 for the UI and health endpoints; anonymous `/v1/overview` and
`/v1/privacy/decisions` returned 401 `AUTH_REQUIRED` with no ledger/decision
data; demo-guarded benchmark/upload/market/hybrid writes returned 403
`DEMO_RESTRICTED`; writes without CSRF returned 403 `CSRF_INVALID`; a second
cookieless client remained denied.

Evidence:

* [`evidence/v1.0.0-rc.4/public-demo/acceptance.json`](../evidence/v1.0.0-rc.4/public-demo/acceptance.json)
* [`evidence/v1.0.0-rc.4/public-demo/README.md`](../evidence/v1.0.0-rc.4/public-demo/README.md)
* [`evidence/v1.0.0-rc.4/public-demo/http-checks.json`](../evidence/v1.0.0-rc.4/public-demo/http-checks.json)
* [`evidence/v1.0.0-rc.4/public-demo/screenshots/`](../evidence/v1.0.0-rc.4/public-demo/screenshots/)

**Public URL status:** the URL is an ephemeral Cloudflare Quick Tunnel. It has
no uptime guarantee and was kept running at report time. It should be stopped
when no longer needed (`kill <cloudflared-pid>`). It is not a durable reviewed
deployment.

### Access restrictions and session isolation

Verified:

* anonymous data routes are denied (401, no workspace/ledger/decisions);
* a second browser context/cookieless client is independent and denied;
* the session cookie is HttpOnly with SameSite=Lax; the readable CSRF cookie is
  required for writes; a missing CSRF header gives 403 `CSRF_INVALID`;
* demo guards return 403 `DEMO_RESTRICTED` even after login with CSRF;
* allowed mock capture has zero headers, no `body_raw`, and only the typed DTO
  fields; blocked attempts have no capture;
* audit trace chain valid; benchmark label `mock/replay` / `live: BLOCKED`.

Not provided (see [Known limitations](known-limitations.md)):

* per-visitor workspace isolation, per-session reset, or server-side logout
  denylist;
* full read-only enforcement of every local mutation route;
* a durable reviewed reverse proxy/VPS/TLS deployment with a stable domain.

### Replay status and separate live synthetic evidence

The public demo is replay/mock-only and labels this on the login, shell,
Privacy Inspector and Benchmark pages. The separate live synthetic-provider
evidence remains in [`benchmark-live.md`](benchmark-live.md) and
`evidence/v1.0.0-rc.2/benchmark-live/`; it is not displayed as a live run by the
demo. The repository URL is <https://github.com/SergeyGer/PrivateVault-CFO>.
The public video is <https://youtu.be/G3Ae4k0_Zo0>; durable video/caption
archive: [docs/video/README.md](video/README.md).

## 7. Demo safety

* Use only the synthetic corpus/profile; never put real statements in the demo
  workspace, even locally.
* Do not enable hybrid/live flags in the demo project. Do not reuse the demo
  public credential, dedicated salt, or demo volumes for a private instance.
* Use a separate Compose project name and volumes; do not point the demo at
  private data volumes. The Makefile default uses project `pvcfo-demo`.
* For a durable public deployment, still require a reviewed VPS/reverse proxy
  with TLS, per-visitor isolation/reset, server-side session revocation, fully
  read-only local writes, separate infrastructure secrets, and a stable domain
  with monitoring. The quick tunnel does none of those.
