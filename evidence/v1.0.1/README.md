# v1.0.1 candidate verification evidence

**Status:** pre-tag candidate evidence on `main` at the candidate commit; the
`v1.0.1` tag and GitHub Release are published **only after explicit owner GO**.
This directory does **not** replace the full v1.0.0 PV-1305 provenance or the
v1.0.0 acceptance matrix, and it does not mix old evidence into v1.0.1. It
records fresh candidate checks; the final tag/provenance step and any additional
release evidence are recorded in the owner report and release notes.

| Path | Kind | Contents |
| --- | --- | --- |
| [`clean-demo/clean-demo-summary.json`](clean-demo/clean-demo-summary.json) | fresh | Sanitized clean-checkout isolated-demo run: health `1.0.1`, local_only/mock/demo_mode, seed counts, net worth, supported RAG answer, unanswerable abstention, upload/hybrid 403 guards, no page errors. No cookies/CSRF/secrets. |
| [`clean-demo/overview-1440x900.png`](clean-demo/overview-1440x900.png) | fresh | Synthetic demo Overview after seed (clean checkout). |
| [`clean-demo/env-example-health-ready.json`](clean-demo/env-example-health-ready.json) | fresh | Health response from a second fresh clone using **unmodified `.env.example`** as `.env` (README user path), separate project. |
| [`checks/tests-summary.txt`](checks/tests-summary.txt) | fresh | Targeted suites: 87 tests collected/passed (generator safety + frozen corpus, rc.3 retirement, rc.4 allowlist, gateway negative controls, public-material check). |
| [`checks/public-materials-check.txt`](checks/public-materials-check.txt) | fresh | Public-material check: 0 findings / 136 files. |
| [`checks/nightly-ci-fix.md`](checks/nightly-ci-fix.md) | fresh | Nightly failure/fix (PR #38), manual full `workflow_dispatch` run `52287979960`: all jobs + Nightly success; integration 46/0 failed/3 skipped; security 45/0/0; ST-07 PASS; local 16/16. |
| [`restore-check.md`](restore-check.md) | fresh | DB dump restore 0 errors; n8n archive opens with 2 active workflows; limits stated. |
| [`manifest.json`](manifest.json), [`checksums.sha256`](checksums.sha256) | fresh | This candidate evidence tree only. |

**Runtime-tested candidate:** `5252c610b6531e8196b972a40dce3edbc05a9450` was
tested end-to-end (clean demo login/seed/RAG/guards); later commits are docs,
wiki, evidence and the PR #38 CI-workflow fix only (no application runtime
change). The owner issued NO-GO on `4b6b2ba` for the Nightly failure; PR #38
fixes CI and this directory is updated with the Nightly verification. Final tag
candidate SHA and final-main manual rerun are recorded in the owner report/tag.
Final required CI 7/7; PR #35/#36/#37/#38 CI 7/7; manual full workflow dispatch
`52287979960` success (all jobs + Nightly; ST-07 PASS); CodeQL 0 open;
Dependabot 0; secret scanning 0 (push protection); private vulnerability
reporting enabled; owner accepted CodeQL #9–12 dismissals. See
[`docs/security-triage-v1.0.1.md`](../../docs/security-triage-v1.0.1.md).

**Not established / not run:** NFR-02 latency (NOT RUN); NFR-03 ≥85% branch
coverage (partial/not verified); formal penetration test, independent audit,
SBOM/supply-chain scan, host-firewall application, account-wide ZDR, durable
public demo. No full PV-1305 provenance/acceptance matrix was recomputed for
v1.0.1; no old metrics are carried forward. YouTube link/title/author verified
via oEmbed; YouTube bot check blocked independent playback/caption inspection;
the owner confirmed publication and retains the Studio caption check (not a
blocker; no caption-track PASS claimed); downloadable SRT/VTT verified. NFR-02
NOT RUN and NFR-03 target unconfirmed are owner-accepted for v1.0.1 (#32 open).

**Historical residuals:** git history, old tags/branches and archived evidence
retain legacy developer paths, dead ephemeral tunnel URLs, one VPS hostname and
the non-running rc.3 helper. Current `main` retires the helper and cleans active
docs/e2e; no history rewrite/old-release edit. Owner accepted the documented
residual for v1.0.1 on 2026-12-28; Issue #34 stays open for deferred cleanup.

**Reproduction:** fresh clone of the candidate; `cp .env.example .env` (demo
credentials are intentionally public); `make demo-up`; `make demo-seed`;
`http://127.0.0.1:28000`; `make demo-down`. Full details:
[`docs/demo.md`](../../docs/demo.md), [release notes](../../docs/release-notes-v1.0.1.md),
[readiness report](../../docs/release-readiness-report-v1.0.1.md). Do not use
real bank data or real credentials; no paid calls/procurement were used.
