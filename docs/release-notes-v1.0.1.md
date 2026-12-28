# PrivateVault CFO v1.0.1 — release notes

**Status:** corrective release candidate (2026-12-28). The `v1.0.1` tag and
GitHub Release are published **only after explicit owner GO** on the verified
commit. Until then, the latest published stable release remains
[`v1.0.0`](https://github.com/SergeyGer/PrivateVault-CFO/releases/tag/v1.0.0).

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

## Verification (candidate)

_Final exact SHA and rerun results are recorded in the owner pre-tag report; no
v1.0.0 or rc.4 metrics are carried forward as fresh v1.0.1 results. Fresh
candidate check files: [evidence/v1.0.1/README.md](../evidence/v1.0.1/README.md)._

* **Required CI on PR #35:** 7/7 (Python lint, unit/property, frontend
  typecheck/build, schema/policy/secret/workflow scan, security controls,
  RAG gate/regression, Qdrant integration). CodeQL 0 open; Dependabot 0; secret
  scanning 0 with push protection.
* **Generator:** 35 tests passed (13 safety + frozen corpus/tasks/determinism);
  full regeneration byte-identical (995 files, manifest equal); CLI refuses an
  existing corpus without `--force` (exit 2) and succeeds with verified
  `--force`; no temp/backup leftovers.
* **Security:** CodeQL open **8 → 0** (rc.3 helper retired; 9–12 dismissed
  individually as synthetic-data false positives); Dependabot 0; secret scanning
  0; private vulnerability reporting enabled; rc.3 checksum integrity 281/281;
  retirement tests 7 passed with the supported rc.4 allowlist test.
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
  verified; downloadable captions verified).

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
  verified; owner to confirm the YouTube caption track.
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

## Release assets (after GO)

The GitHub Release (normal, not pre-release) will include source archives plus
the documented media/evidence assets selected at publication (MP4, posters,
diagram/screenshots, release notes, manifest/checksums). Checksums and tag/SHA
are recorded in the owner report and release publishing checklist.

**Not yet released:** `v1.0.1` tag and GitHub Release are pending explicit owner
GO on the verified commit.
