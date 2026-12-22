# Dev-only mock API

`mock-api.mjs` is a **development preview server** for the PrivateVault CFO UI.
It exists so the seven screens can be built, reviewed and screenshotted
without the FastAPI backend. It is never imported by `src/`, never included in
`apps/web/dist`, and **must not be cited as evidence**. Every number, score,
control status, decision and audit event it returns is synthetic fixture
content.

- **Runtime:** Node 22 stdlib only (`http`, `fs`, `path`, `crypto`, `url`).
- **Bind:** `127.0.0.1` only. Default http://127.0.0.1:8010.
- **UI:** serves `apps/web/dist` at `/` (SPA fallback), so build first.
- **API:** representative responses for every `/v1` endpoint in
  `docs/api-contract.md`, including cookie auth + CSRF checks, imports
  (upload/review/retry), advice preview/runs with consent tokens, the scenario
  engine (with the golden-case numbers), privacy decisions/captures/consents,
  benchmarks, ST-01–16 controls, hash-chained audit events and traces.
- **State:** in memory, reset on restart. No persistence. No outbound network
  calls and no request-body logging.

## Run

```bash
cd apps/web
npm run build && npm run mock
# open http://127.0.0.1:8010
```

Default login for the mock is `demo` / `vault-demo`. Those are **mock-only**
credentials and are not shown by the UI. Override them with `MOCK_USERNAME`
and `MOCK_PASSWORD`.

The API client requires the `X-CSRF-Token` header on mutations. A plain `curl`
session can read the token from the `pvcfo_csrf` cookie after login (or copy
`csrf_token` from the login response).

## Environment switches

| Variable | Default | Effect |
| --- | --- | --- |
| `MOCK_PORT` | `8010` | Port on `127.0.0.1`. |
| `MOCK_USERNAME` | `demo` | Login username. |
| `MOCK_PASSWORD` | `vault-demo` | Login password. |
| `MOCK_HYBRID` | `1` | `0` disables Strict/Controlled hybrid modes and returns 403 `HYBRID_DISABLED` for hybrid previews. |
| `MOCK_DEMO` | `0` | `1` sets `demo_mode`, adds demo restrictions, and blocks uploads, benchmark/control runs and market refresh (403 `DEMO_MODE_RESTRICTED`). |
| `MOCK_LIVE` | `0` | `1` relabels the fixture provider as `live` (deepseek/deepseek-chat) and changes capture URLs/labels. No network egress is added. |
| `MOCK_RUN_STATE` | `valid` | Hybrid run outcome to preview: `valid`, `denied`, `degraded`, `rejected_proposal`. |
| `MOCK_GATEWAY_DOWN` | `0` | `1` makes `/v1/privacy/decisions` report the gateway unavailable (empty list) and decision detail return 503. |

Session flags in `/v1/auth/session`, `/v1/advice/intents` and
`/v1/privacy/status` follow these switches.

## Fixture notes

- The workspace is Personal / EUR / conservative / synthetic. Accounts include
  a giro account, savings, an investment depot, a credit card and a car loan;
  totals reconcile across `/v1/accounts`, `/v1/overview` and
  `/v1/ledger/snapshot`.
- Seed imports cover: a review-required statement with a closing-balance
  mismatch and seven rows with evidence, a committed statement with ledger
  transactions, a receipt with two possible matching transactions, a failed
  scan, and a CSV job that transitions from `PROCESSING` to `REVIEW_REQUIRED`
  while the UI polls.
- Uploaded files become synthetic review jobs (PDF → statement with a
  deliberate reconciliation mismatch that can be fixed via `correct`, CSV →
  rows, images → receipt). Approving a reconciled job moves it to `COMMITTED`
  with `INDEX_PENDING`, then the mock lazily marks it `INDEXED`.
- The scenario engine implements the adjustment parameter names in
  `docs/engineering-contracts.md` §3.4. Golden case: explicit baseline
  30,000 / 4,500 / 2,800 over 12 months gives baseline end cash 50,400; stress
  with 100% income loss for months 1–3 and a 15,000 purchase in month 6 gives
  months 3/6/12 = 21,600 / 11,700 / 21,900. Monte Carlo uses a seeded PRNG.
- Seeded gateway decisions cover `RESPONSE_VALIDATED`, `DENIED`,
  `DEGRADED_LOCAL`, `REJECTED_RESPONSE` and `LOCAL_ONLY`; one capture is
  expired to exercise `capture_expired`. Captured outbound bodies show the
  exact body a provider would receive (OpenAI-compatible chat completion with
  the typed DTO as the user message) and redact Authorization.
- Page previews are generated SVG documents (`image/svg+xml`) so the mock has
  no binary dependencies. The real API returns PNG pages; the UI works with
  both. CSV jobs return 404 for page images.
- Benchmark arms A–F, aggregate metrics and ST-01–ST-16 statuses are
  illustrative fixtures. They deliberately include a full-context arm with
  leakage events, a regressed-validator arm and one `BLOCKED` control so every
  UI state can be reviewed. **Do not cite these values.** Real benchmark and
  control evidence belongs under `evidence/` and the real report files.
- Audit events are real SHA-256 hash chains over the mock's own events and
  `/v1/audit/verify` recomputes them. That demonstrates the tamper-evident
  format only; it says nothing about the real service's chain.

## Endpoint coverage

Implemented: `/health/live`, `/health/ready`, `/v1/auth/{session,login,logout}`,
`/v1/accounts`, `/v1/overview`, `/v1/ledger/snapshot`, `/v1/fx`,
`/v1/portfolio`, `/v1/goals` (GET/POST), `/v1/transactions` (GET/PATCH),
`/v1/imports` (GET/POST), `/v1/automation/imports`, `/v1/imports/{id}`,
`/v1/imports/{id}/review`, `/v1/imports/{id}/retry`,
`/v1/documents/{id}/pages/{page}`, `/v1/documents/{id}/file`,
`/v1/advice/intents`, `/v1/advice/preview`, `/v1/advice/runs` (GET/POST),
`/v1/advice/runs/{id}`, `/v1/audit` (list/verify/trace),
`/v1/privacy/status`, `/v1/privacy/policies`, `/v1/privacy/decisions`,
`/v1/privacy/decisions/{run_id}`, `/v1/privacy/consents`,
`/v1/privacy/consents/{id}/revoke`, `/v1/scenarios`, `/v1/forecast`,
`/v1/benchmarks` (GET/POST run), `/v1/security/controls` (GET/POST run),
`/v1/rag/search`, `/v1/market/status`, `/v1/market/refresh`,
`/v1/demo/status`.

Errors use the contract's `{"error":{"code","message","details"}}` shape;
unknown routes return 404 JSON, oversize bodies 413, bad CSRF 403 and
unauthenticated data calls 401 `AUTH_REQUIRED`.
