# Limitations

This page lists the limits that matter for interpreting the rc.3 evidence. It is
not a complete list; see [docs/known-limitations.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/known-limitations.md).

## Release status

`v1.0.0-rc.3` is a release candidate, **not `v1.0.0`**. No `v1.0.0` release is
authorized. The latest generated acceptance matrix records 12 PASS, 0 FAIL,
0 BLOCKED and 0 NOT RUN; AC-12 PASS is based on the produced and verified video,
and the release is still withheld on the OpenRouter ZDR account verification and
the Arm E repeated-run/7B-pilot requirements.

## Still open / blocked

* **60-second video (AC-12):** produced and verified (MP4, English voiceover,
  SRT/WebVTT, evidence and mobile playback check), but the public review link is
  an ephemeral Quick Tunnel; no durable video-platform upload has been made and
  the generated acceptance matrix records AC-12 as PASS.
* **Arm E local LLM:** repeat 1 complete (120/120; 3B selected on dev at utility
  0.9167; held-out utility 0.8938, validity 0.575, p50 55.6 s); only 1/3 repeats;
  7B pilot did not complete. AC-10's latest PASS is on the independent risk gate,
  not on Arm E.
* **OpenRouter account/ZDR:** application request config passes; account
  verification is FAIL/BLOCKED (management key absent, `zdr_required=false`,
  `free_model_training_disabled=false`). No ZDR-only claim.
* **Host firewall:** not applied; active egress and redirect tests pass, but
  this remains a residual layer.
* **Public demo:** AC-11 passed through an ephemeral Cloudflare quick tunnel;
  there is no durable public deployment, per-visitor workspace isolation or
  per-session reset.
* **Retrieval quality:** extended v2 citation precision is below 0.90 and all
  providers abstain on 0/9 unanswerable questions while falsely citing 9/9.
* **Reasoning benchmark:** 40 frozen tasks/config exist; no results (NOT RUN).
* **Owner hygiene:** rotate `N8N_OWNER_PASSWORD`; old-salt backup remains.
* **Release/operations:** rc.3 suite bundles/strict aggregate pending; NFR-02
  performance and NFR-03 coverage unmeasured; backups/restore not fully tested.
  The main API image was rebuilt to rc.3 at this snapshot; the isolated demo/video
  image still reports rc.2 from the same worktree and should be rebuilt before a
  durable deployment.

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
