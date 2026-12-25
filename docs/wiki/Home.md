# PrivateVault CFO — Wiki Home

PrivateVault CFO is a local-first, privacy-preserving personal CFO reference
implementation: deterministic double-entry ledger, forecasts and scenarios, local
RAG, and a consent-gated hybrid AI path where a separate Financial Privacy
Gateway permits only typed, coarse features. All data in the repository is
synthetic.

**Current release candidate:** `v1.0.0-rc.4` (package `1.0.0rc4`), **not**
`v1.0.0`. The rc.4 release tag `v1.0.0-rc.4` is published and final provenance is PASS; the
rc.4 public demo and video have passed AC-11 and AC-12. The latest generated
acceptance matrix records **12 PASS, 0 FAIL, 0 BLOCKED, 0 NOT RUN**.
Mandatory gates are separate:
**RAG-HARD-01 PASS**, **PV-1302-ARM-E PASS**, **NET-ENFORCE-01 PASS**,
**PV-1301-OPENROUTER-ZDR BLOCKED**, **PV-1305-PROVENANCE PASS**. A 12/12
matrix would still not authorize `v1.0.0`; that tag/release needs explicit owner
approval. Re-run
[`scripts/acceptance_matrix.py`](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/scripts/acceptance_matrix.py)
for current counts.

> Repository: <https://github.com/SergeyGer/PrivateVault-CFO>. The rc.3 commit/tag
> and evidence are public; the rc.4 release tag `v1.0.0-rc.4` is published with
> its documentation and evidence tree.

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
| OpenRouter ZDR | API checks pass: effective `zdr_required` true all five groups, paid/free training disabled, two models available via Azure; owner reports dedicated guardrail; owner attestation unsigned (8 confirmations) → PV-1301 BLOCKED; residual USD 0.01252510 unattributed; no account-wide claim |
| Provenance | PV-1305 PASS; final clean-checkout PASS on `816a6e6` (9/9 suites) |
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
project-key owner attestation/signature (8 confirmations), the documented usage
residual, owner visual/Social Preview review, and explicit owner approval for
`v1.0.0` remain open. See [Limitations](Limitations) and the
[Release Readiness Report](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/release-readiness-report.md).

* [README](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/README.md)
* [Changelog](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/CHANGELOG.md)
* [Acceptance matrix](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/acceptance-matrix.md)
