# PrivateVault CFO — Wiki Home

PrivateVault CFO is a local-first, privacy-preserving personal CFO reference
implementation: deterministic double-entry ledger, forecasts and scenarios, local
RAG, and a consent-gated hybrid AI path where a separate Financial Privacy
Gateway permits only typed, coarse features. All data in the repository is
synthetic.

[![Watch the 60-second PrivateVault CFO demo](https://raw.githubusercontent.com/SergeyGer/PrivateVault-CFO/main/docs/video/privatevault-cfo-youtube-thumbnail.png)](https://youtu.be/G3Ae4k0_Zo0)

[Watch the demo on YouTube](https://youtu.be/G3Ae4k0_Zo0) · [Video materials and archive](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/video/README.md)

**Current state (2026-12-28):** **`v1.0.1` is released** — tag
[`v1.0.1`](https://github.com/SergeyGer/PrivateVault-CFO/releases/tag/v1.0.1) →
`3fbb526e29d7d16bf3b1da3cb8eba2472d6e0b86`; normal **Latest** release with **14**
checksum-verified assets; demo deployed from the tag and stopped. v1.0.0 and its
10 assets remain available. The Nightly CI failure that caused the owner NO-GO on
`4b6b2ba` was fixed in PR #38; final full manual `workflow_dispatch` run
`52289059655` passed all jobs (Nightly: integration 46/0 failed/3 skipped;
security 45/0/0; ST-07 PASS). Project is in **maintenance mode** (public, not
archived; security/critical fixes only). See [Roadmap](Roadmap),
[release notes v1.0.1](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/release-notes-v1.0.1.md)
and [security triage v1.0.1](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/security-triage-v1.0.1.md).

**v1.0.0 baseline:** `v1.0.0` (published 2026-12-25;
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
| RAG-HARD-01 | PASS: frozen 235 queries + 58 expanded unanswerables; BGE-M3 Tx R@10 1.000000, Doc R@10 0.994350, false abstention 0, **false citations 0 on unanswerable sets**, oracle 120/120; 3 answerable `FX Transfer` extra-citation queries + 1 doc miss remain limits |
| Full ingestion / decision trace / fault injection | rc.3 evidence retained; rc.4 reruns exist |
| Live benchmark A–D/F | rc.3 3/3 complete, AC-09 PASS; documented spend $4.15282928 of $5; rc.4 made no new paid cloud calls |
| Arm E local LLM | rc.4 3/3 repeats complete (120/120 E+F each; combined utility 0.867361); 7B post-selection reference |
| Public demo | rc.4 AC-11 PASS via ephemeral quick tunnel (22 desktop/mobile screenshots); not durable |
| Video / social preview | v1.0.0 baseline AC-12 PASS; **updated 60 s v2 with real n8n scene** in repo (see [Demo & Deployment](Demo-and-Deployment)); Social Preview approved, no GitHub REST upload endpoint (manual optional) |
| OpenRouter ZDR | **PASS**: signed owner evidence verified `ready_for_closure` / `owner_attested_ready`; effective ZDR true all five, training disabled, two models via Azure; residual USD 0.01252510 accepted as documented unresolved; no account-wide claim |
| Provenance | **v1.0.0 fresh provenance PASS** on `a7d2327` (clean-checkout 9/9, 0 skipped, 0 blockers; 1,363 files matched; 12 images/14 containers; models PASS; rc.3 A–D/F PASS with 14 reviewed changes); rc.4 tag provenance archived; rc.4 tag `aa55b3a` unchanged |
| Security review | Four requested CodeQL categories reviewed/fixed; final triage: **8 open alerts**, all synthetic/test (9–12) or rc.3 historical (3–6); **none on release runtime code**; 1/7/8/13 fixed/closed; UFW active/SSH 22 only; app ports loopback-only; demo has no OpenRouter key |
| Host firewall | Not applied; optional owner approval only |
| CI / governance | 7/7 required checks green on release commits; main protected (PR-only, strict, linear, admin enforcement); Issue #8 closed; #9/#18 roadmap; 20 About topics |
| Architecture & workflows | System architecture + hybrid AI data flow diagrams (pre/post-egress split); real n8n 4K originals + compact crops; Workflow A/C docs; updated 60 s video with n8n scene |
| Refinement (post-v1.0.0) | Accuracy: pre-egress denial vs post-egress fallback; consent token for every hybrid request; gateway independent of n8n; RAG false citations qualified to unanswerable sets. Presentation: compact n8n crops, mobile-first 4:5 LinkedIn graphic, 1280×720 YouTube thumbnail, 176-word first-person LinkedIn post; DEV article 1,450 words. No external publication; tag/release unchanged |

## Start here

| Page | Focus |
| --- | --- |
| [Roadmap](Roadmap) | Active issues, owner actions, release gate (source of truth: GitHub Issues/Releases) |
| [System Architecture](System-Architecture) | Components, deployment topology and trust boundaries |
| [n8n Workflows](n8n-Workflows) | Real screenshots and orchestration logic |
| [Ingestion Workflow](Ingestion-Workflow) | Workflow A: validation, bounded polling, error handling |
| [Advisory Workflow](Advisory-Workflow) | Workflow C: consent gate, local-only default, fallback |
| [Financial Privacy Gateway](Financial-Privacy-Gateway) | Compiler boundary, consent, budget, validation |
| [Hybrid AI Data Flow](Hybrid-AI-Data-Flow) | Numbered flow and cloud trust boundary |
| [Evaluation & Benchmarks](Evaluation-and-Benchmarks) | Methodology, results, labels and limitations |
| [Security & Threat Model](Security-and-Threat-Model) | Threats, defenses and residual risks |
| [Demo & Deployment](Demo-and-Deployment) | Installation, updated video, synthetic demo |
| Existing detailed pages | [Architecture](Architecture) · [Benchmarks](Benchmarks) · [Security](Security) · [Privacy](Privacy) · [Limitations](Limitations) · [Release-Traceability](Release-Traceability) · [Demo](Demo) |

## Honest boundaries

No anonymity, differential-privacy, GDPR-certification, air-gap or “zero
leakage” claim is made. **v1.0.0 is released** (owner GO, visual baseline
acceptance and Social Preview approval recorded). PV-1301 is PASS; 12/12 AC and
5/5 gates pass; fresh provenance/clean-checkout PASS on `a7d2327`; residual USD
0.01252510 accepted as documented unresolved. The updated 60 s video (v2)
adds a real n8n scene; the accepted v1.0.0 baseline video/screenshots remain
unchanged. n8n calls only the local API; the Financial Privacy Gateway is a
separate service, and its validation applies to every hybrid request whether or
not n8n is used. Pre-egress denial makes no provider call and reserves no
disclosure; post-egress provider failure or invalid proposal can occur after the
approved DTO was sent and budget reserved, with local fallback/rejection not
undoing disclosure. Quick-tunnel links are ephemeral and not permanent. OpenRouter
ZDR is key-scoped: request config is API/gateway-verified, guardrail scope is
owner-attested (no Management Key); no account-wide ZDR, independent-audit or
absolute-confidentiality claim. Security triage v1.0.1: CodeQL **0 open** (8 → 0; rc.3 helper retired from
current branch, synthetic fixture alerts dismissed individually as false
positives), Dependabot **0**, secret scanning **0** (push protection enabled);
see [security triage v1.0.1](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/security-triage-v1.0.1.md).
v1.0.1 P0 fixes: generator safety PR #26; security retirement PR #27.
Maintenance roadmap: Issues **#28–#34** (umbrella #18); Social Preview manual
upload remains optional. YouTube publication is owner-confirmed; the Studio
caption check stays owner-side (not a blocker; no caption PASS claim). Owner
accepted CodeQL #9–12 dismissals, historical residual (#34 open), NFR-02/03
limits (#32 open) and Windows N/A (project not deployed per owner rule; not
independently verified). No new feature development in maintenance mode.
GitHub About topics set (20). See [Limitations](Limitations) and the
[Release Readiness Report](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/release-readiness-report.md).

* [README](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/README.md)
* [Changelog](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/CHANGELOG.md)
* [Acceptance matrix](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/acceptance-matrix.md)
