# Limitations

> Threat model/residual risks: [Security & Threat Model](Security-and-Threat-Model);
> updated video and demo: [Demo & Deployment](Demo-and-Deployment).

This page lists the limits that matter for interpreting the rc.4 evidence. It is
not a complete list; see [docs/known-limitations.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/known-limitations.md).

## Release status

`v1.0.0-rc.4` is a release candidate, **not `v1.0.0`**. No `v1.0.0` tag or
release is authorized. The latest generated acceptance matrix records **12 PASS,
0 FAIL, 0 BLOCKED, 0 NOT RUN**; AC-11 and AC-12 pass on the rc.4 public demo
and video, while final provenance is PASS. Mandatory gates are separate: RAG-HARD-01 PASS,
PV-1302-ARM-E PASS, NET-ENFORCE-01 PASS, PV-1301-OPENROUTER-ZDR PASS,
PV-1305-PROVENANCE PASS. A 12/12 matrix would still not authorize `v1.0.0`.

## Still open / blocked

* **rc.4 public demo and video pass (AC-11, AC-12).** Local and public
  acceptance passed (22 screenshots each, desktop + mobile) against an
  ephemeral Cloudflare quick tunnel (URL not retained as a permanent link; the
  tunnel is not durable and there is no per-visitor workspace isolation or
  per-session reset). The 60-second English video (60.000 s, 1920×1080 H.264/AAC,
  embedded + SRT/VTT captions) passed media, HTTP 200/206 and mobile playback
  checks; its review page used another ephemeral tunnel (URL not retained), no
  YouTube upload was made and the durable deliverable is the GitHub-hosted MP4.
  rc.3 media is historical. Owner visual baseline acceptance is recorded; the
  Social Preview is approved with manual upload remaining optional (GitHub REST
  has no upload endpoint).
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
* **CodeQL/public evidence:** **8 open alerts remain** (synthetic corpus 9–12;
  rc.3 historical range-server 3–6); **none on release runtime code**; alerts
  1/7/8/13 fixed/closed; 2/22/23 reviewed false positives. Public evidence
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
