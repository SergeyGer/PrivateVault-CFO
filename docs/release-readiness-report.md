# Release Readiness Report — PrivateVault CFO v1.0.0

**Date:** 2026-12-25 · **Prepared by:** development agent ·
**Decision authority:** owner (Sergey Ger) · **Status: stable v1.0.0 RELEASED.**

## Decision

**RELEASED — `v1.0.0` is tagged and published.** The owner granted **GO** for
stable `v1.0.0` on 2026-12-25 (recorded in
`evidence/v1.0.0/owner-approval.json`). Final state: **12/12 AC PASS**, **5/5
mandatory gates PASS**, `v1_0_0_authorized=true` in the v1.0.0 acceptance
matrix, fresh provenance **PASS**, 7/7 required CI checks, and clean-checkout
9/9. GitHub Release:
<https://github.com/SergeyGer/PrivateVault-CFO/releases/tag/v1.0.0>.
Tag `v1.0.0` points to the final evidence commit; the tested runtime commit is
`a7d2327c332b74cafd9e8b493129b05cc5c31d35` (application runtime files are
identical in the tag commit, which adds fresh provenance, final acceptance,
release notes/report and docs only). `v1.0.0` was published without a
pre-release flag.

`v1.0.0-rc.4` (`aa55b3a`) and `v1.0.0-rc.3` (`f85f943`) tags and their evidence
remain unchanged. No paid calls, GPU rental, purchases, OpenRouter guardrail
changes, Management Key or host firewall changes were made; budget **$0**.

## Release identity

| Item | Value |
| --- | --- |
| Stable release / tag | **`v1.0.0`** — <https://github.com/SergeyGer/PrivateVault-CFO/releases/tag/v1.0.0> (not pre-release) |
| Runtime tested commit | `a7d2327c332b74cafd9e8b493129b05cc5c31d35` — clean-checkout 9/9, 0 skipped, 0 blockers; owner GO + acceptance authorization |
| Stable packaging commit | `e59b75e` — version 1.0.0, security triage fixes/tests, architecture visuals, docs |
| Evidence baseline commit | `8cb649f` — v1.0.0 evidence directory (symlinked rc.4 baseline + fresh acceptance) |
| Release candidate commits | `e59b75e` (PR #19), `8cb649f` (PR #20), `a7d2327` (PR #21) |
| Final provenance/evidence/tag commit | the `v1.0.0` tag commit — adds fresh `evidence/v1.0.0/provenance`, final `acceptance`, release notes/report and docs only; application runtime identical to `a7d2327` |
| rc.4 tag (unchanged) | `v1.0.0-rc.4` → `aa55b3a` (tested runtime `816a6e6`) |
| rc.3 tag (unchanged) | `v1.0.0-rc.3` → `f85f943` |
| Versions | Python `1.0.0`, API `1.0.0`, web `1.0.0`, UI `v1.0.0`; Docker images `org.opencontainers.image.version=1.0.0`; demo API health `1.0.0` |
| CI | 7/7 required checks green on `e59b75e`, `8cb649f`, `a7d2327` and the final evidence/tag commit; `main` protected |
| Release assets | MP4, Social Preview 1280×640, architecture PNG/SVG, n8n screenshots, provenance JSON, acceptance JSON, release notes |
| GitHub About topics | 20 topics set (fintech, personal-finance, financial-analytics, privacy-preserving, privacy-by-design, data-masking, data-governance, ai-governance, artificial-intelligence, llm, rag, local-llm, ollama, qdrant, n8n, ocr, openrouter, financial-forecasting, cybersecurity, self-hosted) |

## Acceptance matrix and gates

* **Acceptance:** **12/12 PASS**, 0 FAIL, 0 BLOCKED, 0 NOT RUN — generated
  2026-12-25T13:52:29Z from `evidence/v1.0.0/` by
  `scripts/acceptance_matrix.py --release v1.0.0 --fallback-release v1.0.0-rc.3`.
  `release_decision`: `v1_0_0_authorized=true`, `owner_approval_required=false`,
  `release_ready_for_owner_approval=true`, `blockers=[]`. Owner GO is recorded
  in `evidence/v1.0.0/owner-approval.json`. Matrix:
  [docs/acceptance-matrix.md](acceptance-matrix.md).
* **Mandatory gates: 5/5 PASS** — RAG-HARD-01, PV-1302-ARM-E,
  PV-1301-OPENROUTER-ZDR, PV-1305-PROVENANCE, NET-ENFORCE-01.
* **Stable evidence layout:** `evidence/v1.0.0/README.md` documents fresh
  v1.0.0 provenance/acceptance, unchanged rc.4 baseline evidence referenced by
  symlinks, and a v1.0.0 wrapper for the owner-accepted video baseline. The
  rc.4 tag's earlier provenance is archived under
  `evidence/v1.0.0-rc.4/provenance-tag-v1.0.0-rc.4/`.

## Fresh provenance (PV-1305) — PASS

Provenance report: `evidence/v1.0.0/provenance/release_provenance.json`.

* `tested_equals_committed=True`, worktree clean, branch `main`.
* Clean-checkout **9/9 suites** (lint, static, web_build, unit, integration,
  security, acceptance, benchmark_tests, rag), **0 skipped**, **0 blockers**;
  tests ran in an isolated clone of the target commit.
* Tested files: **1,363 matched / 0 modified**; tested runtime/package/tests/
  tooling/config categories match the commit.
* Docker: **PASS**, expected version `1.0.0`, 12 images, 14 running project
  containers, no missing core services; local + demo stacks rebuilt/recreated
  on 1.0.0. Models: PASS. Config hashes recorded.
* Preserved rc.3 cloud evidence: **PASS** — 1,133 A–D/F checks, 1,118 identical,
  9 release-label-only, **14 reviewed changes**: six rc.4 RAG/ReDoS changes
  (including the explicitly reviewed detector ReDoS hardening) plus eight
  benchmark/evidence-tooling files explicitly accepted as pinned to the rc.4
  release-label/evidence namespace for historical reproducibility. No v1.0.0
  runtime behavior change.
* CI: 7/7 required checks on finalization commits; production `main` protection
  restored after each merge (PR-only, 7 required checks, strict, linear
  history, no force-push/deletion, admin enforcement, conversation resolution).

## Security final review and triage

* **Four rc.4 CodeQL categories reviewed/fixed** in the finalization stage:
  rc.4 video review server constant 10-file allowlist (path-injection); DEV-ONLY
  mock static startup logs; production detector ReDoS (bounded canary regex +
  manual account-label helper); dev-static output redaction. Details:
  [security final review](security-final-review.md).
* **Final triage of all 12 remaining alerts** ([triage](security-triage-v1.0.0.md),
  [Issue #18](https://github.com/SergeyGer/PrivateVault-CFO/issues/18)):
  * **Fixed in v1.0.0 and closed on rescan:** egress-probe TLS (alert 1 —
    explicit TLS ≥ 1.2, certificate/hostname verification; regression test);
    bootstrap-n8n logging/storage (alerts 13, 7, 8 — static log, owner-only 0600
    files created before content, atomic `.env` replacement; regression tests).
  * **False positives:** alerts 2/22 (SHA-256 equality fingerprint), 23
    (dev-static redaction; no secret passed; regression test); 24 closed
    earlier.
  * **8 open alerts remain, none on release runtime code:** 3–6 rc.3 immutable,
    non-running historical range-server (do not run it); 9–12 synthetic/test
    corpus writers (synthetic CANARY fixtures; no real data; no production
    route). Not auto-dismissed; roadmap #18; no artificial zero target.
* **Network exposure (read-only; no changes):** UFW active (pre-existing),
  default deny, only TCP 22 allowed; only SSH public; all app/DB/demo/LLM/UI/
  cloudflared-control listeners loopback; Docker published ports loopback;
  internal networks; external-IP probes on 8000/28000/28100/5678/6333/11434
  closed. Two ephemeral Quick Tunnels expose only the synthetic demo and public
  video review assets.
* **Demo isolation:** public demo rebuilt at `1.0.0`; no OpenRouter key,
  provider `mock`, `demo_mode=true`, `live_cloud_enabled=false`, anonymous API
  401, synthetic P10 only; local non-demo stack loopback-only. No paid
  OpenRouter access or real financial data is exposed.

## OpenRouter evidence (PV-1301 — PASS preserved)

* 18/18 mandatory checks pass or owner-attested; `ready_for_closure` /
  `owner_attested_ready`; 0 conflicts/unconfirmed; **6 API/gateway-verified**
  (effective `zdr_required` true all five groups; paid/free training disabled;
  exact two-model allowlist with canonical slugs and Azure routes; gateway key
  match; no fallbacks) and **12 owner-attested** (dedicated
  `PrivateVault-CFO-Privacy` guardrail assigned directly to the target key, not
  workspace-wide; Safety Retention/logging/publication/inheritance/key
  exclusivity; exclusive account/key use).
* Guarantee scope is the **dedicated project key only**; **no account-wide ZDR,
  independent-audit or absolute-confidentiality claim**; global account privacy
  unchanged; no Management Key. Residual **USD 0.01252510** accepted by the
  owner as documented unresolved; no extra spend since rc.3.
* Public evidence: no full API key in the public tree/history. Binding
  identifiers (masked label, workspace UUID, fingerprint) remain only in signed
  evidence/verifier/model outputs and aggregates; unsigned drafts/templates were
  removed from the current tree, narrative/residual/tests minimized. V2
  hash-commitment sanitization is deferred to the roadmap (owner re-sign not
  requested now). See [public-evidence audit](openrouter-public-evidence-sanitization.md).

## Stable packaging and architecture

* Version bump to `1.0.0`: `pyproject.toml`, `pvcfo/__init__.py`,
  `apps/web/package*.json`, `apps/web/index.html`, `services/*/Dockerfile`.
  Release images rebuilt; local stack and isolated demo recreated; health
  reports `1.0.0`; demo has no provider key.
* Benchmark/evidence tooling remains pinned to the **rc.4 evidence namespace**
  for historical reproducibility; stable evidence/acceptance handle baseline
  reuse explicitly (README + reviewed provenance changes).
* **Architecture visualization:** end-to-end trust-boundary diagram (SVG +
  2500×1460 PNG) and real local n8n editor screenshots of
  `PVC_Workflow_A_Ingestion` and `PVC_Workflow_C_Advice` (n8n 3.7.4, loopback
  only; no external n8n access; no secrets/execution payloads). Added to README,
  `docs/architecture.md`, `docs/architecture/README.md`, Wiki; release assets.
  See [architecture visuals](architecture/README.md).
* **Visual acceptance:** owner recorded acceptance of the rc.4 demo, 60-second
  video and screenshots as the v1.0.0 visual baseline (2026-12-25); video not
  re-recorded (shows `v1.0.0-rc.4` label), stable demo rebuilt at 1.0.0;
  captions 9/14 extended; public review re-accepted 2026-12-25T12:02:13Z.
  Social Preview 1280×640 approved; GitHub REST has no social-preview upload
  endpoint (`/social_preview` → 404), so manual upload via repository Settings
  remains optional. See [visual acceptance](visual-acceptance.md).

## Repository finalization

* Release Notes: [release-notes-v1.0.0.md](release-notes-v1.0.0.md); Release
  Readiness Report: this file; README/CHANGELOG/Wiki/acceptance aligned.
* Wiki HEAD synced; GitHub About topics 20 set; Issue #8 closed on release;
  post-v1.0.0 backlog in Issues #9 and #18; PRs #19–#22.
* `v1.0.0` tag and GitHub Release published (not pre-release); `v1.0.0-rc.4`
  and `v1.0.0-rc.3` unchanged.

## Final Release Gate — decision

| Gate item | Result |
| --- | --- |
| Clean-checkout verification (`a7d2327`) | **PASS** — 9/9 suites, 0 skipped, 0 blockers |
| Fresh provenance (`a7d2327`) | **PASS** — tested == committed, worktree clean, images/models/rc.3 PASS |
| Required CI checks | **7/7 green** on release commits and final evidence/tag commit; main protected |
| Mandatory gates | **5/5 PASS** |
| Acceptance criteria | **12/12 PASS**, 0 FAIL/BLOCKED/NOT RUN; authorized with owner GO |
| Security final review/triage | rc.4 four categories fixed; **no open alert on release runtime code**; 8 synthetic/historical alerts deferred; network exposure reviewed; demo isolated |
| Known limitations | Recorded below and in release notes; none is a release blocker |
| Release authorization | **Granted** — owner GO 2026-12-25; tag and GitHub Release published |

**Recommendation: GO — granted and executed.** `v1.0.0` is released; no further
owner approval is required for the tag/release. Remaining items are non-blocking
and tracked in the roadmap.

## Known limitations (for v1.0.0)

1. **Not certified/audited production finance software.** Self-hosted,
   synthetic-data-first demonstrator; no absolute confidentiality/anonymity or
   account-wide ZDR guarantee. OpenRouter guarantee is key-scoped; Safety
   Retention/logging/publication/inheritance/guardrail scope/key exclusivity are
   owner-attested where not API-visible (no Management Key); key-scoped API
   cannot prove absence of external use. Global account privacy is unchanged.
2. **Residual USD 0.01252510** remains unattributed (owner-accepted as
   documented unresolved); provider billing/Activity evidence would be needed
   for precise attribution.
3. **Visual baseline is rc.4.** Accepted video/screenshots were not re-recorded
   for v1.0.0; the stable demo was rebuilt at 1.0.0. Social Preview upload is
   manual (GitHub REST limitation). Quick-tunnel links are ephemeral; no durable
   public deployment; public demo is a shared synthetic workspace without
   per-visitor isolation/reset.
4. **Benchmark/evidence baseline.** v1.0.0 acceptance reuses accepted rc.4
   baseline evidence (symlinks) and rc.3 fallback for older risk/detector
   evidence; RAG-HARD/Arm E/risk figures were not recomputed as new v1.0.0
   benchmark runs (no paid calls; deterministic local baseline preserved).
   Fresh provenance/clean-checkout verifies the v1.0.0 runtime. Benchmark/
   evidence tooling stays pinned to the rc.4 namespace.
5. **RAG/Arm E limits.** RAG-HARD authoring bias, three extra-citation
   `FX Transfer` queries, one document miss; gate is a citation-support gate,
   not a prose generator. 7B pilot is post-selection with parse failures and no
   utility claim; partial reasoning coverage (21/40) and negative incremental
   value; NFR-02 performance and NFR-03 coverage not measured.
6. **CodeQL:** 8 open alerts remain, all synthetic/test (9–12) or immutable
   rc.3 historical (3–6); no open alert on release runtime code. Deferred in
   Issue #18.
7. **Host firewall:** project nftables template not applied; pre-existing UFW
   allows SSH 22 only; no changes made. Optional host firewall/durable URL work
   requires owner approval and tested rollback.
8. **Historical evidence:** rc.3/rc.4 tags and evidence are preserved unchanged;
   do not move/reuse them or run the rc.3 video helper.
9. **OpenRouter evidence v2:** hash-commitment sanitization deferred; binding
   identifiers remain in signed/verifier evidence; owner re-sign not requested.
10. **Budget:** $0 additional; no paid LLM calls, GPU rental, purchases or
    infrastructure expansion; no Management Key; OpenRouter guardrails unchanged.

## Owner actions remaining (non-blocking)

1. Upload the approved Social Preview via GitHub Settings → Social preview
   (REST has no endpoint); release asset/raw 1280×640 available.
2. Optional: approve v2 public-evidence hash-commitment sanitization (owner
   re-sign) — roadmap.
3. Optional: host firewall change with tested rollback; durable demo/video URLs.
4. Further functional development proceeds in subsequent versions; post-v1.0.0
   backlog in Issues #9 and #18.

## Artifacts

* GitHub Release: <https://github.com/SergeyGer/PrivateVault-CFO/releases/tag/v1.0.0>
* Repository: <https://github.com/SergeyGer/PrivateVault-CFO> · Wiki:
  <https://github.com/SergeyGer/PrivateVault-CFO/wiki>
* Acceptance: `docs/acceptance-matrix.md`, `evidence/v1.0.0/acceptance/`
* Provenance: `evidence/v1.0.0/provenance/`
* Security: `docs/security-final-review.md`, `docs/security-triage-v1.0.0.md`,
  `evidence/v1.0.0-rc.4/security/final_review.json`
* OpenRouter: `evidence/v1.0.0-rc.4/security/openrouter_*`
* Visual: `docs/visual-acceptance.md`, `docs/video/`, `docs/social-preview/`
* Architecture: `docs/architecture/README.md`
