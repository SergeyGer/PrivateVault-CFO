# PrivateVault CFO v1.0.0 — Release Notes (DRAFT)

> **DRAFT — NOT RELEASED.** `v1.0.0` has **not** been tagged or released. This
> draft is prepared for the owner's release decision per the Release Readiness
> Report. The existing `v1.0.0-rc.4` tag stays unchanged. A fresh provenance run
> on the final commit and the owner's explicit approval are required before any
> `v1.0.0` tag/GitHub Release is created.
>
> **Positioning:** PrivateVault CFO is a self-hosted, synthetic-data-first
> privacy/control demonstrator for personal-finance workflows. It is **not** a
> certified production-ready financial product, not an audited service, and not
> a guarantee of absolute confidentiality, anonymity or regulatory compliance.
> Do not use it with real bank credentials or as the sole system of record.

## Release candidate

* Release: `v1.0.0` (planned; not yet tagged).
* Final release-candidate commit: **`b6a1df9`** (`PR #16`, preceded by
  finalization commit `d9d4922` / PR #15). Fresh provenance **PASS** on
  `b6a1df9`: tested == committed, worktree clean, clean-checkout 9/9 (0
  skipped), images/models/rc.3 PASS, 0 blockers, in
  `evidence/v1.0.0-rc.4/provenance/`. The final evidence commit after it adds
  only provenance/report/evidence/docs. The rc.4 release tag remains
  `v1.0.0-rc.4` → `aa55b3a` (tested runtime `816a6e6`); it is not moved or
  reused.
* Package/API `1.0.0` (rc.4 metadata `1.0.0rc4`); web/UI `1.0.0` (rc.4 metadata
  `1.0.0-rc.4`). Version strings are updated only when the owner approves the
  `v1.0.0` tag.
* No paid inference/benchmark calls, GPU rental or hardware purchase were made
  for release finalization; additional budget $0.

## Highlights since v1.0.0-rc.3

* **Deterministic RAG evidence gate (`RAG-HARD-01`, PV-1303).** Frozen held-out
  set of 235 queries (177 answerable, 58 unanswerable) plus a separate expanded
  unanswerable set of 58; deterministic statuses (`SUPPORTED`,
  `INSUFFICIENT_EVIDENCE`, `NOT_FOUND`, `REQUIRES_CLARIFICATION`); new
  `POST /v1/rag/answer`. Result: Tx R@10 1.000000, Doc R@10 0.994350, Tx
  precision 0.988701, Doc precision 0.985876, unanswerable detection 1.000000,
  false abstention 0.000000, false citations 0, cross-profile 0, oracle
  1.000000; old nine unanswerables 9/9; expanded 58/58; BGE-M3 primary with
  MiniLM/hashing baselines producing identical decisions. Limits: authoring
  bias, three `FX Transfer` extra-citation queries, one document miss
  (`rh-P09-0027`).
* **Arm E completed (PV-1302).** 3/3 repeats, 120/120 E + 120/120 F each; R1
  utility 0.89375, R2/R3 0.854167, combined 0.867361 (95% CI
  0.854167–0.879861), validity 0.575 / 0.469444; 191/360 invalid proposals
  rejected, 0 accepted. 7B dev pilot is a post-selection reference: 12/12
  attempted, 9 complete, 3 `PROPOSAL_JSON_PARSE_ERROR`, 0 timeouts, no 7B
  utility claim; selected model remains 3B. CPU-only, no GPU.
* **OpenRouter project-key ZDR closure (PV-1301/PV-1202).** Signed sanitized
  owner attestation + read-only verification: `ready_for_closure` /
  `owner_attested_ready`; 18/18 mandatory checks pass or owner-attested; 6
  API/gateway-verified (effective `zdr_required` true all five groups;
  paid/free training disabled; two approved models exactly, canonical slugs and
  Azure routes; gateway key match; no fallbacks) and 12 owner-attested (dedicated
  `PrivateVault-CFO-Privacy` guardrail assigned directly to the target key, not
  workspace default; Safety Retention exceptions off; logging/Broadcast/data-use
  discount off; publication off; inheritance; exclusive account/key use).
  Guarantee scope is the **dedicated project key only** — no account-wide ZDR
  claim, no Management Key, no independent audit. Residual USD 0.01252510 is
  reviewed and accepted by the owner as documented unresolved (origin not
  established; no extra spend since rc.3).
* **Security hardening.** N8N owner-password rotation; obsolete salt backup
  validated and removed; final secret scan PASS (190 findings, 0 real/suspected;
  61 placeholder, 86 synthetic, 34 test fixture, 5 docs, 4 SHA-256 integrity
  hashes; gitleaks 8.24.2); ST-01..16 16/16; egress 107/107, redirect 16/16,
  netns 8/8; host firewall/UFW not modified by the project (pre-existing UFW
  active, only SSH 22 allowed); final CodeQL review of the four requested alert
  categories (video range-server allowlist, mock-API log redaction, detector
  ReDoS, dev-static output redaction) with regression tests — see
  `docs/security-final-review.md`. CodeQL final state: **no open alert in the
  four reviewed rc.4 categories**; 12 pre-existing alerts remain (bootstrap-n8n/
  synthetic storage, rc.3 historical range-server, egress-probe TLS); alerts
  2/22/23 dismissed as reviewed false positives.
* **Provenance (PV-1305).** rc.4 tag: tested runtime == commit `816a6e6`,
  clean worktree, clean-checkout 9/9 suites, images 11/11 + 14 containers,
  models PASS, rc.3 cloud evidence preserved, 4 skipped tests explained, 0
  blockers. Fresh finalization provenance on `b6a1df9`: **PASS**, clean-checkout
  9/9, 0 skipped, 1,362 tested files matched, rc.3 A–D/F PASS (1,133 checks;
  the ReDoS hardening is an explicitly reviewed change), 0 blockers; the rc.4
  tag provenance is archived under `provenance-tag-v1.0.0-rc.4/`.
* **Demo/video (PV-1306).** Isolated synthetic demo, local 15/15 and public
  15/15 checks, 22 desktop/mobile screenshots, 60.000 s 1920×1080 H.264/AAC
  video with English SRT/VTT + embedded `mov_text`, 5 s problem opener, 5 s
  final GitHub end card, mobile playback, Social Preview artwork (1280×640 and
  other sizes) prepared but **not uploaded**. Captions reviewed: brief captions
  9 and 14 extended for reading time (no burned-in text). Public demo has no
  OpenRouter key, provider mock, demo mode on, synthetic data only.
* **CI and governance.** 7/7 required GitHub Actions checks green; `main`
  protected (PR-only, 7 required checks, strict, linear history, no
  force-push/deletion, admin enforcement, conversation resolution). GitHub
  Issues #1–#10 tracked rc.4; #6 (PV-1301) closed, #8 (v1.0.0 gate) and #9
  (roadmap) open. Repository About topics set.

## Verification summary (final candidate state)

* Acceptance matrix: **12/12 AC PASS** (AC-01..AC-12).
* Mandatory gates: **5/5 PASS** — RAG-HARD-01, PV-1302-ARM-E,
  PV-1301-OPENROUTER-ZDR, PV-1305-PROVENANCE, NET-ENFORCE-01.
* `release_ready_for_owner_approval=true`; `v1.0.0` still requires explicit
  owner approval. The only release-decision blocker is that approval.
* **GO/NO-GO recommendation: GO** for the owner to approve the release
  (conditional on visual/real-device acceptance); **NO-GO for creating the tag
  or GitHub Release before explicit approval**.
* Public-repository readiness: clean `main`, CI 7/7 green on `b6a1df9` and the
  evidence commit, protected branch, no `v1.0.0` tag/release, no secrets; fresh
  clean-checkout provenance PASS on `b6a1df9`; see
  `docs/release-readiness-report.md`.

## Known limitations (must be carried into the release)

1. Not certified/audited production finance software; self-hosted
   demonstrator with synthetic data. No absolute confidentiality/anonymity or
   account-wide ZDR guarantee. The OpenRouter guarantee is key-scoped and
   owner-attested where not API-visible (no Management Key); Safety Retention,
   logging, publication, inheritance, guardrail scope and key exclusivity are
   not independently verified; key-scoped API cannot prove absence of external
   use.
2. Usage residual USD 0.01252510 remains unattributed (owner-accepted as
   documented unresolved); provider billing/Activity evidence would be needed
   to attribute it precisely.
3. Owner visual/real-device acceptance, Social Preview upload, and any durable
   demo/video URLs remain open. Quick-tunnel links are ephemeral; the durable
   video is GitHub-hosted; no YouTube upload. Public demo is a shared synthetic
   workspace without per-visitor isolation or session reset.
4. Host firewall/global network configuration was not modified by the project;
   pre-existing UFW allows SSH 22 only. Run the optional project nftables
   template only with owner approval and tested rollback.
5. Benchmark/evidence limits: oracle/ceiling effects, authoring bias and
   extra-citation/document-miss cases in RAG-HARD, 7B post-selection pilot with
   parse failures (no 7B utility claim), partial reasoning coverage (21/40) and
   negative incremental value, NFR-02 performance and NFR-03 coverage not
   measured, historical rc.2/rc.3 gaps preserved.
6. Pre-existing CodeQL alerts outside the reviewed four categories remain (12
   open: bootstrap-n8n synthetic clear-text storage/logging, egress-proxy probe
   TLS, rc.3 historical range-server); rc.3 historical range-server must not be
   run. No open alert remains in the four reviewed rc.4 categories (alerts 2, 22,
   23 dismissed as reviewed false positives).
7. No paid LLM calls, GPU rental, purchases or infrastructure expansion were
   authorized or used for finalization; additional budget $0.
8. Before `v1.0.0`: owner approval and visual/Social Preview acceptance; fresh
   provenance is already PASS on `b6a1df9`; do not reuse or move the
   `v1.0.0-rc.4` tag. Version metadata changes to `1.0.0` only with the
   approved release. Public evidence v2 sanitization is optional (owner
   re-sign).

## Upgrade / installation notes (from rc.4)

* Python 3.12, Node 22 for the web build, Docker Compose; copy `.env.example` to
  `.env` with local-only defaults; `make bootstrap` / `make demo-up`.
* Default provider remains deterministic mock/replay; live cloud is disabled by
  default and requires explicit configuration/authorization. Never commit
  `.env` or `.git-token`; rotate any credential exposed outside your vault.
* Read `docs/deployment.md`, `docs/runbook.md`, `docs/known-limitations.md` and
  `docs/release-provenance.md` before operating.

## Artifacts and evidence

* Repository: https://github.com/SergeyGer/PrivateVault-CFO
* Acceptance matrix: `docs/acceptance-matrix.md`
* Release Readiness Report: `docs/release-readiness-report.md`
* Visual acceptance links: `docs/visual-acceptance.md`
* OpenRouter evidence: `evidence/v1.0.0-rc.4/security/openrouter_*`
* Security final review: `docs/security-final-review.md`
* Provenance: `evidence/v1.0.0-rc.4/provenance/`
* Demo/video: `docs/demo.md`, `docs/video/privatevault-cfo-60s.mp4`,
  `docs/video/index.html`, `docs/social-preview/`
* Wiki: https://github.com/SergeyGer/PrivateVault-CFO/wiki

## Owner actions before tagging v1.0.0

1. Review and accept the final Release Readiness Report and this Release Notes
   draft; explicitly approve the `v1.0.0` tag and GitHub Release.
2. Visual/real-device acceptance of demo/video/screenshots; approve and upload
   the 1280×640 Social Preview (not uploaded by automation).
3. Optionally approve the public-evidence sanitization v2 (hash commitments for
   masked label/workspace) before tagging; see
   `docs/openrouter-public-evidence-sanitization.md`.
4. Approve optional host firewall/durable URL changes; none are made now.

**No `v1.0.0` tag or GitHub Release is created by the agent.**
