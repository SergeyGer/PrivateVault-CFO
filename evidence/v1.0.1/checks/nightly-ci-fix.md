# Nightly CI fix and manual full-workflow verification

**Trigger:** owner NO-GO on candidate `4b6b2ba` after the scheduled Nightly run
[`52281166042`](https://github.com/SergeyGer/PrivateVault-CFO/actions/runs/52281166042)
(job `161681544232`) failed on 2026-12-28: `ST-07` was `NOT_RUN` with
`web bundle index.html is not built`; integration tests passed.

**Fix (PR #38, workflow-only):** `.github/workflows/ci.yml`,
`nightly-integration-security` now:

* installs Node 22 and runs `npm ci --no-audit --no-fund` + `npm run build` in
  `apps/web` before security tests (same ST-07 prerequisite as
  `security-controls`);
* waits for Qdrant `/readyz` (CI key) before integration tests;
* runs `pytest tests/integration` and `pytest tests/security` as separate
  mandatory steps with JUnit XML;
* no longer accepts exit code 5 for security tests; zero collected tests fails;
* tests and pass criteria were not disabled or weakened.

**Manual full workflow (`workflow_dispatch`):**
[run `52287979960`](https://github.com/SergeyGer/PrivateVault-CFO/actions/runs/52287979960)
on PR head `f4fd4a12` — **success**: all seven required jobs success, plus
Nightly job `161704193975` success. Nightly steps: setup Node, Wait for Qdrant,
Build web bundle, Nightly integration suite, Nightly security suite — all
success. Artifact `nightly-reports` (ID `18046249168`, 3,284 bytes) contained:

| Suite | Tests | Failures | Errors | Skipped |
| --- | --- | --- | --- | --- |
| integration (`nightly-integration.xml`) | 46 | 0 | 0 | 3 (designed skips) |
| security (`nightly-security.xml`) | 45 | 0 | 0 | 0 |

`tests/security/test_security_controls.py::test_security_controls_matrix_executes`
is present and passes; the suite asserts ST-07 PASS. Direct local run with the
built bundle: **ST-07 PASS** (`dist index uses local assets only; no telemetry
domains; API response carries strict CSP/security headers`), summary **16/16
PASS**. Local suites after fix: security 45 passed; integration 46 passed.

The final-main manual `workflow_dispatch` rerun after merge is recorded in the
owner report and the PR #38 checks; no test or criterion was relaxed. This file
does not include raw runner hostnames or artifact internals; the public Actions
run/artifact links are authoritative.
