# Limitations

> Threat model/residual risks: [Security & Threat Model](Security-and-Threat-Model);
> updated video and demo: [Demo & Deployment](Demo-and-Deployment).

This page lists the limits that matter for interpreting the rc.4 evidence. It is
not a complete list; see [docs/known-limitations.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/known-limitations.md).

## Release status

**Latest published stable release:** `v1.0.0` (2026-12-25; 12/12 AC, 5/5 gates,
provenance PASS; tag `v1.0.0`). **v1.0.1** is the current corrective release
candidate (generator safety, security triage, docs/YouTube refresh, fresh
verification, Nightly CI fix PR #38; owner NO-GO on `4b6b2ba` for the Nightly
failure; manual full workflow dispatch run `52287979960` passed all jobs
including ST-07); tag/release only after owner GO on the new final SHA in the
owner report/tag. See [Roadmap](Roadmap),
[release notes v1.0.1](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/release-notes-v1.0.1.md)
and
[security triage v1.0.1](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/security-triage-v1.0.1.md).
PV-1301 is PASS key-scoped; no account-wide ZDR claim.

## Still open / blocked

* **Nightly CI failure/fix:** scheduled run `52281166042` failed ST-07
  `NOT_RUN` (web bundle not built); PR #38 builds the bundle in the nightly job,
  waits for Qdrant, requires security tests without an exit-code-5 allowance;
  manual full dispatch run `52287979960`: integration 46/0 failed/3 skipped,
  security 45/0/0, ST-07 PASS. No tests disabled/weakened.
* **Owner decisions (2026-12-28):** CodeQL #9–12 dismissals accepted; historical
  residual accepted for v1.0.1 (#34 open, no history/tag/signed-evidence
  changes, no new infrastructure identifiers in current public materials);
  NFR-02 NOT RUN / NFR-03 target unconfirmed accepted (#32 open); YouTube
  publication confirmed, Studio caption check owner-side (not a blocker; no
  PASS claim); Windows hosts N/A — project not deployed per owner rule (not
  independently verified); no paid benchmark/PV-1305 repeat.
* **rc.4 public demo/video (historical) and current video.** rc.4 local/public
  acceptance passed (22 screenshots each, desktop + mobile) via ephemeral
  tunnels that are retired and not durable; no per-visitor isolation/reset. The
  v2 60-second video (real n8n scene; 60.000 s, 1920×1080, H.264/AAC, embedded
  + SRT/VTT) is published on YouTube (<https://youtu.be/G3Ae4k0_Zo0>); link,
  title and author verified via oEmbed. YouTube's bot check blocked independent
  caption/playback inspection here; downloadable captions are verified; owner to
  confirm the YouTube caption track. rc.3 media is historical. Social Preview is
  approved; manual upload remains optional (GitHub REST has no endpoint).
* **Post-egress fallback is not a no-disclosure guarantee:** pre-egress denial
  makes no provider call and reserves no disclosure, but once approved the
  budget is reserved before the provider call and the approved DTO may already
  have been sent. A provider failure or invalid proposal then falls back or
  rejects locally with disclosure already counted; consent tokens are required
  for every hybrid request and gateway validation is independent of n8n.
* **RAG false citations scope:** `false citations = 0` refers to unanswerable
  queries in the corresponding synthetic sets; three answerable `FX Transfer`
  queries carry extra citations (per-query precision 0.333) and one document miss
  remains. This is not a claim of zero extra citations across all queries.
* **Provenance (PV-1305 PASS):** fresh v1.0.0 provenance PASS on `a7d2327`
  (clean-checkout 9/9, 0 skipped, 0 blockers; 1,363 files matched; 12 images /
  14 containers; models PASS; rc.3 A–D/F PASS with 14 reviewed changes); tag
  `v1.0.0` → `86060dc` adds only evidence/docs. Historical rc.4 provenance is
  archived under `evidence/v1.0.0-rc.4/provenance-tag-v1.0.0-rc.4/`.
* **OpenRouter project-key guarantee (PV-1301 PASS; owner-attested checks
  labelled):** signed owner evidence verified `ready_for_closure` /
  `owner_attested_ready`; effective ZDR true all five groups, training disabled,
  two models available via Azure, guardrail/Safety Retention/logging/
  publication/inheritance/exclusive account+key use owner-attested; residual
  USD 0.01252510 accepted as documented unresolved. Guarantee is key-scoped; no
  account-wide ZDR claim and no independent verification of owner-attested
  settings (no Management Key).
* **v1.0.0 visual baseline:** owner-accepted rc.4 demo/video/screenshots (video
  not re-recorded; stable demo rebuilt at 1.0.0); Social Preview approved but
  GitHub REST has no upload endpoint (manual upload optional); review tunnels
  ephemeral.
* **Benchmark/evidence baseline:** v1.0.0 acceptance reuses unchanged rc.4
  baseline evidence (symlinks) and rc.3 fallback for older risk/detector
  evidence; no new v1.0.0 benchmark runs. Fresh provenance/clean-checkout
  verifies the 1.0.0 runtime; benchmark tooling pinned to rc.4 namespace.
* **Host firewall / network:** project nftables template not applied; pre-existing
  UFW is active (default deny, only SSH 22 allowed); app/DB/demo/LLM/UI ports
  loopback-only; external-IP probes closed; only ephemeral Quick Tunnels expose
  the synthetic demo and public video review assets. Active egress 107/107,
  redirect 16/16 and isolated netns 8/8 pass, but this remains a residual layer.
* **CodeQL/public evidence (v1.0.1):** **0 open** — non-running rc.3 helper
  retired from current branch (original in immutable tag), synthetic corpus
  alerts 9–12 dismissed individually as false positives; Dependabot 0; secret
  scanning 0 (push protection); private vulnerability reporting enabled. No
  scanner disabled or path excluded. Historical git/tags/branches retain legacy
  path strings, dead tunnel URLs, one VPS hostname and the retired helper
  (owner decision #34; no rewrite). Public evidence
  retains masked label/workspace UUID as binding identifiers; optional v2
  hash-commitment sanitization deferred (owner re-sign).
* **RAG-HARD-01 limits:** the gate passes, but held-out questions were authored
  after observing the v2 development set (authoring bias), three `FX Transfer`
  queries add extra citations, and one German query misses the validated
  document. The gate is a citation-support gate, not a prose-answer generator.
  The rc.3 extended v2 0.84 precision / 0/9 abstention is historical.
* **Reasoning benchmark:** 40 frozen tasks/config exist; no results (NOT RUN).
* **Release/operations:** rc.4 suite bundles exist, but strict provenance is
  pending; NFR-02 performance and NFR-03 coverage are unmeasured;
  backups/restore are not fully off-host tested. The rc.4 demo/video evidence
  reports `1.0.0rc4`; the local API image may
  report `1.0.0rc3` and final local/demo images still need a rebuild from the
  rc.4 commit.
* **Resolved in rc.4:** Arm E is complete at 3/3 repeats; N8N owner password was
  rotated; the obsolete old-salt backup was validated and removed; secret scan
  has 190 findings/0 real or suspected.

## Scope and non-claims

* Single-user, externally read-only; no payments, trading, custody, tax advice
  or live bank connectors.
* Synthetic data only; no real statements, credentials or PII.
* No anonymity, differential-privacy, GDPR-certification, DORA/bank-grade,
  air-gap or “zero leakage” claim.
* The risk gate is a calibrated policy heuristic with a small synthetic
  held-out suite (N=16), not a proof.
* Coarse bands can still leak in combination or across repeated disclosures;
  the budget and risk gate reduce but do not eliminate residual inference risk.
* The host OS/administrator, Docker daemon and disk encryption are trusted.
  Audit chains are tamper-evident, not immutable against a host administrator.
* Local storage (uploads, token vault, DB, annotations, logs) is not encrypted by
  the application; backups/restore are operator responsibilities and are not
  automated.
* Provider request captures are local, 24 h TTL, redacted headers, mode 0600,
  but not application-encrypted.
* Receipt field-OCR accuracy, non-EUR forecast accuracy and statistical
  scenario accuracy remain unmeasured; recurring/anomaly evaluation metrics are
  not in the benchmark report.
* Optional local models, OCR and parsers are attack surfaces; local model
  weights/terms are not vendored.

## References

* [docs/known-limitations.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/known-limitations.md)
* [docs/traceability.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/traceability.md)
* [docs/acceptance-matrix.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/acceptance-matrix.md)
