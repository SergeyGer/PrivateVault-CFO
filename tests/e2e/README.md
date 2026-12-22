# Playwright E2E — PrivateVault CFO cockpit (FR-20)

These specs verify the **real** app served by the FastAPI backend. They are
independent of the dev mock, which is only used to capture reference
screenshots.

## Setup

```bash
cd tests/e2e
npm ci
npx playwright install chromium     # one-time; `npx playwright install-deps chromium` on minimal Linux
```

## Run against the real backend

Start the backend so that the built UI is served at `/` (default
`http://127.0.0.1:8000`) and seed the synthetic workspace if you want the
documents/benchmark/privacy screens populated.

```bash
E2E_BASE_URL=http://127.0.0.1:8000 \
E2E_USERNAME="$PVC_FO_UI_USERNAME" E2E_PASSWORD="$PVC_FO_UI_PASSWORD" \
npm test
```

- `E2E_BASE_URL` (default `http://127.0.0.1:8000`), `E2E_USERNAME`,
  `E2E_PASSWORD` are the supported variables. As a convenience the helpers
  fall back to `PVC_FO_UI_USERNAME` / `PVC_FO_UI_PASSWORD` from the shell
  environment. The tests never log credentials or tokens.
- Use `npm run test:mobile` for only the `@mobile` test, `npm run test:headed`
  to watch, and `npm run report` to open the HTML report after a run.
- Traces and failure screenshots land in `test-results/`; the report in
  `playwright-report/`. Both are local artifacts and git-ignored.

## Coverage

| Test | Verifies |
| --- | --- |
| Login | local/private framing, synthetic notice, empty fields, no default credentials in the page, successful sign-in, persistent synthetic + provider badges, no uncaught page errors. |
| Overview | position hero, cash flow, freshness strip and local badge — or the honest empty-vault state. No horizontal page overflow. |
| Documents | restricted formats (PDF/PNG/JPEG/CSV) in the dropzone, client-side rejection of an unsupported file, queue and detail panel (or demo-mode/empty states). The test never uploads a real file or approves an import. |
| Advisor local | intent + Local Only → Preview disclosure → explicit Run locally → result with labels. |
| Advisor hybrid preview | when Strict Hybrid is enabled: preview panel with policy, exact typed features, feature table, budget/consent UI and the explicit **Allow & run** button; asserts nothing auto-runs. Skips with a reason if the instance disables hybrid or the gateway is unavailable. **Does not press Allow & run** (no live egress or consent consumption from tests). |
| Scenario Lab | golden preset (30,000 / 4,500 / 2,800; income loss months 1–3; 15,000 purchase month 6), local calculation, and the documented ending cash numbers 50,400 / 21,900. |
| Privacy Inspector | provider/mode metadata, decision log or honest offline/empty state, decision detail with capture viewer (including expired/unavailable capture), consent list, policy metadata. Does not revoke consents. |
| Benchmark & Security | stored arms A–F and ST matrix when reports exist; otherwise dedicated unavailable states. Asserts the mock/replay + `live: BLOCKED` labels on available reports and that run buttons are disabled in demo mode. Does not trigger benchmark/control runs. |
| Audit Trail | chain verification badge, event list or empty state, trace drilldown, and a run-id search using a recent run from `/v1/advice/runs` when available. |
| Mobile `@mobile` | 390 × 844 viewport: mobile navigation, all seven screens render, and no horizontal page overflow. |

Tests adapt to honest empty/unavailable states so they can run against a fresh
synthetic workspace; they fail on fabricated data or broken controls.
They are deliberately read-mostly: local advice runs and scenario requests are
the only writes.

## Screenshot capture

`npm run screenshots` drives Chromium against the dev mock (default
`SHOT_BASE_URL=http://127.0.0.1:8010`, `SHOT_USERNAME=demo`,
`SHOT_PASSWORD=vault-demo`) and writes the 19 desktop/mobile PNGs plus
`manifest.json` into `docs/screenshots/`. Build the web app and start
`npm --prefix apps/web run mock` first. Set `SHOT_OUT` to write elsewhere.
Screenshots are UI reference from synthetic fixtures — never release evidence.
See `docs/screenshots/README.md` for captions and maintenance rules.

## Writing new tests

- Prefer accessible locators (`getByRole`, `getByLabel`) and the visible
  screen copy; avoid mock-only identifiers. Fixtures in the real backend may
  differ from the mock.
- Keep tests resilient to API 501/503 states that the UI handles explicitly
  (empty/unavailable panels), but never weaken assertions about successful
  paths.
- Do not add tests that upload real documents, approve ledger writes, revoke
  consents, or press **Allow & run** against a live provider without a
  dedicated, explicitly approved test workspace.
