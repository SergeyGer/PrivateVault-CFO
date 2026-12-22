# PrivateVault CFO — Product UI (FR-20)

The local-first cockpit for PrivateVault CFO. It renders the seven workspaces
from `docs/api-contract.md` — Overview, Documents, Advisor, Scenario Lab,
Privacy Inspector, Benchmark & Security Lab and Audit Trail — plus the sign-in
screen. Everything is served from this origin: no CDN scripts, no external
fonts, no analytics, no telemetry, no remote images.

- **Stack:** React 19 + TypeScript 5.9 (strict) + Vite 7. Runtime dependencies
  are only `react` and `react-dom`. Charts, icons, dropzone, hash router and
  the API client are hand-written.
- **Build:** `apps/web/dist` (`base: '/'`); served by the FastAPI backend at `/`
  or by the dev mock described below.
- **API:** same-origin relative `/v1/...` only, with cookies and CSRF.

## Commands

Requires Node 22 and npm 10.

```bash
cd apps/web
npm install            # installs React, Vite and TypeScript (package-lock.json is committed)
npm run typecheck      # tsc --noEmit
npm run build          # tsc --noEmit && vite build -> ./dist
npm run dev            # Vite dev server on http://127.0.0.1:5173
npm run preview        # serve ./dist on http://127.0.0.1:4173 (does not proxy the API)
npm run mock           # dev-only mock API + UI at http://127.0.0.1:8010
```

`npm run dev` proxies `/v1` and `/health` to `http://127.0.0.1:8000` (override
with `PVCFO_BACKEND_URL`). The dev server binds to `127.0.0.1`. `npm run build`
is the same build invoked by the repository root's `make web-build`.

For a production-like local check, either let the FastAPI service serve
`apps/web/dist` at `/`, or build and run the dev mock.

## Local API contract used by the UI

`src/api.ts` is the single API boundary.

- Base URL is empty: every call is a relative `/v1/...` request with
  `credentials: 'include'` and `cache: 'no-store'`.
- Mutations are `POST`, `PATCH`, `PUT` or `DELETE`. The readable `pvcfo_csrf`
  cookie (or the session response's `csrf_token`, used as a fallback) is sent
  as `X-CSRF-Token`. `GET /v1/auth/session` and `POST /v1/auth/login` are the
  only calls that do not trigger the global "session ended" event on `401`.
- Errors are normalised to `ApiError { status, code, message, details }` from
  `{"error":{"code","message","details"}}`. 422 validation details, 403
  `HYBRID_DISABLED`, 409 `SNAPSHOT_CHANGED`/`CONSENT_*`, 503
  `GATEWAY_UNAVAILABLE` and 501 are handled explicitly on the screens. A 401
  from a data endpoint returns the app to the login screen.
- Requests are abortable; in-flight loads are aborted on unmount or when the
  selected document/run changes. Mutating actions expose loading/disabled
  states and `aria-busy`.
- Uploads use `multipart/form-data` (`file`, optional `kind`, `account_id`,
  `mapping`, `auto_commit`) and never set `Content-Type` manually.
- Page previews use `<img src="/v1/documents/{id}/pages/{page}">`; originals
  are downloaded through `/v1/documents/{id}/file`. Neither is requested for
  CSV imports (no page image).
- Advice previews and runs follow the contract exactly: previews never start a
  run, hybrid runs require the consent token returned by the preview, and run
  calls send an `Idempotency-Key`.

Auth state lives in `src/App.tsx`: boot via `/v1/auth/session`, login form,
sign-out, and a `401` listener that returns to the sign-in screen. No
credentials or password are stored in the browser.

## Screens

All screens have a loading skeleton, an empty state and an error state with
retry where the API exposes one. 501/503 responses are shown as honest
"not available on this running API" messages; nothing is fabricated.

- **Login** — product identity, local/private framing, synthetic/demo notice,
  no default credentials shown. `pvcfo_session` stays HttpOnly; the password
  is only sent to the local API.
- **Overview** — net worth, assets, liabilities, liquid funds, monthly
  income/expenses/net savings, savings rate, liquidity runway with band,
  hand-built accessible SVG cash-flow chart + data table, allocation donut,
  accounts (masked identifiers, FX-stale markers), liabilities, recurring
  items, goals, and a data-freshness strip (FX/market staleness, last import).
- **Documents** — upload dropzone limited to PDF/PNG/JPEG/CSV (20 MB, client
  format guard, optional account + CSV mapping JSON), import queue with status
  chips and polling for active jobs, detail panel with document metadata,
  review reasons, reconciliation (issued vs computed closing), receipt linking,
  source preview (page image) beside selected-row evidence (masked snippet;
  raw source text only on request), editable row corrections with a
  stage → apply flow, approve/reject with confirmation, retry and index status.
  Approve is a separate explicit step after reconciliation; a mismatch is
  surfaced before any write.
- **Advisor** — intent selector, parameters per intent, optional local-only
  question, mode selector (Local Only / Strict Hybrid / Controlled Hybrid)
  with disabled reasons from `/v1/advice/intents` and session flags. Preview
  disclosure shows policy id/version/digest, destination and provider label
  (`mock/replay` vs live), purpose, exact typed features as table + JSON,
  feature digest, disclosure budget and consent expiry. `Allow & run` is an
  explicit gold action and never automatic; `Run locally` is always available.
  Results show the deterministic local answer, "Locally calculated", and for
  hybrid runs "AI proposes. Code verifies." with gateway state
  (accepted/rejected/denied/degraded), reason codes, provider/model, capture
  digest, validation details, local recalculated values and an audit link.
  Recent runs can be reopened.
- **Scenario Lab** — ledger-derived or explicit baseline, horizon, income and
  expense shocks, planned purchase (month/amount/currency), FX shock, asset
  drawdown, rate change (bps), Monte Carlo toggle (paths/seed). "Load golden
  preset" fills 30,000 / 4,500 / 2,800 with income loss in months 1–3 and a
  15,000 purchase in month 6. The UI posts `BASE` + `STRESS` scenarios,
  renders the baseline-vs-stress cash path, min cash, first shortfall, runway,
  end cash, net-worth impact, full metrics, Monte Carlo probability/percentiles
  and assumptions. Every result carries the "Locally calculated" badge; 422
  validation messages are shown verbatim with sanitized details.
- **Privacy Inspector** — effective mode, provider (always labelled
  `mock/replay` or live), destination, budgets, TTLs and gateway status;
  decision log with state filters (allowed, blocked, degraded, rejected,
  local), selected decision detail with reasons, policy/DTO/capture digests,
  disclosure usage, and an authorized local outbound-body viewer (headers,
  parsed body, raw bytes, SHA-256). Unavailable/expired captures show a clear
  `capture_expired` state. Consents can be revoked with a two-step confirm.
  Policy metadata cards show allow-lists only (no secrets).
- **Benchmark & Security Lab** — stored arms A–F table (utility, numeric
  accuracy, proposal validity, evidence consistency, leakage events, failures,
  mean latency), privacy/retrieval/forecast metrics, provenance and file paths,
  prominent `mock/replay` and `live: BLOCKED` labels when reported, run
  benchmark / negative-controls buttons with progress and demo-mode
  restrictions, and the ST-01–ST-16 matrix with PASS/FAIL/NOT_RUN/BLOCKED
  badges and evidence. Missing reports render as unavailable states.
- **Audit Trail** — verification badge from `/v1/audit/verify` (valid, broken
  with first broken sequence, or unavailable), search by correlation/run/
  import/document/consent id, event log with payload summaries, and a
  drilldown (`/v1/audit/{id}`) showing events plus the run, policy,
  snapshot/feature digests, validator, fallback, final answer, gateway
  decision and import details. Links to the matching privacy decision.

## Design notes

- **Private-vault visual language:** deep ink-green surfaces, emerald data
  accents and restrained gold, with a serif display face for headings and
  monospace figures for money. Tokens live at the top of `src/styles.css`.
  Typography uses a system font stack only; favicon and all icons are inline
  SVG.
- **Layout:** sticky left rail on desktop (primary navigation, privacy
  posture, sign-out); sticky top bar with persistent `Synthetic data`/`Demo
  mode` and provider badges; horizontally scrollable primary nav under the top
  bar below 1000 px. Charts scale via `viewBox`. No horizontal page overflow
  at 390 px.
- **Accessibility:** skip-to-content control, header/aside/nav/main/footer
  landmarks, one `h1` per screen, labelled sections and form controls,
  field-level errors, `aria-live` for async outcomes, table captions, SVG
  chart titles/descriptions and data-table fallbacks, visible `:focus-visible`
  outlines, and `prefers-reduced-motion` handling. No mouse-only actions; the
  dropzone has a real button opening the file input.
- **Safe rendering:** all API text is rendered as React text nodes. There is no
  `dangerouslySetInnerHTML`, no HTML injection, no `eval`, and no client-side
  logging of payloads. Audit links only accept validated local hash routes;
  the API's `audit_url` must match `/v1/audit/<safe-id>`. External links are
  not rendered from API data.
- **Status chips** map API states to consistent tones (`src/components/ui.tsx`
  `statusMeta`) — gateway states, run states, import states, index status,
  consent status and control statuses.
- **Charts:** custom SVG in `src/components/charts.tsx` (cash-flow bars + net
  line, allocation donut, scenario lines, generic advisor chart) with legend,
  tooltips via `<title>` and a "View chart data as a table" fallback.

## Mock mode (preview without the backend)

`npm run build && npm run mock` starts the dev-only Node server in
`mock/mock-api.mjs` at `http://127.0.0.1:8010`. It serves `dist/` at `/` and
representative synthetic fixture responses for every endpoint the UI calls
(auth/session, overview/accounts/transactions, imports + upload/review/retry,
SVG page previews, advice intents/preview/runs, privacy decisions/captures/
consents, scenarios, forecast, benchmarks/controls, audit chain/traces).
Default login: `demo` / `vault-demo` (override with `MOCK_USERNAME` /
`MOCK_PASSWORD`). More switches are documented in
[`mock/README.md`](mock/README.md). The mock is never imported by the app or
included in the build. Its benchmark/control numbers and all other values are
illustrative fixture content — **not evidence** and not release results.

Screenshots captured from this mock live in `docs/screenshots/` with captions
in `docs/screenshots/README.md`.

## Environment variables

| Variable | Used by | Purpose |
| --- | --- | --- |
| `PVCFO_BACKEND_URL` | `vite.config.ts` (dev) | Local API target for the `/v1` and `/health` dev proxy; default `http://127.0.0.1:8000`. |
| `MOCK_PORT` | dev mock | Port on `127.0.0.1`; default `8010`. |
| `MOCK_USERNAME` / `MOCK_PASSWORD` | dev mock | Demo login; defaults `demo` / `vault-demo`. |
| `MOCK_HYBRID` | dev mock | `1` enables Strict/Controlled hybrid previews; `0` disables them with reasons. |
| `MOCK_DEMO` | dev mock | `1` enables demo-mode flags and write restrictions. |
| `MOCK_LIVE` | dev mock | `1` labels the fixture provider as live (still no network egress). |
| `MOCK_RUN_STATE` | dev mock | `valid` (default), `denied`, `degraded`, `rejected_proposal` to preview gateway outcomes. |
| `MOCK_GATEWAY_DOWN` | dev mock | `1` simulates the gateway offline for privacy views. |

The production bundle has no runtime configuration; all feature flags come
from the backend's `/v1/auth/session` response. The UI never asks for or
stores provider keys.

## End-to-end tests

Playwright specs live in [`../../tests/e2e`](../../tests/e2e) and target the
real app at `http://127.0.0.1:8000` by default (override `E2E_BASE_URL`).
Tests sign in through the UI and skip only when a capability is explicitly
disabled by the instance (for example hybrid modes or an absent benchmark
report). They exercise login, overview, documents, advisor local run + hybrid
preview, the scenario golden case, privacy inspector, benchmark/security, audit
trail and a mobile viewport pass. See
[`../../tests/e2e/README.md`](../../tests/e2e/README.md).

```bash
cd tests/e2e
npm ci
npx playwright install chromium   # one-time
E2E_BASE_URL=http://127.0.0.1:8000 \
E2E_USERNAME=... E2E_PASSWORD=... \
npm test
```

## File map

```
index.html, vite.config.ts, tsconfig.json, package.json, package-lock.json
public/favicon.svg
src/main.tsx                  boot
src/App.tsx                   auth gate, hash routes, error boundary
src/api.ts                    typed fetch client, CSRF, auth events
src/types.ts                  API contract types
src/format.ts                 money/date/label/error helpers
src/hooks.ts                  useAsync, polling, hash router, countdown
src/styles.css                design system (tokens, shell, primitives)
src/components/               Shell, icons, UI primitives, SVG charts
src/screens/                  Login, Overview, Documents, Advisor, Scenario,
                              Privacy, Benchmark, Audit (+ screen CSS)
mock/mock-api.mjs             dev-only mock server (Node stdlib)
```

## Known notes

- CSV imports have no page preview; the UI shows an explicit fallback and keeps
  row-level evidence (when the API provides it) visible.
- The explicit scenario baseline exposes cash, income and expenses only;
  investment/FX/debt exposures are zero for those runs. Use the ledger-derived
  baseline to include them.
- If `GET /v1/security/controls`, `/v1/privacy/policies` or another optional
  read is not implemented by a running API, the corresponding panel shows an
  unavailable/error state and the rest of the cockpit keeps working.
- The dev mock serves page previews as SVG placeholders; the real API returns
  rendered PNG pages. The UI's `<img>` preview works with both.
