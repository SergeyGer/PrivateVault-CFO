# ADR-005: Public synthetic demo and replay default; live evidence kept separate

- **Status:** Accepted for `v1.0.0-rc.1` (implementation baseline; date
  2026-12-22). The public deployment and AC-11/AC-12 acceptance are pending.
- **Decision owner:** Project maintainer
- **Related requirements:** `FR-19`, `FR-21`, `SEC-02`, `SEC-09`, `AC-11`,
  `AC-12`, `T16`

## Context

The specification requires a synthetic-only public demo on a separate
VPS/Compose project with no private volumes, no uploads, no banking
credentials and no arbitrary provider calls. It also requires that replay/mock
output be labelled as such and that live calls, if any, be fixed synthetic
tasks with budgets and rate caps, with separate evidence. A mock or replay is
not evidence of live provider behaviour.

The repository contains a deterministic synthetic corpus, a demo seeding path,
demo guards in the API, a demo Compose override and a UI "synthetic data"
badge. It does not contain a public deployment, a store of live benchmark
output, or video/social artwork.

## Decision

1. **Demo is a separate deployment.** Use a distinct Compose project and
   volumes (`pvcfo-demo`), synthetic data only, no real user uploads, no
   banking credentials and no arbitrary provider calls. The demo override
   forces `demo_mode`, `local_only`, mock provider and fixture market data.
2. **Demo defaults to replay/mock, with visible labels.** The UI shows a
   synthetic badge and `mock/replay`; API flags report demo mode and
   restrictions. Demonstration artifacts (screenshots, future video) must
   state that they were captured from synthetic data and, where applicable,
   the dev mock. They are not security/benchmark evidence.
3. **Demo cannot write evidence-run state.** Demo mode blocks uploads,
   hybrid/live modes, benchmark and security-lab runs and market refresh; an
   in-process quota applies. The seed path uses synthetic corpus v1 (default
   profile P10).
4. **Live evidence is separate.** Any live DeepSeek calls are opt-in through
   `cloud_provider=deepseek`, `live_cloud_enabled=true` and a key, run against
   fixed synthetic tasks with consent and budget, and stored as distinct
   evidence. Mock results are reported as `mock/replay`; the code also labels
   the live status as `BLOCKED` when not enabled.
5. **No live public demo by default.** The demo profile does not start the
   egress proxy. Public operation with live calls would require a new ADR,
   separate credentials, rate limits and reviewed evidence.
6. **No evidence claim from dev mock screenshots.** `docs/screenshots/` was
   captured from `apps/web/mock/mock-api.mjs`; its manifest labels it as dev
   mock, not evidence. Video and social preview are pending.

## Consequences

Positive:

* The public demo cannot consume real financial data or leak real account
  information.
* Reviewers can distinguish UI behaviour, deterministic mock results and live
  provider behaviour.
* Mock-based development and tests remain reproducible offline.

Negative / accepted:

* The demo is less impressive than a live-configured cloud assistant and
  demonstrates the governance flow rather than live model quality.
* A public deployment is not yet verified: quotas are in-process, session
  isolation for public visitors is not implemented, and the required E2E and
  AC-11 runs are pending (Playwright specs exist, but E2E acceptance is NOT
  RUN because the latest attempt failed). The benchmark/security API routes exist; recorded benchmark
  results are mock/replay and the live status is BLOCKED.
* Screenshots may show mock benchmark values; they must be recomputed from
  actual evidence when the lab is implemented.
* Video (AC-12) and social-preview artwork are not produced.

## Alternatives considered

| Alternative | Why not chosen |
| --- | --- |
| Put demo on the same stack as private data | Violates `FR-21`; separate project/volumes and synthetic-only seed are required. |
| Enable live provider in public demo | Adds cost, abuse and privacy risk; requires separate controls and evidence. |
| Present mock benchmark data as live results | Explicitly prohibited by the evidence policy. |
| Use real screenshots of private data | Not acceptable; synthetic data and dev mock are used. |
| Skip the demo until the lab exists | Demo guards and synthetic corpus are already useful for review; gaps must stay visible. |

## Implementation files

- `docker-compose.demo.yml`, `docker-compose.yml`
- `pvcfo/demo/seed.py`, `pvcfo/db/session.py` (`bootstrap_database(seed=True)`)
- `pvcfo/api/routes/demo.py`, `pvcfo/api/deps.py` (`not_demo`),
  `pvcfo/api/routes/advice.py`, `imports.py`, `market.py`
- `pvcfo/config.py` (`demo_mode`, provider labels), `pvcfo/api/routes/health.py`
- `apps/web/src/screens/` (synthetic/provider badges, Benchmark screen states)
- `apps/web/mock/mock-api.mjs`, `tests/e2e/screenshots.mjs`
- `docs/screenshots/manifest.json`, `docs/demo.md`, `docs/video-script.md`,
  `docs/social-preview.md`

## Verification

Demo guard code and the separate Compose project exist. The synthetic corpus
is checked in and tested. No public deployment, Playwright AC-11 run,
session-isolation test, or ST-16 abuse test exists; screenshots are dev-mock
artifacts. Live-provider evidence is absent. See
[../traceability.md](../traceability.md), AC-11/AC-12 and
[../known-limitations.md](../known-limitations.md).
