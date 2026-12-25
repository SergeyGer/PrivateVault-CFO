# ADR-005: Public synthetic demo and replay default; live evidence kept separate

- **Status:** Accepted for `v1.0.0-rc.1` (implementation baseline; date
  2026-12-22). rc.3 passed AC-11 through an ephemeral public quick tunnel with a
  real isolated demo. **rc.4 update:** the rc.4 local and public demo acceptance
  passed through an ephemeral quick tunnel, so AC-11 is PASS; the rc.4 60-second
  video also passed public/mobile review (AC-12) via another ephemeral tunnel.
  rc.3 media is historical and must not be presented as rc.4. A durable public
  deployment/video platform and final provenance remain pending.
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
badge. It now also contains rc.3 real-stack demo screenshots, local/public
quick-tunnel acceptance evidence and social-preview artwork; a durable public
deployment and a durable video platform remain pending. Live benchmark evidence is kept
separately and labelled.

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
6. **No evidence claim from dev mock screenshots.** The historical rc.1
   screenshot set was captured from `apps/web/mock/mock-api.mjs`; its manifest
   labels it as dev mock, not evidence. rc.3 adds a separate real-stack set
   under `docs/screenshots/rc3/` with local/public acceptance evidence. Video is
   pending; social-preview artwork is produced and awaits owner upload.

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
* A durable public deployment is not yet verified: the AC-11 run used an
  ephemeral Cloudflare quick tunnel, quotas are in-process, all visitors share
  one synthetic workspace and per-session isolation is not implemented. The
  benchmark/security API routes exist; recorded benchmark results are
  mock/replay and live status is labelled separately.
* Dev-mock screenshots may show fabricated benchmark values; they remain
  non-evidence. rc.4 real-stack screenshots are separate and acceptance-labelled;
  rc.3 media is historical.
* The rc.4 video (AC-12) passes media/public/mobile checks, but its review link
  is ephemeral and no YouTube upload was made; owner visual/real-device review
  remains pending. rc.3 video is historical. Social-preview artwork is produced
  but owner approval and GitHub upload are pending.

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

Demo guard code and the separate Compose project exist. The synthetic corpus is
checked in and tested. rc.4 executed local and public quick-tunnel Playwright
acceptance (22 screenshots each, desktop + mobile) and ST-16 guards/session/CSRF
checks; the tunnel is ephemeral and the workspace is shared. Live-provider
evidence is kept separately (rc.2 smoke/benchmark, rc.3 repeats, rc.4 Arm E
3/3); the rc.4 public demo and video pass AC-11/AC-12 via ephemeral tunnels. See
[../traceability.md](../traceability.md), AC-11/AC-12 and
[../known-limitations.md](../known-limitations.md).
