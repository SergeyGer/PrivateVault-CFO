# PrivateVault CFO v1.0.0 — Release Notes

**Released:** 2026-12-25 · **Tag:** [`v1.0.0`](https://github.com/SergeyGer/PrivateVault-CFO/releases/tag/v1.0.0) · **GitHub Release:** <https://github.com/SergeyGer/PrivateVault-CFO/releases/tag/v1.0.0>
**Runtime/package/API/web/UI metadata:** `1.0.0` · **Runtime tested commit:** `a7d2327c332b74cafd9e8b493129b05cc5c31d35` · **Release candidate commit:** `e59b75e` (version/security/architecture), `8cb649f` (evidence baseline), `a7d2327` (owner GO)
**Final evidence/tag commit:** the `v1.0.0` tag commit — adds fresh provenance, final acceptance matrix, release notes/report and docs only; application runtime files are identical to the tested commit.

> **Positioning:** PrivateVault CFO is a self-hosted, synthetic-data-first
> privacy/control demonstrator for personal-finance workflows. It is **not** a
> certified production-ready financial product, not an audited service, and not
> a guarantee of absolute confidentiality, anonymity or regulatory compliance.
> Do not use it with real bank credentials or as the sole system of record.

## Release scope

* **Stable packaging:** Python package/API/web/UI metadata at `1.0.0`;
  release Docker images rebuilt and local + isolated demo stack recreated at
  `1.0.0` (`pvcfo-api` health version `1.0.0`; demo health version `1.0.0`,
  `demo_mode=true`, provider `mock`, no OpenRouter key). Benchmark/evidence
  tooling remains pinned to the rc.4 evidence namespace for historical
  reproducibility; stable release evidence is in `evidence/v1.0.0/`.
* **RAG-HARD-01 (PV-1303):** deterministic evidence-grounding/abstention gate
  and frozen 235-query held-out set; Tx R@10 1.000000, Doc R@10 0.994350, Tx
  precision 0.988701, Doc precision 0.985876, unanswerable detection 1.000000,
  false abstention 0, false citations 0, cross-profile 0, oracle 1.000000; old
  nine 9/9; expanded 58/58. Limits: authoring bias, three extra-citation
  `FX Transfer` queries, one document miss (`rh-P09-0027`).
* **Arm E (PV-1302):** 3/3 repeats, 120/120 E + 120/120 F each; combined utility
  0.867361 (95% CI 0.854167–0.879861), validity 0.469444; 191/360 invalid
  proposals rejected, 0 accepted. 7B dev pilot is post-selection reference only
  (12 attempted, 9 complete, 3 parse errors, 0 timeouts); selected model is 3B.
  CPU-only, no GPU.
* **OpenRouter project-key ZDR (PV-1301): PASS.** Signed sanitized owner
  attestation + read-only verification: `ready_for_closure` /
  `owner_attested_ready`; 18/18 checks, 0 conflicts. **6 API/gateway-verified**
  (effective `zdr_required` true all five groups; paid/free training disabled;
  exact two-model allowlist with canonical slugs and Azure routes; gateway key
  match; no fallbacks) and **12 owner-attested** (dedicated
  `PrivateVault-CFO-Privacy` guardrail assigned directly to the target key,
  not workspace-wide; Safety Retention exceptions off; logging/Broadcast/data-
  use discount off; prompt publication off; inheritance; exclusive account/key
  use). Guarantee scope is the **dedicated project key only** — no account-wide
  ZDR claim, no Management Key, no independent audit. Residual USD 0.01252510
  is accepted by the owner as documented unresolved. V2 public-evidence
  hash-commitment sanitization is deferred to the roadmap (no re-sign now).
* **Final security triage (all 12 remaining CodeQL alerts classified):**
  * Fixed in v1.0.0 with regression tests: egress-probe TLS (explicit TLS ≥ 1.2
    + certificate/hostname verification) and bootstrap-n8n logging/local secret
    writes (static log; owner-only 0600 files created before content; atomic
    `.env` replacement). CodeQL rescan closed alerts **1, 7, 8, 13**; alerts
    **2/22/23** are reviewed false positives, **24** closed earlier.
  * **8 open alerts remain, none on release runtime code:** 3–6 `py/path-
    injection` in the immutable, non-running rc.3 historical video helper (do
    not run it); 9–12 `py/clear-text-storage-sensitive-data` in synthetic/test
    corpus writers (synthetic CANARY fixtures, no real data, no production
    route). Tracked in [Issue #18](https://github.com/SergeyGer/PrivateVault-CFO/issues/18);
    no artificial zero target. Details:
    [security triage](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/security-triage-v1.0.0.md).
  * Read-only network exposure review: UFW active (pre-existing), default deny,
    only SSH 22 allowed; only SSH public; app/DB/demo/LLM/UI/cloudflared
    listeners loopback; Docker published ports loopback; internal networks;
    external-IP probes closed. Demo has no OpenRouter key, mock provider, demo
    mode, anonymous API 401, synthetic data only. Host firewall unchanged.
* **Architecture visualization:** end-to-end architecture & trust-boundary
  diagram (SVG + PNG; B1–B5: local data plane, typed-DTO external reasoning,
  egress boundary, provider cloud, isolated synthetic demo, local orchestration
  / local LLM) and real local n8n editor screenshots of
  `PVC_Workflow_A_Ingestion` and `PVC_Workflow_C_Advice` (loopback n8n 3.7.4;
  no external n8n access; no secrets/execution payloads). Added to README,
  architecture docs and Wiki.
* **Fresh provenance (PV-1305): PASS** on runtime tested commit
  `a7d2327`: tested == committed, worktree clean, clean-checkout **9/9**
  suites, 0 skipped, 0 blockers; Docker images PASS (12 images, 14 containers;
  expected version `1.0.0`), Ollama models PASS, rc.3 A–D/F equivalence PASS
  (1,133 checks; six reviewed RAG/ReDoS changes plus eight benchmark/tooling
  files explicitly accepted as pinned to the rc.4 evidence namespace), tested
  files matched. rc.3/rc.4 tags and evidence remain unchanged; rc.4 tag
  `v1.0.0-rc.4` → `aa55b3a`; rc.3 `v1.0.0-rc.3` → `f85f943`.
* **CI and governance:** 7/7 required checks green on the release commits;
  `main` protected (PR-only, 7 required checks, strict, linear history, no
  force-push/deletion, admin enforcement, conversation resolution); Issue #8
  closed; post-v1.0.0 backlog in Issues #9/#18; GitHub About topics set (20).

## Verification summary

* Acceptance matrix: **12/12 AC PASS**, 0 FAIL/BLOCKED/NOT RUN;
  mandatory gates **5/5 PASS** (RAG-HARD-01, PV-1302-ARM-E,
  PV-1301-OPENROUTER-ZDR, PV-1305-PROVENANCE, NET-ENFORCE-01);
  `v1_0_0_authorized=true` with owner GO recorded in
  `evidence/v1.0.0/owner-approval.json`.
* Manifest: `docs/acceptance-matrix.md` / `evidence/v1.0.0/acceptance/`.
* Provenance: `evidence/v1.0.0/provenance/`. The earlier rc.4 tag provenance
  remains archived in `evidence/v1.0.0-rc.4/provenance-tag-v1.0.0-rc.4/`.
* Evidence layout: `evidence/v1.0.0/README.md` explains fresh v1.0.0
  provenance/acceptance plus symlinked unchanged rc.4 baseline evidence and
  the v1.0.0 wrapper for the accepted video baseline.

## Visual acceptance and assets

* Owner visual/real-device acceptance was recorded on 2026-12-25 as part of the
  GO: the rc.4 demo, 60-second video and screenshots are the accepted v1.0.0
  visual baseline; the video was not re-recorded (its UI shows the
  `v1.0.0-rc.4` label). The stable demo instance was rebuilt/recreated at
  `1.0.0` for the release.
* **Video:** 60.000 s, 1920×1080 H.264/AAC, 30 fps; 5 s problem opener and 5 s
  GitHub end card; English SRT/VTT + embedded `mov_text`; captions 9/14
  extended for reading time; public review/mobile playback PASS
  (2026-12-25T12:02:13Z). Durable: [MP4 in repository](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/video/privatevault-cfo-60s.mp4)
  (also attached to the release). Review tunnel links are ephemeral.
* **Social Preview:** 1280×640 approved by the owner; artwork is in the
  repository and release assets. GitHub's REST API exposes **no** social-preview
  upload endpoint (`/social_preview` → 404), so the repository Settings →
  Social preview upload remains a manual owner action; it is not blocking the
  release.
* **Demo:** isolated synthetic demo rebuilt at `1.0.0`; no OpenRouter key,
  provider `mock`, demo mode, anonymous API 401, synthetic P10 only. Public
  tunnel links are ephemeral; durable local fallback: `make demo-up` →
  `http://127.0.0.1:28000`.
* **Architecture:** [diagram SVG](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/architecture/end-to-end-architecture.svg) ·
  [diagram PNG](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/architecture/end-to-end-architecture.png) ·
  [PVC_Workflow_A_Ingestion](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/architecture/n8n-workflow-a-ingestion.png) ·
  [PVC_Workflow_C_Advice](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/architecture/n8n-workflow-c-advice.png) ·
  [capture notes](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/architecture/README.md).

## Known limitations (carried into v1.0.0)

1. **Not certified/audited production finance software.** Self-hosted,
   synthetic-data-first demonstrator; no absolute confidentiality/anonymity or
   account-wide ZDR guarantee. The OpenRouter guarantee is key-scoped; Safety
   Retention/logging/publication/inheritance/guardrail scope/key exclusivity are
   owner-attested where not API-visible (no Management Key); the key-scoped API
   cannot prove absence of external use. Global account privacy is unchanged.
2. **Residual USD 0.01252510** remains unattributed (owner-accepted as documented
   unresolved); provider billing/Activity evidence would be needed for precise
   attribution.
3. **Visual baseline is rc.4.** The accepted video/screenshots were not
   re-recorded for v1.0.0; the stable demo was rebuilt at 1.0.0. Social Preview
   upload is manual (GitHub REST limitation). Quick-tunnel demo/video links are
   ephemeral; no durable public deployment; the public demo is a shared
   synthetic workspace without per-visitor isolation/reset.
4. **Benchmark/evidence baseline.** Stable acceptance reuses the accepted rc.4
   baseline evidence (symlinks) and rc.3 fallback for older risk/detector
   evidence; fresh provenance/clean-checkout verifies the v1.0.0 runtime, but
   RAG-HARD/Arm E/risk figures were not recomputed as new v1.0.0 benchmark runs
   (no paid calls; deterministic local baseline preserved). Benchmark/evidence
   tooling stays pinned to the rc.4 namespace.
5. **RAG/Arm E limits.** RAG-HARD authoring bias, three extra-citation
   `FX Transfer` queries, one document miss; RAG gate is a citation-support
   gate, not a prose generator. 7B pilot is post-selection with parse failures
   and no utility claim; partial reasoning coverage (21/40) and negative
   incremental value; NFR-02 performance and NFR-03 coverage not measured.
6. **CodeQL:** 8 open alerts remain, all synthetic/test (9–12) or immutable
   rc.3 historical (3–6); no open alert on release runtime code. Deferred in
   roadmap Issue #18.
7. **Host firewall:** project nftables template not applied; pre-existing UFW
   allows SSH 22 only; no changes made. Optional host firewall/durable URL work
   requires owner approval and tested rollback.
8. **Historical evidence:** rc.3/rc.4 tags and evidence are preserved unchanged;
   do not move/reuse them or run the rc.3 video helper.
9. **Budget:** $0 additional; no paid LLM calls, GPU rental, purchases or
   infrastructure expansion; no Management Key; OpenRouter guardrails unchanged.

## Upgrade / installation (from rc.4 or earlier)

* Python 3.12, Node 22 for the web build, Docker Compose; copy `.env.example`
  to `.env` with local-only defaults; `make bootstrap` / `make demo-up`.
* Default provider remains deterministic mock/replay; live cloud is disabled by
  default and requires explicit configuration/authorization. Never commit
  `.env` or `.git-token`; rotate credentials exposed outside your vault.
* Read `docs/deployment.md`, `docs/runbook.md`, `docs/known-limitations.md` and
  `docs/release-provenance.md` before operating.

## Artifacts and evidence

* Repository: <https://github.com/SergeyGer/PrivateVault-CFO> · Wiki:
  <https://github.com/SergeyGer/PrivateVault-CFO/wiki>
* GitHub Release: <https://github.com/SergeyGer/PrivateVault-CFO/releases/tag/v1.0.0>
* Release Readiness Report: `docs/release-readiness-report.md`
* Acceptance matrix: `docs/acceptance-matrix.md` · `evidence/v1.0.0/acceptance/`
* Provenance: `evidence/v1.0.0/provenance/`
* OpenRouter evidence: `evidence/v1.0.0-rc.4/security/openrouter_*`
* Security final review / triage: `docs/security-final-review.md`,
  `docs/security-triage-v1.0.0.md`
* Architecture: `docs/architecture/README.md`
* Visual acceptance: `docs/visual-acceptance.md`
* Release assets: MP4, Social Preview 1280×640, architecture PNG/SVG, n8n
  screenshots, provenance JSON, acceptance JSON.

## Remaining owner actions (non-blocking)

1. Upload the approved Social Preview via GitHub Settings → Social preview
   (API has no endpoint); release asset/raw 1280×640 available.
2. Optional: approve v2 public-evidence hash-commitment sanitization (owner
   re-sign) — deferred to roadmap.
3. Optional: host firewall change with tested rollback; durable demo/video URLs.
4. Further functional development proceeds in subsequent versions; post-v1.0.0
   backlog is in Issues #9 and #18.

**v1.0.0 tag and GitHub Release are published; v1.0.0-rc.3/rc.4 tags and
evidence are unchanged.**
