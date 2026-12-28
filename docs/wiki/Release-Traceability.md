# Release and traceability

## Current state (2026-12-28)

* **Latest published stable release:** `v1.0.0` (2026-12-25; tag `v1.0.0` →
  `86060dc`; runtime tested `a7d2327`; 12/12 AC, 5/5 gates; release assets 10).
* **v1.0.1 corrective release candidate:** generator data-loss fix (PR #26),
  security triage (PR #27; CodeQL 8 → 0), README/YouTube/public-materials
  refresh, fresh verification, and Nightly CI fix PR #38 (web build for ST-07,
  Qdrant readiness, mandatory security tests). Owner issued NO-GO on `4b6b2ba`
  for the Nightly failure; PR #38 manual full `workflow_dispatch` run
  `52287979960` passed all jobs (Nightly integration 46/0 failed/3 skipped;
  security 45/0/0; ST-07 PASS); final SHA and final-main manual rerun are in the
  owner report/tag. Application metadata is `1.0.1`; fresh candidate checks in
  `evidence/v1.0.1/`; tag/release only after owner GO. See
  [release notes v1.0.1](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/release-notes-v1.0.1.md),
  [security triage v1.0.1](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/security-triage-v1.0.1.md)
  and [Roadmap](Roadmap).
* **v1.0.0 baseline:** version metadata `1.0.0`; acceptance evidence under
  `evidence/v1.0.0/` reuses unchanged rc.4 symlinks plus rc.3 fallback for older
  risk/detector evidence; fresh provenance is v1.0.0. Historical rc.4
  (`v1.0.0-rc.4` → `aa55b3a`, tested runtime `816a6e6`) and rc.3
  (`v1.0.0-rc.3` → `f85f943`) tags/evidence are preserved unchanged; benchmark
  tooling remains pinned to the rc.4 namespace for historical reproducibility.
* **PV-1301:** PASS, key-scoped (API/gateway-verified + owner-attested); no
  account-wide ZDR or Management Key. **Not a pending gate.**
* **Video:** published on YouTube at <https://youtu.be/G3Ae4k0_Zo0>; archive in
  `docs/video/`. The historical rc.4 local/public review used ephemeral tunnels
  that are retired and not durable links.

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
| AC-11 | PASS (historical) | rc.4 local/public acceptance via ephemeral quick tunnel (22 screenshots, desktop + mobile); tunnel retired, not durable. |
| AC-12 | PASS (historical) | rc.4 60-second video/public-review and mobile checks; the later v2 video is published on YouTube (<https://youtu.be/G3Ae4k0_Zo0>); downloadable SRT/VTT archived. |

## Evidence index (rc.4)

| Evidence | Path |
| --- | --- |
| Acceptance matrix + ingestion/traceability/fault reruns | `evidence/v1.0.0-rc.4/acceptance/` |
| RAG-HARD-01 | `evidence/v1.0.0-rc.4/rag-hard/`, `metrics/rag_hard_gate.json` |
| Arm E 3/3 repeats + 7B reference | `evidence/v1.0.0-rc.4/arm-e/`, `metrics/arm_e_summary.json` |
| Security controls, egress, rotations, secret scan, OpenRouter | `evidence/v1.0.0-rc.4/security/` |
| Suite runs and mock/replay benchmark | `evidence/v1.0.0-rc.4/{lint,static,unit,integration,security,benchmark}/` |
| Historical rc.4 provenance (archived) | `evidence/v1.0.0-rc.4/provenance/`; final v1.0.0 provenance: `evidence/v1.0.0/provenance/` |
| rc.3 live repeats + reconciliation (history) | `evidence/v1.0.0-rc.3/benchmark-repeats/` |
| rc.3 risk gate (AC-10, retained) | `evidence/v1.0.0-rc.3/risk/` |
| rc.3 extended retrieval v2 (history) | `evidence/v1.0.0-rc.3/retrieval/` |
| rc.4 public demo/screenshots/e2e/video | `evidence/v1.0.0-rc.4/{public-demo,screenshots,e2e,video}/`, `docs/screenshots/rc4/`, `docs/video/` |
| rc.3 screenshots/public demo/video (history) | `evidence/v1.0.0-rc.3/`, `docs/screenshots/rc3/` |
| rc.3 reasoning benchmark config (no results) | `evidence/v1.0.0-rc.3/reasoning/` |

## Active roadmap / owner actions

Completed items (v1.0.0 release, PV-1301, YouTube publication, Social Preview
approval, P0 fixes) are **not** future gates. Remaining owner-gated work is
tracked in active issues and the [Roadmap](Roadmap):

* #28 durable public demo/hosting; #29 n8n external task runner; #30 host
  firewall apply/rollback; #31 OpenRouter evidence v2/re-sign; #32 NFR-02/NFR-03
  measurement; #33 retrieval/local-model follow-ups; #34 historical
  evidence/tag/branch residual decision.
* Owner decisions (2026-12-28): CodeQL #9–12 dismissals accepted; historical
  residual (#34) accepted for v1.0.1 with no history/tag/signed-evidence changes
  and #34 kept open; NFR-02/03 limits accepted and #32 kept open; YouTube
  publication confirmed with Studio caption check owner-side (not a blocker; no
  PASS claim); Windows N/A per owner rule (not independently verified); no
  repeat of paid benchmarks/PV-1305. Owner actions: optional manual Social
  Preview upload; approve/publish DEV/LinkedIn drafts.
* v1.0.1 release gate: 7/7 CI + CodeQL, clean-checkout verification, release
  notes, exact SHA in owner pre-tag report, explicit GO, then tag/release and
  demo redeploy/stop. Only afterwards prune verified-merged branches and perform
  owner-approved machine cleanup.

## References

* [docs/acceptance-matrix.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/acceptance-matrix.md)
* [docs/traceability.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/traceability.md)
* [CHANGELOG.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/CHANGELOG.md)
* [docs/known-limitations.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/known-limitations.md)
