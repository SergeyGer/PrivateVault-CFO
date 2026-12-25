# Limitations

This page lists the limits that matter for interpreting the rc.4 evidence. It is
not a complete list; see [docs/known-limitations.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/known-limitations.md).

## Release status

`v1.0.0-rc.4` is a release candidate, **not `v1.0.0`**. No `v1.0.0` tag or
release is authorized. The latest generated acceptance matrix records **12 PASS,
0 FAIL, 0 BLOCKED, 0 NOT RUN**; AC-11 and AC-12 pass on the rc.4 public demo
and video, while final provenance is PASS. Mandatory gates are separate: RAG-HARD-01 PASS,
PV-1302-ARM-E PASS, NET-ENFORCE-01 PASS, PV-1301-OPENROUTER-ZDR BLOCKED,
PV-1305-PROVENANCE PASS. A 12/12 matrix would still not authorize `v1.0.0`.

## Still open / blocked

* **rc.4 public demo and video pass (AC-11, AC-12).** Local and public
  acceptance passed (22 screenshots each, desktop + mobile) against an
  ephemeral Cloudflare quick tunnel
  (`https://contests-namespace-indoor-timely.trycloudflare.com`); the
  tunnel is not durable and there is no per-visitor workspace isolation or
  per-session reset. The 60-second English video (60.000 s, 1920×1080 H.264/AAC,
  embedded + SRT/VTT captions) passed media, HTTP 200/206 and mobile playback
  checks; its review page is another ephemeral tunnel
  (`https://taken-root-teenage-schools.trycloudflare.com/`), no YouTube upload
  was made and the durable deliverable is the GitHub-hosted MP4. rc.3 media is
  historical. Owner visual review and Social Preview upload remain pending.
* **Provenance (PV-1305 PASS):** final clean-checkout run PASS on `816a6e6` (9/9 suites), 0 blockers; the tag commit adds only evidence/docs;
  image rebuilds; the rc.4 provenance directory is a scaffold.
* **OpenRouter project-key guardrail (PV-1301):** app request config passes, but
  the target inference key's effective `zdr_required` is true for all five groups
  (API-verified 2026-12-25T08:49Z); paid- and free-model training are disabled. Effective ZDR-only
  is BLOCKED pending the owner's dedicated PrivateVault CFO project-key
  Guardrail Policy in the existing Default Workspace (not a workspace-wide
  default; global account privacy unchanged), key-exclusivity confirmation,
  sanitized attestation, Safety Retention exclusion and prompt/observability
  logging confirmation. No ZDR-only or account-wide claim.
* **Host firewall:** not applied; active egress 107/107, redirect 16/16 and
  isolated netns 8/8 pass, but this remains a residual layer.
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
  has 188 findings/0 real or suspected.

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
