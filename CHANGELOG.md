## [v1.0.1] — 2026-12-28 — **released** (tag `v1.0.1` → `3fbb526`; maintenance mode)

**Published:** normal **Latest** GitHub Release
<https://github.com/SergeyGer/PrivateVault-CFO/releases/tag/v1.0.1> with **14
assets** (release notes, v2 MP4/SRT/VTT/poster, YouTube thumbnail, architecture
diagrams, n8n captures, evidence README/summary/archive, `SHA256SUMS`); all
assets downloaded and checksum-verified. Demo deployed and verified from the
published tag, then stopped. Owner GO given on
`3fbb526e29d7d16bf3b1da3cb8eba2472d6e0b86` after the Nightly CI fix (PR #38).
Project moves to **Maintenance Mode**; repository remains public and not
archived.



Corrective release on top of stable v1.0.0. **No new financial features,
connectors, models, trading functions or durable public service.** Budget $0; no
paid LLM/GPU/procurement; no OpenRouter guardrail, host firewall, secret or
branch-protection changes. Tags `v1.0.0`, `v1.0.0-rc.3` and `v1.0.0-rc.4` are not
moved; historical evidence is preserved (current-branch rc.3 video helper
retirement documented below).

* **P0 data-loss fix — synthetic corpus generator (PR #26).** Inputs and target
  safety validated before any write; new/empty targets allowed; existing
  non-empty targets require explicit `--force`/`force=True` and verified manifest,
  exact composition, SHA-256/size and profile scope; generation staged in a
  sibling 0700 temp dir, verified, then atomically swapped; failures preserve the
  previous corpus and remove staging; dangerous destinations and symlink
  components/members are refused. 13 new safety tests; full regeneration is
  byte-identical to frozen `corpus_v1` (995 files, manifest equal). Docs updated
  (`docs/synthetic-corpus.md`, `docs/engineering-contracts.md`); generator version
  remains 1.0.0 and frozen corpus bytes are unchanged.
* **P0 security triage (PR #27).** Open PRs 0; CodeQL 8 open → **0**; Dependabot 0;
  secret scanning 0 with push protection; private vulnerability reporting enabled.
  Non-running rc.3 review helper retired from current branch (original retained
  in immutable `v1.0.0-rc.3` tag with RETIRED note; current-branch rc.3 video
  manifest/checksums and root checksums updated; run instructions removed).
  Synthetic-fixture clear-text alerts 9–12 dismissed individually as false
  positives with per-alert data-flow comments; no scanner disabled and no path
  excluded. New retirement tests; `docs/security-triage-v1.0.1.md`.
* **Nightly CI fix (PR #38; owner NO-GO on `4b6b2ba`).** The 2026-12-28
  scheduled Nightly run (`52281166042`) failed ST-07 `NOT_RUN` because the
  nightly job did not build the web bundle. The job now installs Node 22, runs
  `npm ci`/`npm run build` before security tests, waits for Qdrant readiness
  before integration, runs integration and security as separate mandatory steps
  and no longer accepts exit code 5 (zero collected tests). No tests disabled or
  weakened. Manual full `workflow_dispatch` run `52287979960` passed all jobs:
  integration 46 (0 failed, 3 skipped), security 45 (0 failed, 0 skipped),
  ST-07 PASS (16/16 local controls). Final-main manual rerun in the owner report.
* **Owner decisions (2026-12-28):** CodeQL #9–12 dismissals accepted; historical
  residual accepted with no history/tag/signed-evidence changes (#34 stays open,
  no new infrastructure identifiers in current public materials); NFR-02 NOT
  RUN / NFR-03 target unconfirmed accepted (#32 stays open); YouTube publication
  confirmed (Studio caption check owner-side, not a blocker, no PASS claim);
  Windows hosts N/A — project not deployed per owner rule (not independently
  verified); no repeat of paid benchmarks/PV-1305; v1.0.0/v1.0.1 results remain
  distinct.
* **README and public materials.** Compact README entry point: purpose,
  non-claims, prominent [YouTube demo](https://youtu.be/G3Ae4k0_Zo0)/AI-role
  paragraph, clean-checkout demo (demo-up → demo-seed → demo-down), demo limits,
  architecture, current security/results, materials index. New
  `docs/video/README.md` archive (YouTube link, v2/baseline MP4, posters,
  SRT/VTT, thumbnail, technical details); `docs/public-artifacts.md` rewritten
  as durable materials index (ephemeral review-tunnel links retired);
  `SECURITY.md` rewritten for v1.0.x with real private-advisory channel, trust
  boundaries and gaps; demo/deployment/known-limitations/AGENTS/CONTRIBUTING and
  security docs reconciled; historical rc.4/v1.0.0 records marked as such.
* **Roadmap/Issues/Wiki.** Live Wiki gains `Roadmap`; Home/Demo/Demo and
  Deployment/Release Traceability/Limitations/Security updated; Issue #9 closed
  with continuation links; #18 updated to the v1.0.1 alert state and remaining
  decisions; Roadmap items link to active issues.
* **Public-materials hygiene.** Active docs no longer contain ephemeral
  Cloudflare Quick Tunnel URLs; e2e helper scripts use repo-relative paths and
  require explicit URLs instead of defaults. Forward-looking provenance no longer
  records `platform.node()`/absolute interpreter paths; sanitizer/check script
  added (see `scripts/check_public_materials.py`). Historical evidence/tags/branches
  retain legacy local-path strings, dead tunnel URLs, one VPS hostname and the
  retired helper; they are listed for a separate owner decision (no history
  rewrite/old-release edit this cycle). No real secrets, customer data or public
  IPs were found.
* **Version/release preparation.** Application version synchronised to `1.0.1`
  in Python/API/masking/gateway/web metadata and Docker build args; frozen
  policy/DTO/schema/parser/taxonomy/corpus versions unchanged. v1.0.1 release
  notes, readiness report, sanitized candidate evidence under `evidence/v1.0.1/` and owner pre-tag report added; release published 2026-12-28 with 14 verified assets.
  NFR-02 is NOT RUN; NFR-03 branch coverage is not verified at ≥85%; no old
  metrics are carried forward. YouTube caption-track verification was blocked by
  YouTube's bot check; link/title and downloadable captions verified.

## Post-v1.0.0 documentation/media refinement — 2026-12-25 (tag `v1.0.0` unchanged)

Second docs/media-only refinement PR; **no runtime change, no new tag/release,
no modification to `v1.0.0` or historical rc.3/rc.4 evidence**, budget $0, no
paid inference/GPU/procurement, no external publication.

* **Architecture accuracy:** `hybrid-ai-data-flow.{svg,png}` now separates
  **pre-egress refusal** (consent/policy/schema/risk/destination/budget denial:
  no provider call, no DTO sent, no disclosure reserved) from **post-egress
  failure/invalid proposal** (`DEGRADED_LOCAL` / `REJECTED_RESPONSE`: approved
  DTO may already have been sent, disclosure budget already reserved; local
  fallback/rejection does not undo disclosure). `system-architecture.*`, README,
  Wiki, DEV article, LinkedIn/DEV notes and technical docs (`architecture.md`,
  `privacy-gateway.md`, `n8n-workflows.md`, `known-limitations.md`) updated.
  Consent token is required for **every** hybrid request and gateway validation
  is independent of n8n; noted in all public summaries.
* **Benchmark accuracy:** `false citations = 0` is qualified as **0 on the
  unanswerable sets** in README, Wiki evaluation/benchmarks, DEV article and
  notes; three answerable `FX Transfer` queries with extra citations (per-query
  precision 0.333) and one document miss are preserved as known limits.
* **Presentation:** four compact n8n presentation crops (1920-wide, empty canvas
  removed; `<name>-compact.png`) added under `docs/screenshots/n8n/`; full-size
  originals 3840×2160 / 2560×1440 retained. New **1280×720 YouTube thumbnail**
  (`docs/video/privatevault-cfo-youtube-thumbnail.{svg,png}`) with app view,
  title, privacy-first emphasis and pre/post accuracy strip. New
  **mobile-first 4:5 LinkedIn architecture graphic** (`linkedin-architecture.png`,
  1080×1350; editable SVG); previous 1600×900 landscape preserved as
  `linkedin-architecture-wide.*`. Mobile readability tested at 390/360 px; prior
  landscape failed at 390 px. New 176-word first-person LinkedIn compact post
  (`linkedin-post-video-short.md`); long video (324) and architecture (421)
  posts updated with accuracy wording.
* **DEV article:** editorially revised to **1,450 words** (10 sections, 4 tags,
  4 figures using compact n8n overviews); exact historical spend/residual
  amounts removed and replaced with evidence links; pre/post-egress,
  consent/gateway independence and false-citation scope corrected; covers
  `article-cover.png` unchanged.
* **Preservation/verification:** `v1.0.0` tag → `86060dc`, release assets (10),
  baseline video hash and rc.3/rc.4 evidence unchanged; v2 video, SRT/VTT,
  poster and hashes unchanged (no re-render). New refinement evidence under
  `evidence/post-v1.0.0/promotion/refinement/` (mobile readability, thumbnail
  previews, link/scan checks). No new live calls; budget $0.

# Changelog

All notable changes are documented here. Dates are UTC unless noted. The
project is a synthetic-data-first privacy/control demonstrator, not a certified
production-ready financial product; historical release candidates remain below.
The stable release reports `1.0.0` across Python package, API, frontend and UI.

## Post-v1.0.0 documentation & media update — 2026-12-25 (tag `v1.0.0` unchanged)

Documentation/media PR only; **no runtime change, no new tag or release, no
modification to the v1.0.0 tag/release or historical rc.3/rc.4 evidence**, budget
$0, no paid inference/GPU/procurement, no external publication.

* **README** rebuilt as a professional entry point: banner, key capabilities,
  release status, demo/video/docs links, **Architecture & Workflows** section
  with system/hybrid diagrams and real n8n overviews, compact **Evidence &
  Benchmarks** table (live/mock/replay/deterministic labels) and limitations.
* **Architecture diagrams:** `docs/architecture/system-architecture.{svg,png}`
  (3000×1600) and `hybrid-ai-data-flow.{svg,png}` (2600×1800) with trust
  boundaries, typed-DTO crossing, refusal/local-only branch, untrusted-response
  validation and actual-sequence notes; earlier end-to-end overview retained.
* **n8n screenshots:** four real local editor captures under
  `docs/screenshots/n8n/` — Workflow A/C overview (3840×2160) and detail
  (2560×1440), same theme, no dialogs, no secrets/PII/private addresses; 4K
  editor capture used for the consent-gated Workflow C scene.
* **Updated 60-second video v2:** `docs/video/privatevault-cfo-60s-v2.{mp4,srt,vtt}`
  + poster + `index-v2.html`; new 17–23.2 s real n8n scene, updated narration
  (3 new TTS segments; existing baseline segments reused), 17 caption cues
  (max 20.0 cps), embedded `mov_text`; desktop+mobile playback PASS
  (readyState 4, 17 cues). Baseline `privatevault-cfo-60s.mp4` and release
  assets unchanged. Storyboard/script/verification: `docs/promotion/video/`.
* **Wiki:** new/updated pages for System Architecture, n8n Workflows, Ingestion
  Workflow, Advisory Workflow, Financial Privacy Gateway, Hybrid AI Data Flow,
  Evaluation & Benchmarks, Security & Threat Model, Demo & Deployment; Home
  documentation map updated.
* **Promotion drafts (not published):** DEV article (1,450 words) + cover
  (`docs/promotion/dev/`), LinkedIn video-first/architecture-first posts +
  `linkedin-architecture.png` + publication notes (`docs/promotion/linkedin/`).
* **Verification:** `evidence/post-v1.0.0/promotion/` — video playback/captions/
  hashes; public-material security scan **PASS** (gitleaks 0 leaks across new
  materials; 0 custom findings for keys/tokens/workspace UUID/VPS IP/quick-tunnel
  URLs/PII patterns; binary strings/metadata checked); ephemeral Quick Tunnel
  URLs removed from current public docs (historical evidence unchanged).
* **Release preservation:** `v1.0.0` tag → `86060dc` and release assets unchanged;
  rc.3/rc.4 tags/evidence unchanged; `docs/video/privatevault-cfo-60s.mp4` hash
  unchanged.

## [v1.0.0] — 2026-12-25 (stable release; tag `v1.0.0`)

Stable `v1.0.0` published:
[GitHub Release](https://github.com/SergeyGer/PrivateVault-CFO/releases/tag/v1.0.0)
(not pre-release). Python package/API/web/UI `1.0.0`; release images and demo
rebuilt at `1.0.0`. Fresh provenance **PASS** on runtime tested commit
`a7d2327` (clean-checkout 9/9, 0 skipped, 0 blockers; 1,363 tested files
matched; 12 images / 14 containers; models PASS; rc.3 A–D/F PASS with reviewed
ReDoS + benchmark-pin changes); final evidence/tag commit adds provenance/
acceptance/docs only. **12/12 AC PASS**, **5/5 mandatory gates PASS**,
`v1_0_0_authorized=true` (owner GO 2026-12-25 recorded); 7/7 required CI
checks. **PV-1301 remains PASS**; no account-wide ZDR claim, no Management Key,
guardrails unchanged; residual USD 0.01252510 accepted as documented
unresolved; v2 sanitization deferred to roadmap; host firewall unchanged;
budget $0. Final security triage fixed egress-probe TLS and bootstrap-n8n
logging/secret-write issues (alerts 1/7/8/13 closed); **8 open CodeQL alerts
remain, all synthetic/test (9–12) or rc.3 historical (3–6); none on release
runtime code** (roadmap #18). Architecture visualization added: end-to-end
trust-boundary SVG/PNG and real local n8n workflow screenshots. Visual baseline:
owner-accepted rc.4 demo/video/screenshots (not re-recorded); Social Preview
1280×640 approved; GitHub REST has no social-preview upload endpoint (manual
upload optional). Release Notes: `docs/release-notes-v1.0.0.md`; provenance:
`evidence/v1.0.0/provenance/`; acceptance: `docs/acceptance-matrix.md`;
release commit/tag and evidence: `v1.0.0`; rc.3/rc.4 tags and evidence preserved
unchanged; Issues #8 closed, #9/#18 roadmap.

## [v1.0.0-rc.4] — 2026-12-25 (release candidate; tag `v1.0.0-rc.4`)

Release candidate `v1.0.0-rc.4` (package metadata `1.0.0rc4`), tagged
`v1.0.0-rc.4`; tested runtime and provenance commit `816a6e6`, with the tag
commit adding only provenance/acceptance evidence and documentation on top (no
runtime changes). The rc.4 evidence tree is `evidence/v1.0.0-rc.4/`, and the
rc.3 commit/tag and evidence remain preserved. **`v1.0.0` is not authorized:**
the final generated acceptance matrix (2026-12-25T13:52:29Z) records
**12 PASS, 0 FAIL, 0 BLOCKED, 0 NOT RUN** (AC-11 passes on the rc.4 public demo
and AC-12 on the rc.4 video/public-review evidence), and mandatory gates are
separate: **RAG-HARD-01 PASS**, **PV-1302-ARM-E PASS**, **NET-ENFORCE-01 PASS**,
**PV-1301-OPENROUTER-ZDR PASS**, **PV-1305-PROVENANCE PASS** (clean-checkout
9/9, tested runtime == commit, 0 blockers). A 12/12 AC matrix would still not
authorize `v1.0.0`; that tag/release needs explicit owner approval. rc.4 made no
new paid cloud calls and no GPU/hardware purchases; rc.3 live A–D/F evidence is
retained as history.

**Post-release maintenance on `main` (after tag `v1.0.0-rc.4`):** the
secret-scan classifier now treats 64-hex values as `integrity_hash` only when
the same JSON line is a `sha256`/`keys_sha256`/`digest`/`fingerprint` field
(unit-tested; no exemption under other fields). The provenance-inclusive final
scan is **PASS: 190 findings, 0 real/suspected** (61 placeholder, 86 synthetic
corpus value, 34 test fixture, 5 documentation example, 4 SHA-256 integrity
hashes). This is a scanner/evidence/docs update only; the release tag and tested
runtime commit are unchanged.

### Added

* **RAG-HARD-01 evidence grounding and abstention gate (PV-1303).** New frozen
  held-out set of 235 queries (177 answerable, 58 unanswerable) plus a separate
  expanded 58-question unanswerable set, with BGE-M3 primary. Transaction
  Recall@10 1.000000, document Recall@10 0.994350, transaction precision
  0.988701, document precision 0.985876, unanswerable detection 1.000000, false
  abstention 0.000000, false citations 0, cross-profile violations 0, financial
  oracle 1.000000 (120/120); old nine unanswerables 9/9 and expanded 58/58
  detected; MiniLM/hashing identical final decisions. Deterministic citation
  gate in `pvcfo/rag/gate.py`, shared by harness and runtime; API route
  `POST /v1/rag/answer`. Evidence: `evidence/v1.0.0-rc.4/rag-hard/` and
  `metrics/rag_hard_gate.json`; documentation: [docs/rag-hard-gate.md](docs/rag-hard-gate.md).
  Documented limitations: held-out authoring bias, one German document-recall
  miss, and three `FX Transfer` extra-citation queries.
* **Arm E full repeat matrix (PV-1302).** Three complete 120-task held-out
  repeats with 120/120 E and 120/120 F records each; combined utility 0.867361
  (95% CI 0.854167–0.879861), validity 0.469444, failures 0, outbound leakage 0,
  response leakage 192, p50/p95 50.99/109.38 s, 2.4332 tok/s pooled.
  Repeat 1 utility 0.89375, repeats 2/3 0.854167. The 7B dev pilot is a
  post-selection reference (12 attempted, 9 complete, 3
  `PROPOSAL_JSON_PARSE_ERROR`, utility 0.666667, p50 51.29 s, RSS 4907 MB);
  3B remains selected. Evidence: `evidence/v1.0.0-rc.4/arm-e/`.
* **Security hardening (PV-1202).** ST-01–ST-16 16/16 PASS; `N8N_OWNER_PASSWORD`
  rotated (fingerprints only); obsolete old-salt `.env` backup validated and
  removed; secret scan 190 findings with 0 real/suspected (`.env`/`.git-token`
  ignored); network enforcement PASS (egress 107/107, redirect 16/16, isolated
  netns 8/8) with no host firewall change. Evidence:
  `evidence/v1.0.0-rc.4/security/`.
* **CI and governance.** GitHub Actions installs tesseract for the unit job and
  adds `security-controls` and `rag-gate` jobs; GitHub Issues #1–#10 and
  milestones track the workstreams, with issue #10 as the rc.4 tracking issue;
  `main` branch protection is to be enabled after final CI green.
* **rc.4 benchmark rerun.** Mock/replay suite at
  `benchmarks/results/20261225T062806Z` (A–F utility 1.0) with no new paid
  cloud call; evidence under `evidence/v1.0.0-rc.4/benchmark/`.
* **rc.4 public demo (AC-11 PASS).** New isolated-demo screenshots
  (`docs/screenshots/rc4/`, 22 PNGs) and local/public desktop+mobile acceptance;
  public acceptance used an ephemeral Cloudflare quick tunnel with 22
  screenshots, anonymous denial, session/CSRF isolation, demo guards,
  allowed/blocked payload inspection, decision trace and benchmark/evidence
  checks, all labelled mock/replay. Evidence:
  `evidence/v1.0.0-rc.4/{screenshots,public-demo,e2e}/`. The URL is ephemeral
  and not a durable deployment; rc.3 media is historical.
* **rc.4 60-second video (AC-12 PASS).** 60.000 s, 1920×1080, H.264/AAC
  48 kHz stereo, 30 fps, embedded English `mov_text` plus SRT/WebVTT, poster and
  source script; public-review HTTP 200/206 and mobile 390×844 playback verified.
  The review page was an ephemeral Cloudflare quick tunnel (URL not retained as
  a permanent link); no YouTube upload was made and the durable deliverable is
  the GitHub-hosted MP4. Evidence:
  `evidence/v1.0.0-rc.4/video/`. Owner visual/real-device review and Social
  Preview upload remain pending.

### Changed

* Version metadata/release labels: `pyproject.toml` and `pvcfo/__init__.py`
  report `1.0.0rc4`; rc.4 evidence labels use `v1.0.0-rc.4`. The rc.4 local/demo
  images still need a final rebuild from the rc.4 commit (see provenance).
* Documentation updated for rc.4 while preserving rc.3/rc.2/rc.1 history:
  [README.md](README.md), [docs/testing.md](docs/testing.md),
  [docs/traceability.md](docs/traceability.md),
  [docs/known-limitations.md](docs/known-limitations.md),
  [docs/architecture.md](docs/architecture.md),
  [docs/operations.md](docs/operations.md),
  [docs/deployment.md](docs/deployment.md),
  [docs/benchmark.md](docs/benchmark.md),
  [docs/risk-evaluation.md](docs/risk-evaluation.md),
  [docs/runbook.md](docs/runbook.md), the wiki pages, ADR status notes, and new
  ADR-010 (RAG-HARD-01 gate) and ADR-011 (OpenRouter project-key guardrail
  scope).
* **OpenRouter scope clarified and re-verified (2026-12-25).** The owner reports
  a dedicated **PrivateVault-CFO-Privacy** Guardrail Policy in the existing
  Default Workspace (not a workspace-wide default) with global account privacy
  unchanged and exclusive key use. The app request config passes; the target
  inference key's effective `data_policy.zdr_required` is **true for all five
  groups** (API-verified 2026-12-25T08:49Z); paid and free training are
  disabled; `/api/v1/models/user` returns exactly `openai/gpt-4.1-mini` and
  `openai/gpt-4.1-nano` with canonical slugs matching the public catalog and
  Azure routes available; the gateway key hash matches the target/dashboard
  label. PV-1301 is **PASS**: the signed owner attestation (2026-12-25T09:30:17.963Z; fingerprint `sha256:4e9022c98c4150c1`) was verified read-only; all 18 mandatory checks pass or are owner-attested; the rc.3 usage residual USD 0.01252510 is reviewed and accepted as documented unresolved. No account-wide ZDR claim is
  made. See `docs/pv-1301-owner-confirmation.md`,
  `docs/openrouter-usage-residual.md`, `openrouter_models.json` and
  `docs/release-readiness-report.md`.
* **Evidence/status separation.** rc.4 evidence is stored separately from
  preserved rc.3; the latest acceptance matrix is regenerated as final
  evidence lands. Host firewall remains optional and unapplied; no host change
  was performed.

* **PV-1301 closed (2026-12-25).** The owner supplied the signed sanitized
  attestation (`openrouter_privacy_owner_evidence.json`, `attested_by=SergeyGer`,
  `attested_at=2026-12-25T09:30:17.963Z`, fingerprint
  `sha256:4e9022c98c4150c1`). Final read-only verification:
  `verdict=ready_for_closure`, `owner_attested_ready`, 18/18 mandatory checks
  pass or owner-attested, 0 conflicts, exit 0; models/Azure PASS. Owner
  decisions: account and key exclusive to PrivateVault CFO; residual
  USD 0.01252510 accepted as documented unresolved; ZDR policy applies to the
  dedicated project key; no Management Key. The gate flips to **PASS**; all five
  mandatory gates are PASS and `release_ready_for_owner_approval=true`.
  Issue #6 closed. See `docs/release-readiness-report.md`,
  `docs/pv-1301-owner-confirmation.md`, `docs/openrouter-zdr-owner-actions.md`.

### Release finalization (2026-12-25, after PV-1301 closure; owner-approved stage, $0)

* Security final review of the four requested CodeQL categories: production
  detector ReDoS fixed (bounded canary regex + manual account-label helper) and
  DEV-ONLY mock password log removed, both with regression tests; rc.4 video
  review server hardened to a constant 10-file allowlist (traversal returns
  404); dev static-check output redacts provider-token-shaped values; rc.3
  historical range-server copy intentionally unchanged and not running. Other
  pre-existing CodeQL alerts outside the four categories are documented, not
  auto-dismissed. See `docs/security-final-review.md`.
* Read-only VPS network exposure review: UFW active (pre-existing; only SSH 22
  allowed); app/DB/demo/LLM/UI ports loopback-only; Docker published ports
  loopback-only; internal networks internal=true; external-IP probes closed;
  only ephemeral demo and video review tunnels are public. Demo has no
  OpenRouter key, provider mock, demo mode and synthetic data only. No firewall
  or host changes. See `evidence/v1.0.0-rc.4/security/final_review.json`.
* OpenRouter public-evidence audit: no full key public; unsigned draft/template
  removed from current tree; masked label/workspace UUID removed from narrative
  docs, residual and tests; binding identifiers remain only in signed/verifier
  evidence; v2 hash-commitment proposal in
  `docs/openrouter-public-evidence-sanitization.md` (owner re-sign required).
* Release Notes v1.0.0 **draft** in `docs/release-notes-v1.0.0.md` (not
  released); GitHub About topics set (20); README/wiki/release report/Issue #8
  aligned; no `v1.0.0` tag/release.
* Visual final set: captions 9 and 14 extended for reading time; MP4 re-muxed
  (60.000 s, embedded `mov_text`), public review re-accepted 2026-12-25T12:02Z;
  direct links and 1280×640 Social Preview in `docs/visual-acceptance.md`.
* Fresh finalization provenance **PASS** on `b6a1df9` (PR #16): tested ==
  committed, worktree clean, clean-checkout 9/9 suites (0 skipped), 1,362 tested
  files matched/0 modified, images PASS (11 images, 14 containers), models
  PASS, rc.3 A–D/F PASS (1,133 checks; detectors ReDoS hardening is an
  explicitly reviewed change with recorded reason), 0 blockers; rc.4 tag
  provenance archived under `provenance-tag-v1.0.0-rc.4/`. Final evidence commit
  adds provenance/report/evidence only.
* CodeQL final state: no open alert in the four reviewed rc.4 categories; 12
  pre-existing alerts remain (bootstrap-n8n/synthetic storage, rc.3 historical
  range-server, egress-probe TLS); alerts 2/22/23 dismissed as reviewed false
  positives. Network exposure reviewed read-only (UFW active, only SSH 22
  public; app/DB/demo/LLM/UI loopback-only; demo no key/mock/synthetic).
* **GO/NO-GO:** GO recommendation for owner approval (conditional on visual/
  real-device acceptance); NO-GO for creating the `v1.0.0` tag/GitHub Release
  before explicit owner approval. `v1.0.0` remains unauthorized; rc.4 tag
  `aa55b3a` unchanged.

### Pending (owner decision)

* Owner visual/real-device acceptance of the rc.4 demo, screenshots and video,
  and Social Preview approval/upload; links in `docs/visual-acceptance.md`. The
  public demo and review links are ephemeral Quick Tunnels; durable artifacts are
  GitHub-hosted.
* Explicit owner approval for any `v1.0.0` tag/release, and owner approval for
  any optional host firewall change. A fresh provenance run on the final commit
  is required before a `v1.0.0` tag (the current PV-1305 report covers
  `816a6e6`/tag `aa55b3a`; PV-1301 verification tooling/evidence, the release
  report and visual acceptance links are post-tag changes). `v1.0.0` is not
  authorized.

## [v1.0.0-rc.3] — 2026-12-24 (release candidate, not final)

Release commit `f85f943` (tag `v1.0.0-rc.3`), public repository
<https://github.com/SergeyGer/PrivateVault-CFO>. Evidence was generated from the
same worktree before the commit (base `86a74f7`, dirty=true); the commit adds the
evidence and docs. Acceptance matrix: **12 PASS, 0 FAIL, 0 BLOCKED, 0 NOT RUN**;
`v1.0.0` is not authorized (OpenRouter account/ZDR verification FAIL/BLOCKED;
Arm E repeats 1/3 and 7B dev pilot not completed).

rc.3 preserves the rc.2 baseline and adds executed ingestion, traceability and
fault-injection acceptance, the frozen high-risk disclosure gate, three live
benchmark repeats, extended OCR-aware retrieval v2, a dev-only Arm E pilot, real
isolated-demo screenshots and security remediation (salt rotation, secret scan,
account-number detector). It is **not** `v1.0.0`: the 60-second video (AC-12)
remains NOT RUN, the full Arm E repetitions are incomplete, and OpenRouter
account/ZDR verification is still FAIL/BLOCKED. The latest generated acceptance
matrix records 11 PASS, 0 FAIL/BLOCKED and no NOT RUN/FAIL/BLOCKED; AC-10's PASS is
explicitly independent of the Arm E performance run.

### Added

* **Acceptance evidence (PV-1201).** Full ingestion acceptance over 859 frozen
  statements/CSV-equivalents (859/859 accepted, 100% reconciled in original
  currency, 23/23 scanned via OCR, 0 duplicate postings under reimport/overlap
  and four concurrent workers, 8,636/8,636 ledger transactions matched);
  decision-trace acceptance (60 displayed decisions, 30 valid all traced, 43
  invalid proposals attempted/0 accepted, audit chains valid); fault-injection
  acceptance (10/10 cases, 126/126 policy-relaxation checks,
  `policy_relaxed=false`). Scripts and evidence under
  `evidence/v1.0.0-rc.3/acceptance/` and `metrics/`.
* **Disclosure-risk gate (PV-1203).** `pvcfo/privacy/risk.py` with frozen
  `pv-risk-v1` thresholds (config SHA-256 `ce397c05…`, frozen
  2026-12-24T12:46:10Z), compiler hook, gateway deny-before-budget and audit
  events. Held-out 16/16 high-risk combinations denied (4/4 each class), 17/17
  ordinary allowed, 0 false denials, audit valid, `policy_relaxed=false`;
  known-anchor approved mean error 3.0087 pp (baseline 3.7589 pp), linkability
  top-1 0.3333 after gate (baseline 0.4348, before gate 0.5217), concurrency
  10 → 5 allowed/5 denied with 0 overspend, restart preserved budget, mock arm D
  utility 1.0 before/after. Documented in
  [docs/risk-evaluation.md](docs/risk-evaluation.md); **a policy heuristic, not
  an anonymity or differential-privacy proof**.
* **Live benchmark repeats (PV-1205).** Three complete repeats (canonical
  `live-20261223T085808Z` plus `live-20261224T121508Z` and
  `live-20261224T124629Z`) for A–D/F; AC-09 PASS in all three (D 1.0 vs A
  0.9896/0.9917/0.9896; ratios 1.010527/1.008403/1.010527, mean 1.009819). F
  deterministic content stable. Documented spend **$4.15282928 of $5.00**;
  account usage $4.16545738; unexplained residual **$0.01252510**; no
  unapproved live attempts. Arm B repeat 2 is a `masked-string-v2` prompt
  variant; as-run leakage and the current-detector rescan are both reported.
  Evidence: `evidence/v1.0.0-rc.3/benchmark-repeats/` and
  [docs/benchmark-live-repeats.md](docs/benchmark-live-repeats.md).
* **Extended retrieval v2 (PV-1205).** Frozen 180-question set (120 unchanged
  base + 60: 16 multilingual, 16 paraphrase, 14 receipt, 5 scanned-statement, 9
  unanswerable); all 203 documents/448 chunks seeded including 5 scans and 14
  receipts, 0 skipped. Best bge-m3 transaction/document Recall@10
  0.9883/0.9942 and citation precision 0.8407/0.8417; MiniLM and hashing lower;
  unanswerable 0/9 abstention and 9/9 false citation for all providers; base 120
  questions remain 1.0/1.0/1.0. Evidence:
  `evidence/v1.0.0-rc.3/retrieval/`, `metrics/retrieval_extended.json`; see
  [docs/retrieval-extended.md](docs/retrieval-extended.md).
* **Arm E dev pilot (PV-1204).** 12-task dev pilot selected
  `qwen2.5:3b-instruct-q4_K_M` (utility 0.9167, validity 0.667, p50 73.0 s,
  1.89 tok/s) over `qwen3:4b-instruct-2507` (utility 0.6875, validity 0.0, p50
  125.7 s); 7B dev pilot not completed. Full 120-task held-out run started but
  has 1/3 repeats complete at this snapshot (repeat 1: 1/120 E records,
  120/120 F). No full-run local-LLM utility is claimed.
* **Reasoning benchmark (PV-1206).** Frozen 40-task synthetic benchmark
  (20 dev/20 held-out, seven families), local-only; separate research benchmark
  with no results yet. Marked NOT RUN in [docs/reasoning.md](docs/reasoning.md).
* **Demo/media (PV-1207).** 22 real isolated-demo screenshots under
  `docs/screenshots/rc3/` and local desktop/mobile acceptance evidence; public
  desktop/mobile acceptance passed through an ephemeral Cloudflare quick tunnel
  (`evidence/v1.0.0-rc.3/public-demo/acceptance.json`: 15/15 checks, 22
  screenshots, 14 curl checks). The tunnel is not a durable deployment and all
  visitors share one synthetic workspace. Social-preview artwork under
  `docs/social-preview/`. The dedicated synthetic demo login is documented in
  [docs/demo.md](docs/demo.md). A 60-second video is not produced (AC-12 PASS).
* **ADRs.** ADR-008 (high-risk disclosure gate and threshold freeze) and
  ADR-009 (extended retrieval query set v2 and OCR coverage).

### Changed

* Version metadata/release labels: `pyproject.toml` and `pvcfo/__init__.py` now
  report `1.0.0rc3`; benchmark/security evidence labels use `v1.0.0-rc.3`. The
  main API container was still running an rc.2 image at this snapshot (rebuild
  pending); the default provider remains mock/replay with cloud disabled.
* Documentation snapshot moved to rc.3 while preserving rc.1/rc.2 history and
  evidence references. Added [docs/benchmark-live-repeats.md](docs/benchmark-live-repeats.md),
  [docs/retrieval-extended.md](docs/retrieval-extended.md),
  [docs/risk-evaluation.md](docs/risk-evaluation.md),
  [docs/reasoning.md](docs/reasoning.md), rc.3 screenshot docs and wiki drafts.
* Security evidence refreshed: ST-01–ST-16 16/16 PASS, active egress 107/107,
  redirect 16/16, isolated firewall netns 8/8. The host firewall remains
  **not applied**.

### Fixed

* **Standalone account-number detection.** The 8–9 digit detector now rejects
  ratio numerators/denominators and bare JSON number literals while retaining
  labelled/string account numbers; frozen-corpus bare and labelled recall
  45/45, masking 45/45, 41 adversarial fixtures exact, non-PII false positives
  0/21. This also explains the as-run repeat-2 `ACCOUNT_NUMBER` false positives
  that the current-detector rescan reports as zero.
* **Masking-salt remediation.** Production `MASKING_SALT` rotated
  (fingerprint `033db5b2b7c5d3d8` → `50205bab5ed7b0dd`); services recreated
  (Compose restart retains old env), live tokens differ 4/4, default workspace
  101 docs/210 chunks remasked, Qdrant 1,165 points verified, audit chain
  403→405 valid, 4/4 IBAN identifier hashes updated. Old-salt backup remains
  under the ignored mode-0600 path.
* **Secret scan remediation.** Final scan classified 126 findings as
  placeholders/tests/synthetic and 0 real/suspected; `.env`/`.git-token` are
  ignored, untracked and absent from history. One active `N8N_OWNER_PASSWORD`
  was found in an ignored rc.2 stdout log, redacted and not in git; the owner
  should rotate it.

### Evidence

* `evidence/v1.0.0-rc.3/acceptance/` and
  `metrics/{ingestion,decision_trace,fault_injection}_acceptance.json`.
* `evidence/v1.0.0-rc.3/risk/` and `metrics/reidentification.json`.
* `evidence/v1.0.0-rc.3/benchmark-repeats/` and `metrics/benchmark_repeats.json`.
* `evidence/v1.0.0-rc.3/retrieval/` and `metrics/retrieval_extended.json`.
* `evidence/v1.0.0-rc.3/security/` (controls, salt rotation, secret scan,
  egress, OpenRouter privacy) and `metrics/pii_detector_recall.json`.
* `evidence/v1.0.0-rc.3/screenshots/`, `public-demo/` (acceptance, 22
  screenshots, 14 curl checks), `docs/screenshots/rc3/`; `docs/social-preview/`
  with manifest/checksums under `evidence/v1.0.0-rc.3/social-preview/`.
* `benchmarks/results/arm-e-20261224T130500Z/` (dev pilot and partial full run);
  `evidence/v1.0.0-rc.3/reasoning/` (frozen only).

### Known gaps

* **Arm E:** full 120-task run incomplete (1/3 repeats); 7B dev pilot not
  completed; no local-LLM full-run utility claim. The latest matrix records
  AC-10 PASS on the independent risk gate, not on Arm E.
* **OpenRouter account/ZDR:** management key absent; observed
  `zdr_required=false` and `free_model_training_disabled=false`; no ZDR-only
  claim. Owner actions are listed in [docs/security-testing.md](docs/security-testing.md).
* **AC-12 / public deployment:** the 60-second video is not produced. AC-11
  public acceptance passed through an ephemeral quick tunnel; there is no
  durable public deployment, per-visitor isolation or per-session reset.
* **Retrieval quality:** extended/hard query citation precision <0.90 and
  unanswerable abstention 0/9 for all providers.
* **Reasoning benchmark:** frozen/config only, no results (NOT RUN).
* **Host firewall:** not applied; docs/evidence must not imply otherwise.
* **Owner hygiene:** rotate `N8N_OWNER_PASSWORD`; old-salt backup remains.
* **Release:** no `v1.0.0`; rc.3 final suite aggregate/strict verify-release
  pending; NFR-02/NFR-03 unmeasured; the main API image rebuild is pending.

## [v1.0.0-rc.2] — 2026-12-23 (release candidate, not final)

Remediation release candidate. It preserves the rc.1 baseline and adds a live
OpenRouter path, a live privacy–utility benchmark, active egress verification
and a real local ONNX embedding path. The default hybrid provider is still
deterministic **mock/replay**; cloud is disabled unless explicitly enabled.
`v1.0.0` is not released: the real local-LLM arm (AC-10) and the public
demo/video deliverables (AC-11/AC-12) remain open.

### Added

* **OpenRouter provider (PV-1103).** Provider-independent adapter with
  mock/replay as default and OpenRouter as the hybrid default; DeepSeek direct
  preserved. Explicit model allowlists (`openai/gpt-4.1-mini`,
  `openai/gpt-4.1-nano` in the reference configuration) and provider allowlist
  (`azure`); ZDR, `data_collection=deny`, `allow_fallbacks=false`,
  `require_parameters=true`; no models fallback; native strict JSON-schema
  outputs, local validation, timeout/retry/circuit; key injected only into
  `privacy-gateway`; audit of actual provider/model, model configuration, usage,
  cost, latency and request/response digests. OpenRouter account/guardrail must
  be ZDR-only with Safety Retention excluded.
* **Live six-intent smoke.** Synthetic P10 strict-hybrid run through OpenRouter
  → `openai/gpt-4.1-mini` (Azure): 6/6 validated. Evidence:
  `evidence/v1.0.0-rc.2/live-smoke/`.
* **Live privacy–utility benchmark (PV-1105).** Separate 120-task A–F run using
  OpenRouter `openai/gpt-4.1-nano` (Azure/ZDR) and an attempted local Ollama
  arm; frozen configuration, budget, ledger and report under
  `benchmarks/results/live-20261223T085808Z/` and
  `evidence/v1.0.0-rc.2/benchmark-live/`.
* **Local AI / RAG (PV-1104).** `fastembed` ONNX path with
  `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (384-d) and
  retained hashing fallback; retrieval evaluation for transactions and
  documents (120 questions each); Ollama embed provider code/tests retained;
  Ollama 0.40.25 plus models measured on the CPU-only VPS.
* **Deterministic routing and forecast reporting (PV-1106).** Local-first
  routing (`sql`, `engine`, `local_rag`, `cloud` only for
  `liquidity_forecast`/`goal_feasibility`/`portfolio_scenario` under explicit
  hybrid+consent); routes exposed in preview/run/audit; `GET
  /v1/advisor/routing` and `POST /v1/advisor/route`; forecast report by
  currency/horizon/profile/scenario with EUR-cent MAE.
* **OCR/classification metrics (PV-1101).** Scanned-statement OCR accuracy
  report (23 statements, 306 rows) and P09/P10 classification report.
* **Active egress and market proxy (PV-1102).** Active egress matrix from the
  six private services, source restriction, redirect denial, market ECB refresh
  through the proxy, isolated nftables namespace test; ST-09 now runs the active
  matrix. 107/107 checks pass; host firewall remains unapplied.
* **Acceptance/evidence tooling.** Acceptance matrix generator, evidence
  integrity checker (`scripts/check_evidence_integrity.py`) and live
  benchmark/retrieval/metrics scripts.
* **ADRs.** ADR-006 (OpenRouter/key isolation/ZDR) and ADR-007 (VPS local
  runtime: fastembed, Ollama measurements, optional ASUS NUC).

### Changed

* Hybrid profile defaults to OpenRouter; egress allowlist includes
  `openrouter.ai` and `www.ecb.europa.eu`; API market refresh uses
  `PVC_FO_MARKET_PROXY_URL`. Egress source restriction allows only the gateway
  and API.
* The security lab ST-09 control invokes `--active` with a 360 s timeout, and
  its evidence/status is `evidence/v1.0.0-rc.2/security/` (16/16, active).
* Documentation release status moved to `v1.0.0-rc.2`; mock/replay and live
  results are kept explicitly separate. `docs/benchmark-live.md` now records
  final arm/AC results.
* Forecast reporting now states MAE in base-currency minor units (EUR cents)
  and separates statistical from deterministic scenario oracles.

### Fixed

* **ST-04 test isolation:** httpx 0.29 keeps both domain- and host-scoped
  cookies; the security lab now clears the cookie jar before installing a
  cross-workspace session so the control cannot accidentally send the valid
  default session. This is a test-harness fix, not an auth change.
* Security-lab ST-09 and the egress verifier now exercise active probes rather
  than only Docker metadata/read-only allow/deny checks.
* Forecast `mae_unit`/coverage definitions and benchmark live/mock separation
  were clarified in reports and docs.

### Evidence

* `evidence/v1.0.0-rc.2/live-smoke/`: 6/6 `RESPONSE_VALIDATED`, provider cost
  **$0.02168**. Production 5-distinct-DTO/24h budget unchanged (first pass five
  intents, sixth denied with `DISCLOSURE_BUDGET_EXCEEDED`; test disclosure rows
  cleared and sixth rerun).
* `evidence/v1.0.0-rc.2/benchmark-live/`: A 120/120 utility **0.9896**
  (95% CI 0.9792–0.9979), B 120/120 **0.9854**, C/D/F 120/120 **1.0**; A
  leakage 2,820, B/C/D/F 0 (E not measured); invalid proposals A 5, B 7, C/D/F 0; E **0/120**
  blocked (local-model availability probe timed out; a prior E attempt is
  preserved); spend **$1.400420 of $5.00**. **AC-09 PASS**
  (ratio 1.0105); **AC-10 BLOCKED**. No rc.1 mock/replay result is reused as
  live.
* `evidence/v1.0.0-rc.2/security/`: 16/16 controls; ST-09 active **107/107**.
* `evidence/v1.0.0-rc.2/retrieval/`: fastembed multilingual MiniLM and hashing
  baseline each Recall@10 1.0 / citation precision 1.0 for 120 transaction and
  120 document questions; 0 cross-profile violations; text statements/CSV only.
* `evidence/v1.0.0-rc.2/metrics/`: OCR 23 scanned statements/306 rows, 0
  failures (held-out monetary 158/158); classification n=1,933, accuracy and
  macro-F1 1.0; routing 144/144; forecast baseline MAE 70,984 EUR cents, WAPE
  0.3177, coverage 0.8011, scenario oracle 5/5.
* rc.1 evidence remains under `evidence/v1.0.0-rc.1/`. rc.2 suite bundles and
  aggregate are still being finalized; the latest generated acceptance matrix
  includes the live benchmark/active-egress evidence and may be regenerated
  after final suites.

### Known gaps

* **Arm E / AC-10:** real local LLM did not complete any of 120 tasks; the
  local-model availability probe timed out and a prior E attempt is preserved.
  Ollama CPU inference is pathologically slow on the reference VPS. The
  pre-existing AC-10 high-risk threshold freeze/held-out denial gate is also
  still missing.
* **Host firewall:** not applied; active egress passes, but the host firewall
  remains a residual limitation.
* **AC-11 / AC-12:** public demo, 60-second video, social artwork and rc.2
  real-stack screenshots are not produced. No public deployment or demo
  acceptance. rc.1 dev-mock screenshots are not evidence.
* **Coverage gaps:** scanned/receipt document retrieval not seeded; receipt OCR
  accuracy not measured; non-EUR forecast accuracy and statistical by-scenario
  accuracy `NOT_RUN`; DeepSeek direct not run live.
* **Release/ops:** rc.2 final suite aggregate/strict verify-release pending;
  NFR-02 performance and NFR-03 coverage unmeasured; backups/restore/rotation
  still untested operationally. Python package metadata still reports
  `1.0.0rc1` while the release label is `v1.0.0-rc.2` (version bump pending).
* **Security hygiene:** `MASKING_SALT` was transiently visible in one tool
  output during this cycle (not in evidence); rotate before public release.

## [v1.0.0-rc.1] — 2026-12-22 (release candidate, not final)

The first implementation baseline of PrivateVault CFO. It is a synthetic-data
local-first demonstrator of reconciled personal finance, deterministic
analytics, local RAG and a consent-gated, typed hybrid AI path. It is **not**
a certified banking system, regulated adviser or anonymity guarantee.

### Added

* **Architecture and safety baseline.** Local-only default; separate
  `masking-api`, `api` and `privacy-gateway` services; internal Docker
  networks; localhost port relay; optional hybrid `egress-proxy`; mock
  provider by default; synthetic/demo badges. Compose profiles/overrides for
  local, hybrid, demo and test plus a Makefile.
* **Document intelligence and ledger.** Content-addressed uploads;
  MIME-by-magic validation; 20 MB/100-page limits; encrypted/malicious PDF
  rejection; text PDF and Tesseract OCR; German/English statement templates
  (including a credit-card liability template); receipt linkage; CSV mapping;
  review/correction with provenance; reconciliation; duplicate/overlap
  handling; integer-minor-unit double-entry postings; clearing/opening
  accounts; FX with direction/rounding/staleness (no 1:1 fallback); balance
  checkpoints; multi-currency reporting; holdings/prices.
* **Deterministic engine.** Cash-flow forecasts (1/3/6/12 months, baseline
  plus optional ETS), rolling-origin backtests, Scenario Lab shocks, STRESS
  and optional seeded Monte Carlo, recurring/anomaly detection, portfolio
  allocation/FX exposure/concentration, goals and golden oracles.
* **Local RAG.** Offline deterministic hashing embeddings (384 dims, optional
  Ollama/fastembed), masked-only Qdrant index, deterministic point ids,
  transactional outbox with retries, rebuild/verify manifests, workspace
  filters, evidence deduplication, rule-based classification and optional
  local LLM classification.
* **Financial Privacy Gateway.** Separate service and DB; compiled typed DTOs
  with schema/policy allowlists, coarsening and rare-bucket suppression;
  signed short-lived consent; fail-closed validation; disclosure budgets
  (5 distinct DTOs and 30 requests per 24 h); provider allowlist; mock and
  DeepSeek adapters with timeout/retry/circuit breaker; denial/degrade
  fallback; local deterministic proposal validation; exact local capture with
  24 h TTL and redacted headers.
* **Audit and operations.** Hash-chained local and gateway audit events,
  optional signed checkpoint helpers, evidence capture, password/session/CSRF
  auth, CSP/security headers, credential rotation guidance, backup/restore and
  index-rebuild procedures, egress-proxy topology, host nftables template and
  optional verifier, n8n workflow exports and bootstrap/smoke scripts.
* **UI.** React 19/TypeScript/Vite UI with Overview, Documents, Advisor,
  Scenario Lab, Privacy Inspector, Benchmark & Security Lab and Audit Trail
  screens plus login; local assets only; synthetic/replay labeling; desktop
  and mobile screenshots in `docs/screenshots/` (captured from the UI **dev
  mock**, not evidence).
* **Synthetic corpus v1 (FR-18).** 10 profiles, 8,636 transactions across
  EUR/USD/GBP/CHF, 925 documents, 144 advisory tasks, 168 retrieval questions
  and 218 adversarial cases; deterministic generator and frozen manifest;
  CC0-1.0 data.
* **Benchmark and security lab.** A–F arms over frozen tasks, leakage/canary
  accounting, disclosure-budget probe, ST-11 reconstruction baseline,
  forecast rolling-origin report, retrieval evaluator, ST-01–ST-16
  controls (mostly in-process; ST-09 uses the read-only Docker/proxy verifier);
  CLI scripts, API routes and a Makefile benchmark target.
* **Tooling and documentation.** CI workflow, static schema/policy/secret/
  workflow checks, release evidence runner, architecture/data-model/ADRs,
  threat model, privacy/DPIA-style template, traceability, testing, deployment,
  runbook, ingestion/gateway/RAG/corpus notes, this changelog and support
  files. Synthetic corpus and CI use no real financial data or secrets.

### Recorded in this release-candidate snapshot

* Unit smoke run: 440 tests, 0 failures/skips (`evidence/smoke/unit/junit.xml`);
  static checks passed (`evidence/smoke/static/`).
* Security controls: **16 PASS, 0 FAIL, 0 NOT_RUN, 0 BLOCKED**. ST-09 used the
  read-only Docker/proxy verifier against the live stack; active direct-egress
  probes and host firewall were not applied.
* Benchmark: frozen mock/replay run over 120 test tasks; live status BLOCKED;
  transaction retrieval ran against Qdrant (see `benchmarks/results/latest.json`
  for current figures, which changed across runs); forecast
  baseline retained because ETS did not improve MAE; mock utility ceiling
  explicitly reported.
* Screenshots: 19 desktop/mobile stills from the dev mock (not benchmark,
  security or browser-E2E evidence).

### Not run / blocked / known issues

* Live DeepSeek API call, provider terms review, live capture/model/pricing
  evidence; optional second cloud provider. Label remains `mock/replay`.
* Real local Ollama/fastembed embeddings or local LLM classification; real
  local vision model.
* Active direct-egress probes (direct IP/DNS/IPv6/redirects) and host nftables
  application. The read-only ST-09 topology/proxy check passed; host
  networking, DNS/IPv6/redirect gaps remain documented residual risks.
* Playwright E2E acceptance NOT RUN: specs now exist, but the latest attempt
  failed; no passing mobile/keyboard E2E evidence. Public demo (AC-11), public
  deployment, per-session demo reset and seeded allowed/blocked evidence remain
  pending.
* AC-02 OCR field-accuracy report, AC-03 classification Macro-F1 report,
  recurring/anomaly evaluation report, NFR-02 performance measurements, NFR-03
  coverage report, backups/restore, key-rotation and end-to-end index rebuild
  verification.
* 60-second video (AC-12) and social-preview artwork; repository URL still
  unverified.
* No Alembic migrations (schema via `create_all`); no supported delete/export
  or automated retention purge; local DB/uploads/captures not
  application-encrypted; no automated/encrypted backups; captures/logs/audit
  retention targets not automated.
* Images n8n/Qdrant are tag-pinned but not digest-pinned; no SBOM/SCA/image
  scan or complete Python lockfile; PyMuPDF is AGPL/commercial and needs review
  before redistribution;
  n8n's Sustainable Use License applies to n8n.
* No formal anonymity/differential-privacy/GDPR certification, penetration test
  or host-security claim. Container isolation is not host security.

### Security summary

No previous release exists, so there are no upgrade notes. Operators must
rotate every placeholder secret, keep the default local-only profile, and not
expose port-relay services beyond localhost. Treat the release candidate as a
demonstrator of controls with synthetic data; see
[docs/known-limitations.md](docs/known-limitations.md) and
[docs/threat-model.md](docs/threat-model.md).

### Changed

* Nothing prior to this baseline. Future changes will be recorded here with
  evidence and migration/rollback notes.
