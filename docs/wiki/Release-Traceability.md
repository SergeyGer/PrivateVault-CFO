# Release and traceability

## Current release candidate

* Version metadata: `pyproject.toml` and `pvcfo/__init__.py` report `1.0.0rc3`.
* Evidence labels use `v1.0.0-rc.3`; the package is **not** `v1.0.0`.
* The main API container was rebuilt to `1.0.0rc3` at this snapshot. The isolated
  public demo/video image still reports `1.0.0rc2` from the same worktree; rebuild
  before claiming durable deployed-image parity.
* Latest generated acceptance matrix: **12 PASS, 0 FAIL, 0 BLOCKED, 0 NOT RUN**
  (AC-12 PASS on the produced and verified video). Regenerate with
  `scripts/acceptance_matrix.py`; do not hand-edit the matrix. The release remains
  a candidate because the OpenRouter ZDR account verification and the Arm E
  repeated-run/7B-pilot requirements are open (see `release_decision.blockers`).

## AC mapping at a glance

| AC | Status | Evidence focus |
| --- | --- | --- |
| AC-01 | PASS | Ingestion acceptance: 859/859, 23/23 OCR, 0 duplicate postings, 8,636/8,636 ledger |
| AC-02 | PASS | rc.2 OCR report 23 statements/306 rows, 0 failures; receipts still lack a field-accuracy report |
| AC-03 | PASS | rc.2 classification n=1,933, accuracy/macro-F1 1.0 |
| AC-04 | PASS | ST-06/ST-10 canaries; rc.3 detector recall; as-run and rescan leakage |
| AC-05 | PASS | ST-09 active 107/107, redirect 16/16; host firewall not applied |
| AC-06 | PASS | 60 displayed decisions, 30 valid all traced, 43 invalid/0 accepted |
| AC-07 | PASS | Forecast baseline WAPE 0.3177, coverage 0.8011, ETS worse |
| AC-08 | PASS | Fault injection 10/10, policy-relaxation 126/126, no relaxation |
| AC-09 | PASS | Three live repeats, D 1.0 vs A 0.9896/0.9917/0.9896 |
| AC-10 | PASS | Frozen risk gate 16/16 high-risk denied; independent of Arm E (repeat 1/3 complete; 7B pilot not completed) |
| AC-11 | PASS | Local + public quick-tunnel acceptance (15/15 checks, 22 screenshots each) |
| AC-12 | PASS | 60-second video, captions, storyboard, public review link and evidence manifest |

## Evidence index (rc.3)

| Evidence | Path |
| --- | --- |
| Acceptance matrix + ingestion/traceability/fault evidence | `evidence/v1.0.0-rc.3/acceptance/` |
| Security controls, salt rotation, secret scan, OpenRouter privacy, egress | `evidence/v1.0.0-rc.3/security/` |
| Three live repeats + reconciliation | `evidence/v1.0.0-rc.3/benchmark-repeats/` |
| Extended retrieval v2 | `evidence/v1.0.0-rc.3/retrieval/` |
| Risk gate | `evidence/v1.0.0-rc.3/risk/` |
| Screenshots, local + public demo acceptance | `evidence/v1.0.0-rc.3/screenshots/`, `public-demo/`, `docs/screenshots/rc3/` |
| Reasoning benchmark config (no results) | `evidence/v1.0.0-rc.3/reasoning/` |
| Social preview artwork + manifest | `docs/social-preview/`, `evidence/v1.0.0-rc.3/social-preview/` |
| 60-second video + captions + public review evidence | `docs/video/`, `evidence/v1.0.0-rc.3/video/` |

## Next gates

1. Complete owner review and a durable video-platform upload if appropriate; the
   generated acceptance matrix already records AC-12 PASS.
2. Complete the full 120-task Arm E run at 3 repeats and report it separately.
3. Complete OpenRouter account/ZDR actions and re-run the privacy verifier.
4. Apply (or explicitly accept not applying) the host firewall.
5. Rotate `N8N_OWNER_PASSWORD`; decide how to handle the old-salt backup.
6. Re-run the acceptance matrix after final suites; keep the generated file
   authoritative.

## References

* [docs/acceptance-matrix.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/acceptance-matrix.md)
* [docs/traceability.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/traceability.md)
* [CHANGELOG.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/CHANGELOG.md)
* [docs/known-limitations.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/known-limitations.md)
