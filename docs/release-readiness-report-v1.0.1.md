# Release readiness report — v1.0.1 candidate

**Status:** candidate prepared 2026-12-28; **tag/release only after explicit
owner GO** on the verified final commit (exact SHA and final rerun results are in
the owner pre-tag report and tag). Latest published stable release remains
`v1.0.0`. Budget $0; no paid calls, GPU, procurement, new models/connectors/
trading functions or durable public service. No OpenRouter guardrail, secret,
host-firewall or branch-protection changes; historical tags and signed evidence
are untouched.

## Scope delivered

* **P0 synthetic-generator safety (PR #26):** validate inputs and target
  safety before writes; new/empty target allowed; existing corpus requires
  explicit `--force` with manifest/exact-composition/SHA-256/profile-scope
  verification; 0700 staging + verification + atomic swap; previous corpus
  preserved and staging removed on failure; symlink/dangerous-target refusal;
  13 safety tests; frozen corpus byte-identical.
* **P0 security triage (PR #27):** CodeQL open 8 → 0 (rc.3 helper retired from
  current branch, original in immutable tag; synthetic writers 9–12 dismissed
  individually as false positives); Dependabot 0; secret scanning 0 with push
  protection; private vulnerability reporting enabled; retirement tests; no
  scanner disabled/excluded. See [security triage v1.0.1](security-triage-v1.0.1.md).
* **P1 documentation/public materials (PR #35):** compact README, YouTube demo
  link, AI-role paragraph, clean-checkout demo, architecture/trust boundaries,
  current security/results, durable materials index; video archive; SECURITY.md;
  demo/deployment/known-limitations/AGENTS/CONTRIBUTING; active docs cleaned of
  ephemeral tunnels; helper scripts repo-relative/explicit-URL; forward-looking
  provenance sanitized; public-material check wired into CI; Wiki Roadmap/Home/
  Demo/Demo+Deployment/Release-Traceability/Limitations/Security; Issue #9
  closed, #18 updated, #28–#34 opened.
* **Version:** app `1.0.1` in Python/API/masking/gateway/web/lockfile/meta/Docker
  build args; frozen policy/DTO/schema/parser/taxonomy/corpus versions unchanged.
  Release notes/CHANGELOG.

## Verification evidence (candidate)

Fresh sanitized candidate files: [evidence/v1.0.1/README.md](../evidence/v1.0.1/README.md). This is candidate verification evidence, not a recomputed PV-1305 provenance/acceptance matrix.

| Check | Result |
| --- | --- |
| PR #35 required CI | **7/7** (Python lint, unit/property, frontend typecheck/build, static/policy/secret/workflow, security controls, RAG gate/regression, Qdrant integration) |
| CodeQL / Dependabot / secret scanning | **0 open / 0 open / 0 open**; private vulnerability reporting enabled |
| Generator | 13 safety + frozen corpus/tasks/determinism tests → **35 passed**; full regeneration **995 files byte-identical**; CLI no-force exit 2 / verified force exit 0; no leftovers |
| Security tests | rc.3 retirement + rc.4 allowlist **7 passed**; `tests/unit/test_gateway.py` **48 passed** incl. `CONSENT_MISSING`; rc.3 checksum integrity **281/281** |
| Clean-checkout demo | fresh clone (PR branch) → generated local `.env` (no real secrets) → `make demo-up` → `make demo-seed` → public demo login. Health `version=1.0.1`, `local_only`, `mock`, `demo_mode=true`, DB/Qdrant/gateway/masking/policies OK; 100 synthetic documents, 28 accounts, 955 transactions, 5 holdings, 3 goals; overview net worth 159,467.38 EUR; RAG answer `SUPPORTED` with 4 citations; unanswerable `INSUFFICIENT_EVIDENCE` 0 citations; upload/hybrid **403 DEMO_RESTRICTED**; no page errors; `make demo-down` clean |
| Static/public | `ruff` clean; static checks 6/6; public-material check 0 findings (135 files); links verified |
| NFR-02 / NFR-03 | **NOT RUN** / **partial, not verified at ≥85%**; no old metrics carried forward |
| Not performed | formal penetration test, independent audit, SBOM/supply-chain scan, host firewall application, account-wide ZDR verification, durable public demo |

## Residual risks and open owner decisions

* **Historical public residuals** (git history, old branches/tags, archived
  evidence): developer-local path strings, dead ephemeral tunnel URLs, one VPS
  hostname, non-running rc.3 helper. Current `main` removes the runnable helper
  and retires tunnel links in active docs; no history rewrite/old-release change
  was performed. Private impact plan; owner decision tracked in #34.
* **YouTube captions:** link/title/author verified via oEmbed; bot check blocked
  independent caption/playback inspection; downloadable SRT/VTT verified; owner
  to confirm in YouTube Studio.
* **Security dismissals #9–12:** documented false positives on intentionally
  published synthetic data; owner may review; generator must remain
  synthetic-only/public-corpus-only.
* **Roadmap:** durable hosting #28; n8n runner #29; host firewall #30;
  OpenRouter evidence v2 #31; NFR-02/03 #32; retrieval/model follow-ups #33;
  historical residual decision #34. Umbrella #18.
* **Publication:** DEV article and LinkedIn drafts remain unpublished; owner
  publication is separate. Social Preview manual upload optional. No external
  publication was performed by the agent.

## GO / NO-GO recommendation

**GO for owner review** of the candidate commit for tagging as `v1.0.1`, subject
to: (a) final PR #35 review/merge and CI 7/7 on the merged commit; (b) owner
confirmation of the exact SHA in the pre-tag report; (c) owner acceptance of the
documented residual risks and dismissals. **NO-GO for claiming NFR-02/NFR-03
targets or an independent audit/certification** — they remain not established.
**Not yet released:** tag/release pending explicit owner GO. After GO: tag,
normal GitHub Release, verify assets/checksums, redeploy+stop synthetic demo from
the tag, then (separately) branch and machine cleanup with verified backups.
