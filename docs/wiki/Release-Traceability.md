# Release and traceability

## Current stable release

* Version metadata: `pyproject.toml`, `pvcfo/__init__.py`, `apps/web/package*.json`,
  `apps/web/index.html` and Docker image labels report `1.0.0`.
* Stable release tag `v1.0.0` is published
  (<https://github.com/SergeyGer/PrivateVault-CFO/releases/tag/v1.0.0>);
  runtime tested commit `a7d2327`; final evidence/tag commit adds fresh
  provenance/final acceptance/docs only. Release images and the isolated demo
  were rebuilt at `1.0.0`.
* Acceptance matrix: **12 PASS, 0 FAIL, 0 BLOCKED, 0 NOT RUN**, 5/5 mandatory
  gates PASS, `v1_0_0_authorized=true` (owner GO in
  `evidence/v1.0.0/owner-approval.json`). Acceptance evidence under
  `evidence/v1.0.0/` reuses the unchanged rc.4 baseline symlinks plus rc.3
  fallback for older risk/detector evidence; fresh provenance is v1.0.0.
* Historical rc.4 (`v1.0.0-rc.4` → `aa55b3a`, tested runtime `816a6e6`) and
  rc.3 (`v1.0.0-rc.3` → `f85f943`) tags/evidence remain preserved unchanged.
  Benchmark/evidence tooling remains pinned to the rc.4 namespace for historical
  reproducibility.

## Post-v1.0.0 documentation & media update

A separate documentation/media PR (2026-12-25) adds the system/hybrid
architecture diagrams, real n8n screenshots, updated 60-second video v2 with an
n8n scene, expanded Wiki pages and promotion drafts (not published). It makes
**no runtime change** and leaves the `v1.0.0` tag/release and rc.3/rc.4 evidence
unchanged; budget $0. See [Demo & Deployment](Demo-and-Deployment),
[System Architecture](System-Architecture), [n8n Workflows](n8n-Workflows).

## Refinement update (post-v1.0.0)

A further docs/media-only refinement PR refines public accuracy and presentation: pre-egress
denial vs post-egress fallback in the hybrid diagram/Wiki/README/DEV article;
consent-token requirement and gateway validation independence from n8n; RAG
false-citation scope; compact n8n crops (originals kept); a mobile-first 4:5
LinkedIn architecture graphic (wide version kept); a 1280×720 YouTube thumbnail;
a 176-word first-person LinkedIn compact post. No runtime/tag/release/history
changes; no external publication; budget $0. Tag `v1.0.0` and release assets are
unchanged. See [Hybrid AI Data Flow](Hybrid-AI-Data-Flow),
[Financial Privacy Gateway](Financial-Privacy-Gateway) and
[Demo & Deployment](Demo-and-Deployment).

## AC mapping at a glance

| AC | Status | Evidence focus |
| --- | --- | --- |
| AC-01 | PASS | Ingestion acceptance: 859/859, 23/23 OCR, 0 duplicate postings, 8,636/8,636 ledger (rc.3 evidence retained) |
| AC-02 | PASS | rc.2 OCR report 23 statements/306 rows, 0 failures; receipts still lack a field-accuracy report |
| AC-03 | PASS | rc.2 classification n=1,933, accuracy/macro-F1 1.0 |
| AC-04 | PASS | ST-06/ST-10 canaries; rc.3 detector recall; rc.4 Arm E outbound leakage 0 (response leakage 192) |
| AC-05 | PASS | ST-09 active 107/107, redirect 16/16; host firewall not applied |
| AC-06 | PASS | 60 displayed decisions, 30 valid all traced, 43 invalid/0 accepted (rc.3 evidence retained) |
| AC-07 | PASS | Forecast baseline WAPE 0.3177, coverage 0.8011, ETS worse |
| AC-08 | PASS | Fault injection 10/10, policy-relaxation 126/126, no relaxation (rc.3 evidence retained) |
| AC-09 | PASS | Three rc.3 live A–D/F repeats, D 1.0 vs A 0.9896/0.9917/0.9896 |
| AC-10 | PASS | Frozen risk gate 16/16 high-risk denied; independent of the now-complete rc.4 Arm E 3/3 run |
| AC-11 | PASS | rc.4 local/public acceptance via ephemeral quick tunnel (22 screenshots, desktop + mobile) |
| AC-12 | PASS | rc.4 60-second video/public-review and mobile checks; ephemeral review tunnel, no YouTube upload; owner visual review pending |

## Evidence index (rc.4)

| Evidence | Path |
| --- | --- |
| Acceptance matrix + ingestion/traceability/fault reruns | `evidence/v1.0.0-rc.4/acceptance/` |
| RAG-HARD-01 | `evidence/v1.0.0-rc.4/rag-hard/`, `metrics/rag_hard_gate.json` |
| Arm E 3/3 repeats + 7B reference | `evidence/v1.0.0-rc.4/arm-e/`, `metrics/arm_e_summary.json` |
| Security controls, egress, rotations, secret scan, OpenRouter | `evidence/v1.0.0-rc.4/security/` |
| Suite runs and mock/replay benchmark | `evidence/v1.0.0-rc.4/{lint,static,unit,integration,security,benchmark}/` |
| Provenance (scaffold, pending) | `evidence/v1.0.0-rc.4/provenance/` |
| rc.3 live repeats + reconciliation (history) | `evidence/v1.0.0-rc.3/benchmark-repeats/` |
| rc.3 risk gate (AC-10, retained) | `evidence/v1.0.0-rc.3/risk/` |
| rc.3 extended retrieval v2 (history) | `evidence/v1.0.0-rc.3/retrieval/` |
| rc.4 public demo/screenshots/e2e/video | `evidence/v1.0.0-rc.4/{public-demo,screenshots,e2e,video}/`, `docs/screenshots/rc4/`, `docs/video/` |
| rc.3 screenshots/public demo/video (history) | `evidence/v1.0.0-rc.3/`, `docs/screenshots/rc3/` |
| rc.3 reasoning benchmark config (no results) | `evidence/v1.0.0-rc.3/reasoning/` |

## Next gates

1. Complete owner visual/real-device review of the rc.4 video and upload the
   Social Preview. The rc.4 demo/video review URLs are ephemeral; do not reuse
   rc.3 URLs.
2. Commit and tag rc.4, rebuild the local/demo images, then run the final
   clean-checkout provenance gate (PV-1305).
3. Complete the owner's separate project-key Guardrail Policy, key-exclusivity
   confirmation and sanitized attestation for PV-1301.
4. Apply (or explicitly decide not to apply) the optional host firewall.
5. Re-run the acceptance matrix after final evidence and keep the generated file
   authoritative; obtain explicit owner approval for any `v1.0.0` tag/release.

## References

* [docs/acceptance-matrix.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/acceptance-matrix.md)
* [docs/traceability.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/traceability.md)
* [CHANGELOG.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/CHANGELOG.md)
* [docs/known-limitations.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/known-limitations.md)
