# PrivateVault CFO v1.0.1 — release notes

**Status: published** — 2026-12-28. Tag [`v1.0.1`](https://github.com/SergeyGer/PrivateVault-CFO/releases/tag/v1.0.1) →
`3fbb526e29d7d16bf3b1da3cb8eba2472d6e0b86`; GitHub Release:
<https://github.com/SergeyGer/PrivateVault-CFO/releases/tag/v1.0.1> (Latest).
The latest published stable release is now **v1.0.1**; v1.0.0 and its assets
remain available and unchanged. This release is published after explicit owner
GO on the verified commit, following the owner NO-GO on `4b6b2ba` for the
Nightly failure that PR #38 fixed.

## Highlights

* **Synthetic corpus generator can no longer lose unrelated local files.**
  Inputs/target safety are validated before any write; new/empty targets are
  allowed; replacing an existing non-empty corpus requires explicit
  `--force`/`force=True` and is allowed only after verifying generator ownership
  (manifest, exact composition, every SHA-256/size, profile scope). Generation is
  staged in a sibling `0700` temporary tree, verified, then atomically swapped;
  failures preserve the previous corpus and remove staging. Unknown profiles,
  foreign non-empty directories, modified/extra files, symlinks and mid-write
  failures are covered by 13 new tests. Full regeneration remains byte-identical
  to frozen `corpus_v1` (995 files; manifest equal).
* **Security triage: CodeQL 8 open → 0.** The non-running rc.3 review helper is
  retired from the current branch (original preserved in immutable tag
  `v1.0.0-rc.3` with `RETIRED.md`); synthetic corpus-writer alerts 9–12 are
  dismissed individually as false positives with per-alert data-flow
  comments. No scanner disabled, no directory excluded. Dependabot **0**; secret
  scanning **0** (push protection enabled); private vulnerability reporting
  enabled. No real secret was found.
* **Nightly CI fixed (PR #38; owner NO-GO on `4b6b2ba`).** The 2026-12-28
  scheduled Nightly run (`52281166042`) failed ST-07 `NOT_RUN` because the
  nightly job did not build the web bundle. The nightly job now installs Node 22
  and runs `npm ci`/`npm run build` before security tests, waits for Qdrant
  `/readyz` before integration tests, runs integration and security as separate
  mandatory steps, and no longer accepts exit code 5 (zero collected tests).
  No tests were disabled and no criteria were weakened. A full manual
  `workflow_dispatch` (run [`52287979960`](https://github.com/SergeyGer/PrivateVault-CFO/actions/runs/52287979960))
  passed all seven required jobs and Nightly: integration 46 (0 failed,
  3 skipped), security 45 (0 failed, 0 skipped), **ST-07 PASS** (16/16 local
  controls). The final-main manual rerun is recorded in the owner report.
* **Public materials refreshed.** Compact README with the published
  [YouTube demo](https://youtu.be/G3Ae4k0_Zo0), the AI-role paragraph,
  clean-checkout demo instructions, architecture, current security/results and
  materials links. New [video archive](video/README.md); rewritten
  [SECURITY.md](../SECURITY.md), [public materials index](public-artifacts.md),
  [demo](demo.md) and [deployment](deployment.md) status. Ephemeral Quick Tunnel
  links removed from active docs; e2e helpers use repo-relative paths and require
  explicit URLs. New `scripts/check_public_materials.py` check is part of CI.
* **Roadmap/Issues/Wiki.** Wiki `Roadmap` page added and Home/navigation updated;
  Issue #9 closed with continuation links; Issue #18 updated to the v1.0.1
  alert/roadmap state. No completed release or PV-1301 work is listed as future.
* **Version:** application metadata `1.0.1`; no changes to policy version
  `1.0.0`, DTO/schema `1.0`, parser `1.0.0`, taxonomy `1.0`, corpus/generator
  `1.0.0` or historical tags/evidence.

## Compatibility and upgrade

* Python 3.12 / Node 22 / Docker Compose v2; same service topology and wire
  contracts as v1.0.0. No new model, bank connector, trading function or durable
  public service.
* The synthetic corpus generator flag is additive: new/empty targets work as
  before; in-place regeneration requires `--force` (verified ownership). The
  frozen generated corpus `README.md` is byte-preserved and its old sample command
  is noted in `docs/synthetic-corpus.md`.
* Draft/label changes are documentation-only; signed OpenRouter evidence and
  historical rc.2/rc.3/rc.4 evidence are unchanged. No OpenRouter guardrail,
  secret, host firewall, branch-protection or infrastructure changes.
* Images must be rebuilt for `1.0.1` to report the new version; `make demo-up`
  builds the isolated demo stack.

## Verification

_No v1.0.0 or rc.4 metrics are carried forward as fresh v1.0.1 results. Candidate
check files: [evidence/v1.0.1/README.md](../evidence/v1.0.1/README.md). The
final-main manual full `workflow_dispatch` run
[`52289059655`](https://github.com/SergeyGer/PrivateVault-CFO/actions/runs/52289059655)
passed all seven required jobs and Nightly; prior runs and the failed Nightly
that led to the owner NO-GO on `4b6b2ba` are documented in the evidence and
owner report._

* **Required CI:** 7/7 on PR #35, #36, #37 and #38. Final-main full workflow was
  run manually via `workflow_dispatch` (the concurrent push run was superseded
  by it): run `52289059655` **success** — all seven required jobs plus Nightly.
  CodeQL 0 open; Dependabot 0; secret scanning 0 with push protection.
* **Nightly on final main:** job `161707797597` success — integration 46
  (0 failed, 3 skipped), security 45 (0 failed, 0 skipped), **ST-07 PASS**
  (16/16 controls locally). The branch manual full run `52287979960` also
  passed; the preceding scheduled Nightly failure `52281166042` was fixed in
  PR #38.
* **Generator:** 35 tests passed (13 safety + frozen corpus/tasks/determinism);
  full regeneration byte-identical (995 files, manifest equal); CLI refuses an
  existing corpus without `--force` (exit 2) and succeeds with verified
  `--force`; no temp/backup leftovers.
* **Security:** CodeQL open **8 → 0** (rc.3 helper retired; 9–12 dismissed
  individually as synthetic-data false positives; **owner accepted these
  dismissals on 2026-12-28**); Dependabot 0; secret scanning 0; private
  vulnerability reporting enabled; rc.3 checksum integrity 281/281; retirement
  tests 7 passed with the supported rc.4 allowlist test.
* **Clean-checkout demo:** fresh `git clone` of the PR branch → generated local
  `.env` (no real secrets) → `make demo-up` (Docker build from clean clone) →
  `make demo-seed` → login with the public synthetic demo credentials. Results:
  health `version=1.0.1`, `mode=local_only`, `provider=mock`, `demo_mode=true`,
  database/Qdrant/gateway/masking/policies OK; seed imported **100** synthetic
  documents, **28** accounts, **955** transactions, 5 holdings, 3 goals; Overview
  net worth **159,467.38 EUR**; RAG question "List my payments to Rheinmarkt in
  December 2025" → `SUPPORTED` with 4 citations; out-of-domain crypto question →
  `INSUFFICIENT_EVIDENCE`, 0 citations; new upload and hybrid preview →
  HTTP 403 `DEMO_RESTRICTED`; no browser/page errors. Demo stopped with
  `make demo-down`. (The demo is forced local-only and blocks uploads/hybrid by
  design; gateway no-consent refusal is covered by the gateway negative-control
  tests, 48 passed.)
* **Other:** `ruff` clean; static checks 6/6; public-material check 0 findings
  (135 public text files); `tests/unit/test_gateway.py` 48 passed including
  `CONSENT_MISSING`; no paid calls/GPU/procurement; budget $0.
* **Not run / not established:** NFR-02 latency targets **NOT RUN**; NFR-03
  branch coverage **partial / not verified at ≥85%**; no independent audit,
  formal penetration test, SBOM or host-firewall application; YouTube playback/
  caption inspection blocked by YouTube bot check (oEmbed link/title/author
  verified; downloadable captions verified; no caption-track PASS claimed).

## Owner decisions (2026-12-28)

* **CodeQL #9–12:** owner confirmed and accepted the individual false-positive
  dismissals for the documented synthetic-data writers; no further change
  requested while open alerts remain 0 and scanners stay enabled.
* **Historical materials (#34):** owner accepted the documented residual risk
  for this release, subject to no active secrets or current confidential
  addresses. Git history is not rewritten; existing release tags are not
  changed; signed evidence is preserved; #34 stays open for deferred cleanup;
  no new infrastructure identifiers in current public materials.
* **NFR-02/NFR-03 (#32):** owner accepted NFR-02 NOT RUN and NFR-03 target not
  confirmed; #32 stays open in the Roadmap; no additional measurements ordered.
  Not release blockers. No repeat of paid AI benchmarks or full PV-1305 was
  requested.
* **YouTube:** owner confirmed publication; YouTube Studio caption check remains
  with the owner and is not a release blocker; no caption PASS is claimed.
* **Windows hosts:** per owner rule, if a host was not used for project
  development/deployment/testing and has no project resources, its cleanup is
  N/A — project not deployed. Available records show no project deployment on
  Windows; this was not independently verified and no access was required.
  This does not affect the release.
* **Post-GO order:** tagged release → verify all 14 assets/checksums → demo from
  the published tag → public release-status updates → delete 15 merged branches
  and 4 stale local refs → Linux VPS cleanup. Delete the n8n volume only after a
  full container + both-workflows restore is verified; otherwise keep it. Do not
  delete the internal repository, briefs, backups, secrets, unique data or other
  projects' resources.

## Known limitations and residuals

* See [known limitations](known-limitations.md), [security triage](security-triage-v1.0.1.md)
  and [SECURITY.md](../SECURITY.md). In particular: key-scoped ZDR only (no
  account-wide claim); pre-egress denial vs post-egress fallback distinction;
  local-only default; RAG `false citations 0` applies to unanswerable sets, with
  three answerable extra-citation queries and one document miss; NFR coverage
  gaps; historical git/tags/branches retain legacy local paths, retired tunnel
  URLs, one VPS hostname and the non-running rc.3 helper — no history rewrite
  or old-release change was performed.
* YouTube link/title/author verified via oEmbed; YouTube's bot check prevented
  independent playback/caption inspection here. Downloadable SRT/VTT are
  verified. The owner confirmed publication and retains the Studio caption
  check; it is not a release blocker and no caption-track PASS is claimed.
* The DEV article and LinkedIn drafts remain unpublished; no external
  publication was performed by the agent. Owner publication is separate.

## Links

* [Repository](https://github.com/SergeyGer/PrivateVault-CFO) ·
  [Releases](https://github.com/SergeyGer/PrivateVault-CFO/releases) ·
  [v1.0.0](https://github.com/SergeyGer/PrivateVault-CFO/releases/tag/v1.0.0) ·
  [Wiki](https://github.com/SergeyGer/PrivateVault-CFO/wiki) ·
  [Roadmap](https://github.com/SergeyGer/PrivateVault-CFO/wiki/Roadmap)
* [README](../README.md) · [readiness report](release-readiness-report-v1.0.1.md) · [CHANGELOG](../CHANGELOG.md) ·
  [SECURITY.md](../SECURITY.md) · [security triage](security-triage-v1.0.1.md) ·
  [known limitations](known-limitations.md) · [video archive](video/README.md) ·
  [synthetic corpus guide](synthetic-corpus.md) · [demo](demo.md) ·
  [deployment](deployment.md)

## Release assets

The GitHub Release (normal, **Latest**, not pre-release) includes source archives
plus **14 assets** uploaded from the owner-approved staging set (release notes,
v2 MP4/SRT/VTT/poster, YouTube thumbnail, architecture diagrams, n8n workflow
captures, candidate-evidence README/summary/archive and `SHA256SUMS`); each
asset was downloaded after publication and verified against the checksums.
Tag/SHA and asset checksums are recorded in the Final Release & Project Closure
Report.

## Maintenance mode

v1.0.1 closes the current development stage. The repository remains **public**
and **not archived**. The project moves to **Maintenance Mode**: no new feature
development is planned; security and critical maintenance fixes may be prepared
for a future patch release with explicit owner approval. Roadmap items remain
tracked in Issues #28–#34 (#18 umbrella); #32 (NFR-02/03) and #34 (historical
residual) stay open. The owner retains the YouTube Studio caption check; it is
not a release blocker. Windows hosts are **N/A — project not deployed** per the
owner rule (not independently verified). Direct questions and vulnerability
reports use GitHub Issues and the private advisory channel in
[SECURITY.md](../SECURITY.md).
