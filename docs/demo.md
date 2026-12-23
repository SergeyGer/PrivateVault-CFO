# Synthetic demo

Status (`v1.0.0-rc.2`): an isolated, authenticated demo profile exists in code
and Compose; it has **not** been deployed publicly and has not passed the
public acceptance run (`AC-11`, `FR-21`). No rc.2 real-stack screenshots or
public-demo browser run exist. All data in this demo is synthetic. The
screenshots in [docs/screenshots/](screenshots/) were captured against the UI
**dev mock**, not this demo stack, and are not evidence.

## 1. What the demo is

A one-command synthetic deployment for reviewing the user journey:

* Overview / Accounts: reconciled balances, cash flow, liquidity runway,
  allocation, recurring items and freshness indicators.
* Documents: preloaded synthetic statement/receipt documents with extraction
  evidence and review status.
* Advisor: typed intents and deterministic local answers (local-only mode in
  the demo).
* Scenario Lab: local deterministic shocks and cash-flow comparisons.
* Privacy Inspector: read-only decision/consent evidence, **if** evidence has
  been preloaded or produced. Demo mode itself cannot run hybrid calls.
* Benchmark & Security Lab: read-only reports from local benchmark/security
  evidence endpoints, if available. The demo cannot start a new run.
* Audit Trail: local, hash-chained events with verification.

It is not a live cloud assistant, not a public self-service account system and
not a showcase of live-provider quality. Hybrid/live calls and uploads are
disabled by design.

## 2. Run it

Prerequisites: Docker + Compose v2, built images, and the usual local `.env`
secrets. The `Makefile` uses a separate Compose project (`pvcfo-demo`), separate
named volumes, a container prefix and non-default localhost ports so it can run
next to the local stack.

```bash
make demo-up            # isolated pvcfo-demo project, local port 28000 for the UI/API
make seed-demo          # seed the running pvcfo-demo stack from corpus v1 (P10)
```

Expected API/UI address: `http://127.0.0.1:28000` (masking 28001, gateway
28002). Sign in with `PVC_FO_UI_USERNAME` / `PVC_FO_UI_PASSWORD` from `.env`;
the login is still required locally. The seed action writes the selected
synthetic profile into the demo workspace and may take some time because it
imports statements through the real pipeline and indexes masked chunks.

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
and n8n are not part of the demo stack. The queue worker is still enabled to
process the seeded import/index jobs.

## 3. Synthetic dataset used

`pvcfo/demo/seed.py` defaults to corpus profile **P10** (held-out test profile,
36 months, EUR base, CHF FX account, investment holdings, 951 statement rows).
P10 exists only for synthetic evaluation; do not tune models or privacy
thresholds on it. The corpus has 10 fictitious profiles; only P10 is imported
by default. The seed path uses the real ingestion pipeline, then adds holdings,
goals, public market fixtures and recurring candidates. No network is needed
beyond the local Qdrant/DB.

Regeneration/traceability of the synthetic data is documented in
[docs/synthetic-corpus.md](synthetic-corpus.md) and the corpus README. The
source corpus is released under CC0-1.0; the generator is Apache-2.0.

## 4. Demo walkthrough

1. **Open** the demo. The UI should show the synthetic-data badge and
   `mock/replay` provider label. No live cloud is configured.
2. **Overview** — confirm net worth, asset/liability split, cash-flow chart,
   liquidity runway, accounts, recurring list and source-date freshness. The
   demo uses `as_of = 2026-12-22` and frozen synthetic history ending
   2026-11-30.
3. **Documents** — open a seeded statement/receipt, inspect extracted rows,
   reconciliation status, source page/evidence and import status. In demo mode
   creating imports/uploads is blocked. Review/retry and other local mutation
   routes (for example transaction/goal corrections) are **not** all covered by
   the demo guard; an authenticated owner can still call them. Do not assume
   the whole workspace is read-only. Do not expect upload to work.
4. **Advisor** — select an intent (for example Goal feasibility) and preview or
   run in **Local Only** mode. The answer is deterministic and evidence-backed.
   Strict/Controlled modes are rejected in demo mode; this is intentional.
5. **Scenario Lab** — adjust an income/expense shock or planned purchase and
   compare metrics. Values are calculated locally; the golden preset is a good
   smoke test.
6. **Privacy Inspector** — view read-only decisions and consents if present;
   raw captures are masked/unavailable in demo mode. New hybrid runs cannot be
   started, so an empty decision list is expected on a fresh seed. Preloading
   recorded mock decisions is a deployment step that has not been implemented
   in the demo seed.
7. **Benchmark & Security** — shows stored report/control evidence when the API
   endpoints and files exist. The demo cannot run either. Public-visible
   benchmark data must be synthetic replay/mock evidence, not live claims.
8. **Audit Trail** — search by run/import/document correlation id and inspect
   events and chain verification. The UI may show a "chain valid" indicator
   for the demo workspace.
9. **Reset** — there is no per-session reset. To reset all demo state, stop the
   demo project and delete its named volumes (destructive, operator-only), then
   start and seed again. For a data-only schema reset, the seed CLI supports
   `--reset`; it drops and recreates the application schema and must be used
   only on a disposable demo instance. Named volumes are preserved by `make
   demo-down`.

## 5. Demo-mode restrictions

The API enforces (not just the UI):

* no uploads or imports (`not_demo` dependency; `/v1/imports` returns a
  demo-restricted error);
* no hybrid advisory requests; only local-only advice;
* no live cloud (provider and live flags are forced off by the override and
  provider effective selection would still choose mock);
* no benchmark/security lab runs, no market refresh, no evidence writes;
* read-only evidence views;
* request quota `PVC_FO_DEMO_RATE_LIMIT_PER_MINUTE` (default 40 requests/min).

The demo's provider label must remain `mock/replay`. If evidence is displayed,
the demo must not imply live cloud calls. The API `/v1/demo/status` reports the
restrictions and `demo_mode`.

## 6. What is missing for AC-11

* No public deployment (VPS/container project) has been made.
* The demo login still uses the local owner credentials; a public visitor
  flow with isolated sessions is not implemented or tested.
* Per-session reset/isolation is not implemented; data persists until an
  operator resets it.
* No seeded historical gateway decisions/captures for visitors to inspect
  allowed/blocked payloads; hybrid execution is blocked in demo mode. The
  public acceptance story requires pre-recorded mock evidence or an explicitly
  designed read-only synthetic lab.
* The benchmark/security API routes now exist. A benchmark report generated
  before the demo image build is included from `benchmarks/results/` and may be
  visible with its mock/replay label; the security controls evidence is under
  `evidence/` and may be unavailable in the container unless preloaded. Demo
  mode blocks new runs. No evidence of this demo passing a mobile/desktop
  Playwright run exists.
* Demo mode blocks upload creation, hybrid/live, lab runs and market refresh,
  but not every local write route (review/retry, transaction metadata, goal
  edits). A public demo would need those paths restricted or isolated per
  visitor; no per-session isolation exists.
* The video (AC-12) and social-preview artwork are not produced.

Treat these as release blockers for a public demo, not as fine print.

## 7. Demo safety

* Use only the synthetic corpus/profile; never put real statements in the demo
  workspace, even locally.
* Do not enable hybrid/live flags in the demo project. Do not reuse the demo
  `.env`/keys for a private instance.
* Use a separate Compose project name and volumes; do not point the demo at
  private data volumes. The Makefile default uses project `pvcfo-demo`.
* If exposing any demo publicly later: terminate TLS at a reviewed reverse
  proxy, isolate the host, apply quotas/rate limits, use read-only synthetic
  evidence, and have a documented reset/data-refresh procedure. None of that is
  evidenced yet.
