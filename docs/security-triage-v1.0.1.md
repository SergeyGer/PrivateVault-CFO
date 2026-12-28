# Security Triage v1.0.1 — PRs, CodeQL, Dependabot and Secret Scanning

**Date:** 2026-12-28 (Europe/Berlin) · **Scope:** pre-release security sweep for
v1.0.1 under the owner's 2026-12-28 developer brief. **Budget:** $0; no paid
calls, no OpenRouter guardrail changes, no host firewall changes, no branch
protection changes, no scanner disabled and no directory excluded. This document
is public; the private owner report contains the fuller inventory and evidence.

## Access and settings (checked, not assumed)

| Area | Access / setting | Result at snapshot (`main` `082610a`) |
| --- | --- | --- |
| Open pull requests | Authenticated admin API (drafts included) | **0** (no Dependabot PRs) |
| Code scanning | CodeQL default setup: **configured**; languages `actions`, `javascript`, `javascript-typescript`, `python`, `typescript`; default query suite; alerts API 200 | **8 open** |
| Dependabot alerts | Repository vulnerability alerts endpoint **204 (enabled)**; alerts API 200 | **0 open** |
| Secret scanning | `security_and_analysis.secret_scanning=enabled`, **push protection enabled**, non-provider patterns/validity checks disabled (GitHub defaults); alerts API 200 | **0 open** |
| Private vulnerability reporting | Repository setting **enabled**; `/security/advisories/new` is the private channel | Verified enabled |
| Existing tags / releases | `v1.0.0` → `86060dc`; rc.3/rc.4 intact; only `v1.0.0` published | Unchanged by this triage |

No inaccessible or disabled scanner is counted as zero. The token has admin
access; no scanner was turned off, no path was excluded, and no alerts were
closed merely to reach zero.

## CodeQL open alerts at snapshot: 8 → resolution

| Alert(s) | Rule / severity | Component, reachability, data flow | Decision / PR / test / expected state |
| --- | --- | --- | --- |
| **3–6** | `py/path-injection` — high | `evidence/v1.0.0-rc.3/video/range-server.py` — non-running historical rc.3 review helper. It is not imported by runtime, tests or CI; only historical evidence. Original preserved in immutable tag `v1.0.0-rc.3` (SHA-256 `312eb1a4…`); rc.4's allowlisted helper (alerts 18–21 fixed) remains the supported implementation. | **Retired from current branch** in the security PR: file removed; `RETIRED.md` added with original hash/tag link; rc.3 video README instructions removed; current-branch rc.3 video manifest and checksums plus root checksums updated for the new composition (immutable tag unchanged). Tests: `tests/security/test_rc3_helper_retirement.py` (absent + not instructed; current checksums/manifest; original absent from current lists; rc.4 allowlist still tested). **Expected:** alerts close on the next CodeQL analysis of `main`; tag retains original. |
| **9–12** | `py/clear-text-storage-sensitive-data` — high | `pvcfo/synthetic/{common,generate,pdf}.py` — intentionally published **synthetic** `corpus_v1` fixtures (invented CANARY/PII-like fields). No real personal/financial data, no production route: synthetic profile literals → generator → `datasets/synthetic/corpus_v1` (CC0, public). | **Dismissed individually as false positive** with per-alert data-flow comments, not accepted as real risk: `write_json` (#9), `write_jsonl` (#10), synthetic statement CSV (#11), synthetic fixture text (#12). The v1.0.1 generator fix (#26) hardens the flow: validated inputs, safe target checks, 0700 staging, manifest/composition/checksum verification and atomic swap; failure discards staging. Tests: `tests/unit/test_synthetic_generator_safety.py` (13), frozen corpus tests, full byte-identical regeneration. Dismissal comments point to this document; no scanner/exclusion change. |
| **1, 7, 8, 13, 18–21, etc.** | closed/fixed before v1.0.1 | Historical v1.0.0 fixes (TLS, bootstrap secret writes/log, rc.4 allowlist, detectors) | Not reopened; v1.0.0 evidence/tags untouched. |

No open CodeQL alert was on release runtime code at snapshot. The four
synthetic-fixture alerts are documented as **false positives on intentionally
published synthetic data**, not as real-data storage; the owner may revisit the
dismissals if the generator is ever moved out of the shipped package or supplied
with real data (it must not be).

## PR and branch handling

* Snapshot: **0 open PRs**; open issues #9 and #18 (reconciled separately; see
  `docs/wiki/Roadmap` and the issues).
* P0 data-loss PR **#26** (merged) — generator safety; details in
  `docs/synthetic-corpus.md` and `docs/known-limitations.md`.
* Security PR (this branch) — rc.3 helper retirement, tests, this document;
  generator dismissals recorded above.
* Branch cleanup is a separate post-release step; no branch was deleted here.

## Verification performed

* `pytest tests/unit/test_synthetic_generator_safety.py tests/unit/test_synthetic_corpus.py tests/unit/test_synthetic_tasks.py tests/unit/test_synthetic_determinism.py -q` → **35 passed**.
* `pytest tests/security/test_rc3_helper_retirement.py tests/security/test_final_security_review.py -q` → **7 passed**.
* Full generator run to a new target: **995 files byte-identical**, manifest equal; existing corpus without `--force` refused (exit 2); `--force` on a verified copy succeeded with no temp/backup leftovers.
* `check_evidence_integrity.py --release v1.0.0-rc.3 --json` → checksum verification **281/281**, no mismatches/missing; rc.3 manifest/checksum delta is exactly `range-server.py → RETIRED.md`; historical provenance warnings remain documented.
* Security scans: see final section for post-merge CodeQL state and alert inventory. No real secret was found; if one had been found, publication would have stopped and the owner notified privately.

## Release state

v1.0.1 is **published** (2026-12-28; tag `v1.0.1` → `3fbb526`); CodeQL open **0**,
Dependabot **0**, secret scanning **0** (push protection), private vulnerability
reporting enabled; owner accepted the #9–12 dismissals and the historical
residual (#34 open). Nightly CI fix PR #38 is merged; final manual full
`workflow_dispatch` run `52289059655` passed all jobs incl. ST-07. Project is in
maintenance mode (public, not archived).

## Post-merge state

Post-merge rescan on **`main` `b4453855`** (PR #27; CodeQL default setup, GitHub Actions "Push on main" completed **success**):

| Category | Before (snapshot) | After (#26 + #27 merged) |
| --- | --- | --- |
| Open PRs | 0 | **0** |
| CodeQL code scanning | **8 open** (3–6 rc.3 helper; 9–12 synthetic fixtures) | **0 open** — 3–6 closed by retirement; 9–12 dismissed false positive with per-alert comments |
| Dependabot alerts | 0 (endpoint enabled, 204) | **0** |
| Secret scanning alerts | 0 (enabled; push protection enabled) | **0** |
| Private vulnerability reporting | enabled | **enabled** |

No scanner was disabled, no path was excluded, and no alert was closed without an individual reason. CI results for the merged security PR are recorded in the owner report; the GitHub checks are the authoritative source.

## Nightly CI follow-up (2026-12-28)

The scheduled Nightly run `52281166042` failed ST-07 because the nightly job did
not build the web bundle. PR #38 adds Node 22 + `npm ci`/`npm run build`,
Qdrant readiness before integration, separate mandatory integration/security
steps and removes the exit-code-5 allowance. Manual full `workflow_dispatch` run
`52287979960` passed all jobs (Nightly: integration 46/0 failed/3 skipped;
security 45/0/0; ST-07 PASS). This is a CI fix only; no test disabled, no
security criterion weakened.

## Residual risk / owner decisions

* The `v1.0.0-rc.3` tag still contains the original non-running helper; do not
  run it. Current `main` does not contain it. Historical git objects are not
  rewritten.
* Alerts #9–12 are dismissed as synthetic-data false positives; this is a
  documented classification, not evidence that writing real PII to disk is
  safe. The generator must remain synthetic-only/public-corpus-only. **Owner
  confirmed and accepted these individual dismissals on 2026-12-28**; no further
  change requested while open alerts remain 0 and scanners stay enabled.
* **Owner accepted the historical residual risk (#34) for v1.0.1 on
  2026-12-28** (no active secrets/current confidential addresses). Git history
  is not rewritten; existing tags and signed evidence are preserved; #34 stays
  open for deferred cleanup; current public materials must not add new
  infrastructure identifiers.
* Historical rc.3/rc.4 evidence and signed OpenRouter confirmations were not
  modified. The rc.3 current-branch video manifest/checksum files were updated
  for the retired helper (tag remains authority); the original hash is recorded
  in `RETIRED.md`.
* Host firewall remains unapplied (pre-existing UFW: SSH only); no change was
  made. OpenRouter guardrails, secrets, branch protection and infrastructure
  configuration were not changed. No new paid calls/GPU/procurement.
* Historical `v1.0.0` triage documents (`docs/security-triage-v1.0.0.md`,
  `docs/security-final-review.md`, `docs/security-testing.md`) remain as
  dated v1.0.0 records; this page is the v1.0.1 status.
