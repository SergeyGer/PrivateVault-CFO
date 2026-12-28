# Roadmap

**Status source:** [GitHub Issues](https://github.com/SergeyGer/PrivateVault-CFO/issues).
**Published versions:** [GitHub Releases](https://github.com/SergeyGer/PrivateVault-CFO/releases).
**Last checked:** 2026-12-28 (after PR #26/#27/#35–#38; owner NO-GO on `4b6b2ba` for Nightly failure; PR #38 fixes Nightly; manual full `workflow_dispatch` run `52287979960` success; final SHA in owner report/tag). This page is a
navigation summary; the linked issues are authoritative for status and detail.

## Current release state

* **Latest published stable release:** [v1.0.0](https://github.com/SergeyGer/PrivateVault-CFO/releases/tag/v1.0.0)
  (2026-12-25). Tags `v1.0.0`, `v1.0.0-rc.3`, `v1.0.0-rc.4` are immutable.
* **v1.0.1 corrective release candidate:** generator data-loss fix, security
  triage (CodeQL 8 open → 0), README/public materials/YouTube refresh, fresh
  verification and the Nightly CI fix (PR #38: build web bundle for ST-07,
  Qdrant readiness, mandatory security tests without exit-5 allowance). Owner
  issued NO-GO on `4b6b2ba` for the Nightly failure; manual full
  `workflow_dispatch` run `52287979960` passed all jobs (Nightly integration
  46/0 failed/3 skipped; security 45/0/0; ST-07 PASS). Tag/release only after
  explicit owner GO on the new verified commit (SHA in owner report/tag).
  See [release notes v1.0.1](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/release-notes-v1.0.1.md) / [v1.0.0 release notes](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/release-notes-v1.0.0.md).
* **Video:** published on YouTube at <https://youtu.be/G3Ae4k0_Zo0>; durable
  MP4/captions/poster archive in `docs/video/`. Not a roadmap item.

## Completed — not future work

* v1.0.0 stable release (12/12 AC, 5/5 gates, provenance PASS), v1.0.1 P0
  generator and security fixes, CodeQL 0 open, Dependabot 0, secret scanning 0
  with push protection, private vulnerability reporting enabled.
* PV-1301 key-scoped ZDR PASS (API/gateway-verified + owner-attested; no
  account-wide claim). **Not** a pending gate.
* YouTube publication, Social Preview approval, README/public-materials refresh.
* RAG-HARD-01 and Arm E baseline evidence remain valid and dated; no new live
  calls were made for v1.0.0/v1.0.1. Not pending gates.

## Active roadmap — each item has an issue

| Item | Issue | Completion criteria |
| --- | --- | --- |
| Durable public demo/hosting beyond ephemeral tunnels | [#28](https://github.com/SergeyGer/PrivateVault-CFO/issues/28) | Owner decision recorded; if approved, threat review, domain/proxy/TLS/auth, rate limits, isolation limits, rollback, verified durable URL. |
| n8n external task runner migration (local-only) | [#29](https://github.com/SergeyGer/PrivateVault-CFO/issues/29) | Pinned runner image, loopback-only topology, workflow exports/bootstrap/smoke preserved, rollback; no cloud creds. |
| Host firewall apply/rollback (nftables template) | [#30](https://github.com/SergeyGer/PrivateVault-CFO/issues/30) | Explicit owner approval, tested rollback, SSH preservation, post-change network matrix; otherwise remains not applied. |
| OpenRouter public-evidence v2 hash commitments + re-sign | [#31](https://github.com/SergeyGer/PrivateVault-CFO/issues/31) | Owner-approved schema/copy, new signed evidence, verifier/tests; v1 evidence preserved; no in-place edit. |
| NFR-02 performance and NFR-03 branch-coverage verification | [#32](https://github.com/SergeyGer/PrivateVault-CFO/issues/32) | Reproducible scripts/evidence: warm dashboard p95 ≤2 s, scenario p95 ≤3 s, 10-page OCR ≤120 s; ≥85% branch coverage ledger/compiler/gateway (or explicit owner waiver). Current: NFR-02 NOT RUN; NFR-03 partial/not verified at target; limits owner-accepted for v1.0.1, issue stays open; no additional measurements ordered. |
| Retrieval/local-model follow-ups (FX extra citations, one doc miss, authoring bias; optional additional local runs) | [#33](https://github.com/SergeyGer/PrivateVault-CFO/issues/33) | Owner-approved experiment plan, frozen protocol, dated evidence/limitations; no paid cloud/GPU/procurement without explicit approval. |
| Historical evidence/branch/tag residual sanitization or history rewrite | [#34](https://github.com/SergeyGer/PrivateVault-CFO/issues/34) | Owner accepted the documented residual for v1.0.1; issue stays open for deferred cleanup. No history rewrite, no tag changes, signed evidence preserved, no new infrastructure identifiers in current public materials; private plan retains impact/options. |

## Owner actions (not feature backlog)

* YouTube publication is owner-confirmed; the owner retains the YouTube Studio
  caption check (not a release blocker; no caption PASS claimed; link/title
  verified via oEmbed; bot check blocked independent inspection).
* Optional manual Social Preview upload (GitHub REST has no endpoint).
* Review/approve DEV article and LinkedIn drafts; publish externally if desired.
* CodeQL #9–12 false-positive dismissals are **owner-accepted**; historical
  residual (#34) is **owner-accepted for v1.0.1** with no history/tag/signed-
  evidence changes, #34 stays open for deferred cleanup; NFR-02/03 limits are
  **owner-accepted** and #32 stays open. YouTube Studio caption check remains
  owner-side; Windows hosts are N/A — project not deployed per owner rule (not
  independently verified).

## Explicitly out of scope / deferred

Account-wide ZDR or independent audit claims; new bank connectors, trading,
payments, models or durable public service in this cycle; paid inference, GPU or
procurement without explicit owner approval; rewriting old tags/evidence without
a separate owner decision. Historical rc.3/rc.4 artefacts remain verifiable at
their immutable tags.

## Release gate (v1.0.1)

1. PR-only changes; seven required CI checks green; CodeQL review; no
   unresolved blocking security finding. 2. Fresh clean-checkout verification and
   release notes on the final commit; no old metrics carried forward.
3. Owner pre-tag report with exact SHA, checks, residual risks and GO/NO-GO.
4. On explicit GO: tag `v1.0.1` on the approved commit, publish a normal GitHub
   Release, verify assets/checksums, redeploy+stop the synthetic demo from the
   tag. 5. Only after release verification: prune confirmed merged branches and
   perform verified owner-approved machine cleanup with backups/restore checks.

**Do not list v1.0.0, PV-1301, YouTube or already-delivered fixes as pending.**
