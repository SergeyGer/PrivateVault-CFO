# PrivateVault CFO — Wiki Home

PrivateVault CFO is a local-first, privacy-preserving personal CFO reference
implementation: deterministic double-entry ledger, forecasts and scenarios, local
RAG, and a consent-gated hybrid AI path where a separate Financial Privacy
Gateway permits only typed, coarse features. All data in the repository is
synthetic.

**Current stable release: `v1.0.0`** (published 2026-12-25;
[GitHub Release](https://github.com/SergeyGer/PrivateVault-CFO/releases/tag/v1.0.0);
tag `v1.0.0`; Python/API/web/UI `1.0.0`). Runtime tested commit:
`a7d2327` (fresh provenance PASS: clean-checkout 9/9, 0 skipped, 0 blockers;
final evidence/tag commit adds provenance/acceptance/docs only). The owner
granted GO on 2026-12-25 (`evidence/v1.0.0/owner-approval.json`). The latest
generated acceptance matrix records **12 PASS, 0 FAIL, 0 BLOCKED, 0 NOT RUN**,
mandatory gates **5/5 PASS**, and `v1_0_0_authorized=true`. Historical rc.4
(`v1.0.0-rc.4` → `aa55b3a`) and rc.3 (`v1.0.0-rc.3` → `f85f943`) tags/evidence
are preserved unchanged. Release notes:
[`docs/release-notes-v1.0.0.md`](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/release-notes-v1.0.0.md);
report:
[`docs/release-readiness-report.md`](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/release-readiness-report.md).
Re-run
[`scripts/acceptance_matrix.py`](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/scripts/acceptance_matrix.py)
for current counts.

> Repository: <https://github.com/SergeyGer/PrivateVault-CFO> · Wiki:
> <https://github.com/SergeyGer/PrivateVault-CFO/wiki> · Release:
> <https://github.com/SergeyGer/PrivateVault-CFO/releases/tag/v1.0.0>.

## Status at a glance

| Item | Status |
| --- | --- |
| Acceptance matrix | 12 PASS, 0 FAIL, 0 BLOCKED, 0 NOT RUN |
| RAG-HARD-01 | PASS: frozen 235 queries + 58 expanded unanswerables; BGE-M3 Tx R@10 1.000000, Doc R@10 0.994350, false abstention 0, false citations 0, oracle 120/120 |
| Full ingestion / decision trace / fault injection | rc.3 evidence retained; rc.4 reruns exist |
| Live benchmark A–D/F | rc.3 3/3 complete, AC-09 PASS; documented spend $4.15282928 of $5; rc.4 made no new paid cloud calls |
| Arm E local LLM | rc.4 3/3 repeats complete (120/120 E+F each; combined utility 0.867361); 7B post-selection reference |
| Public demo | rc.4 AC-11 PASS via ephemeral quick tunnel (22 desktop/mobile screenshots); not durable |
| Video / social preview | rc.4 AC-12 PASS via ephemeral review tunnel; rc.3 video historical; owner visual review/Social Preview upload pending |
| OpenRouter ZDR | **PASS**: signed owner evidence verified `ready_for_closure` / `owner_attested_ready`; effective ZDR true all five, training disabled, two models via Azure; residual USD 0.01252510 accepted as documented unresolved; no account-wide claim |
| Provenance | **v1.0.0 fresh provenance PASS** on `a7d2327` (clean-checkout 9/9, 0 skipped, 0 blockers; 1,363 files matched; 12 images/14 containers; models PASS; rc.3 A–D/F PASS with 14 reviewed changes); rc.4 tag provenance archived; rc.4 tag `aa55b3a` unchanged |
| Security review | Four requested CodeQL categories reviewed/fixed; final triage: **8 open alerts**, all synthetic/test (9–12) or rc.3 historical (3–6); **none on release runtime code**; 1/7/8/13 fixed/closed; UFW active/SSH 22 only; app ports loopback-only; demo has no OpenRouter key |
| Host firewall | Not applied; optional owner approval only |
| CI / governance | tesseract for unit job; security-controls and rag-gate jobs; Issues #1–#10 (rc.4 tracking #10); branch protection enabled and enforced |

## Start here

These pages are prepared for the Lead to copy into the GitHub Wiki; page-name
links resolve there, while repo paths resolve from the public repository.

* [Architecture](Architecture) — trust boundaries, compiler/gateway split, RAG gate and risk gate.
* [Privacy](Privacy) — masking, DTO construction, disclosure budget and risk gate.
* [Benchmarks](Benchmarks) — frozen mock/replay, live repeats, Arm E, RAG-HARD and extended retrieval history.
* [Demo](Demo) — isolated synthetic demo, rc.4 public quick-tunnel acceptance and limits.
* [Security](Security) — ST-01–ST-16, egress, secret scan, OpenRouter project-key guardrail actions.
* [Limitations](Limitations) — what is not proven and what must not be claimed.
* [Release-Traceability](Release-Traceability) — AC mapping and evidence index.

## Honest boundaries

No anonymity, differential-privacy, GDPR-certification, air-gap or “zero
leakage” claim is made. rc.4's public demo and video pass AC-11 and AC-12 via
ephemeral quick tunnels, but final provenance is PASS; the rc.3 quick-tunnel
evidence is historical, not rc.4, and any tunnel is ephemeral with no durable
deployment or per-visitor workspace isolation. The OpenRouter dedicated
`v1.0.0` is **released**; owner GO, visual baseline acceptance and the
non-blocking Social Preview approval are recorded. PV-1301 is PASS; 12/12 AC
and 5/5 gates pass; fresh provenance/clean-checkout PASS on `a7d2327`; residual
USD 0.01252510 accepted as documented unresolved. Non-blocking owner actions:
manual Social Preview upload (GitHub REST has no endpoint), optional v2
public-evidence sanitization, optional host firewall/durable URLs. Post-v1.0.0
backlog: Issues #9 and #18. GitHub About topics set (20). See [Limitations](Limitations) and the
[Release Readiness Report](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/release-readiness-report.md).

* [README](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/README.md)
* [Changelog](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/CHANGELOG.md)
* [Acceptance matrix](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/acceptance-matrix.md)
