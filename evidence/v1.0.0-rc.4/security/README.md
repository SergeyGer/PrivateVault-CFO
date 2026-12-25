# PrivateVault CFO rc.4 — security evidence

Generated on 2026-12-24 (UTC) against the running Compose project
`privatevault-cfo` (`docker-compose.yml` + `docker-compose.hybrid.yml`) and the
rc.4 worktree. The OpenRouter project-key privacy evidence was re-fetched on
2026-12-25 (UTC). No secret values are stored in this directory; keys,
passwords, salts and owner identifiers are recorded only as SHA-256
fingerprints. The rc.3 evidence tree was preserved unchanged.

## Summary

| Area | Result | Evidence |
| --- | --- | --- |
| Security controls ST-01..ST-16 | **PASS 16 / FAIL 0 / NOT_RUN 0 / BLOCKED 0** | `controls.json`, `summary.md`, `controls.junit.xml` |
| ST-09 active egress matrix | **PASS 107/107** (17 read-only + 90 active) | `controls.json`, `egress/active-verifier.json` |
| Isolated redirect lab | **PASS 16/16** | `egress/redirect-lab.json` |
| Isolated nftables netns test | **PASS 8/8** | `egress/firewall-isolated.json` |
| Host firewall | **not applied** (`inet pvcfo_egress` absent); no host firewall change | `deployment_config.json`, `network_enforcement.json` |
| Deployment network enforcement | **PASS** | `network_enforcement.json`, `deployment_config.json` |
| OpenRouter project-key privacy | **BLOCKED** (target effective ZDR observed false; owner checks unverified) | `openrouter_privacy.json` |
| n8n owner password rotation | **PASS** | `n8n_owner_password_rotation.json` |
| Obsolete masking-salt backup cleanup | **PASS** (backup removed; DB/Qdrant/audit validated; isolated restore passed) | `salt_backup_cleanup.json` |
| Secret exposure scan | **PASS** (0 real/suspected; 188 classified findings) | `secret_scan.json` |
| Security tests | **PASS** (30 tests) | `/tmp` output; rerun command below |
| Ruff on changed security files | **PASS** | rerun command below |

## OpenRouter project-key privacy — BLOCKED

**PV-1202 status: BLOCKED. Guarantee scope: PrivateVault CFO inference API key
and its dedicated guardrail only — no account-wide ZDR claim.** Per the owner
clarification, global account privacy settings are not being changed; the
account may be shared with other projects. The owner-only checks therefore
target a separate Guardrail Policy inside the Default Workspace, not Settings >
Privacy.

The 2026-12-25 target-key `GET /api/v1/key` re-fetch (no management key; no
inference/paid call) shows masked label `sk-or-v1-9eb...e54`, fingerprint
`sha256:33b83cae96d67710`, workspace
`440802ba-bfcf-56c7-8d11-854f0a2704ee`, limit USD 30 weekly, usage USD
4.16545738 and daily usage 0. `data_policy.zdr_required` is **false for all five
groups**, so the target key's current effective policy is **not ZDR-only**.
This is observed noncompliance. The script keeps
`verdict=blocked`, `verdict_class=observed_noncompliance` and
`pv1202_status=BLOCKED`; owner evidence cannot override the false ZDR flags.

Independently verified in `openrouter_privacy.json`:

* application request config: `zdr=true`, `data_collection=deny`,
  `allow_fallbacks=false`, `require_parameters=true`, provider `azure`, models
  `openai/gpt-4.1-mini,openai/gpt-4.1-nano`, prompt logging false;
* target-key identity, standard inference key scope, workspace, masked label
  and key-scoped budget/usage;
* `paid_model_training_disabled=true`; `free_model_training_disabled=false` is
  `not_applicable` only because the approved allowlist contains paid models
  only (the dedicated guardrail still must disable training for the key-only
  guarantee).

Blocked/unverified until the owner acts:

* target-key guardrail assignment and dedicated (not workspace-default) scope;
* guardrail ZDR for all five groups, Safety Retention exclusion, training and
  prompt-publication disabling, and exact allowlists;
* workspace Observability input/output logging off, 1% data discount off and no
  Broadcast forwarding;
* inheritance reasoning, key exclusivity and the sanitized owner evidence
  (`openrouter_privacy_owner_evidence.json`).

Guardrail selection includes only guardrails assigned to the target key or
PrivateVault CFO-named workspace defaults; unrelated other-project guardrails
are recorded as ignored and are never aggregated. The verifier uses read-only
policy list/detail and legacy assignment lists, never the per-key assignment GET
that requires Read & Write and can create missing assignments. The minimum
temporary management-key grants are Guardrails Read Only + API keys Read Only
(no Billing, no organization scope, no writes). See `openrouter_privacy.md` and
[`docs/openrouter-zdr-owner-actions.md`](../../../docs/openrouter-zdr-owner-actions.md)
for the exact UI steps, evidence schema, key-exclusivity assessment and
revocation procedure.

Key exclusivity remains **not proven**: local/repo/runtime inspection finds the
target key only in `pvcfo-privacy-gateway`, and key usage is unchanged from rc.3
(USD 4.16545738; documented private ledger USD 4.15282928; rc.3 left USD
0.0125251 unexplained). External consumers and the residual still require
owner/provider attestation.

## n8n owner password rotation — PASS

The `.env` password did not match the n8n owner hash before rotation (login
returned HTTP 401). The owner bcrypt hash was replaced in the n8n SQLite volume
while n8n was stopped, and `.env` was updated atomically (mode 0600). Evidence
records fingerprints only:

* old `.env` password `sha256:bcf34b43ff56ba66`; new
  `sha256:de47783286c54f39` (43 characters);
* new-password login HTTP 200; wrong-password login HTTP 401; new hash matches
  the new `.env` value; old hash replaced;
* `/healthz` HTTP 200, container `healthy`, n8n public API key valid and both
  workflows active.

The pre-rotation DB backup was removed after validation. Residual: n8n startup
took about 3 minutes because the internal-only network cannot reach
`api.n8n.io`; the change mirrors n8n's password change semantics but bypasses
the UI/API change-password endpoint; session invalidation was not audited.

## Masking-salt backup cleanup — PASS

Active salt fingerprint `50205bab5ed7b0dd` (length 64) matches the running
`pvcfo-api` and `pvcfo-masking-api` containers. The obsolete
`data/backups/env/.env.20261224T131030Z.bak` (mode 0600, 2,872 bytes, old salt
fingerprint `033db5b2b7c5d3d8`, file `sha256:8fc799b2ad02e306`) was securely
overwritten and removed. No `.env` backups remain in that directory.

Validation performed before removal:

* 3/3 live masking API samples match local output under the active salt and
  differ under the old salt; all 45 synthetic account identifier fingerprints
  differ between old and current salt;
* production PostgreSQL: 101/101 documents reproduce under the active salt,
  210/210 chunk content hashes valid, 4/4 salt-bound account identifier hashes
  match, audit chain valid (413 events), Qdrant `pvcfo_chunks_v1` verified
  (1,165 points, manifest `sha256:78341ddbb4227cc0`);
* isolated recovery test: logical `pg_dump` restored to a temporary Postgres
  database, then the same checks passed (101/101, audit valid, Qdrant verified)
  before the temporary database was dropped.

Recovery basis: PostgreSQL is authoritative; Qdrant is derived and rebuildable.
Restore a current Postgres backup plus the current `.env` active salt (and the
masking vault if historical detokenization is needed); the old-salt backup is
not needed and would produce tokens that do not match migrated rows. Residual:
the restore test was on the same Postgres server, not off-host DR; external
artifacts embedding pre-rotation tokens cannot be re-derived; the empty
`data/backups/env` directory (mode 0700) remains for future rotations.

## Secret exposure scan — PASS

`scripts/scan_secrets.py` with gitleaks 8.24.2 scanned 10 commits, 2,289 tracked
files, 1 untracked non-ignored file (the new scanner test, committed immediately
after) and 2,262 current files (plus evidence, logs and test fixtures). `.env` and `.git-token` are ignored, untracked and
absent from history; `.git-token` was not read. Results:

* 188 findings, **0 real/suspected**: 59 placeholder, 86 synthetic corpus
  value, 34 test fixture, 5 documentation example, 4 integrity hash;
* gitleaks produced 1,413 raw history matches (mostly synthetic corpus values);
* classification now recognizes synthetic account keys (`P07-fx-gbp`) and
  acceptance run keys (`acceptance-…`) that gitleaks' generic-api-key rule
  matches on their JSON field names;
* 4 SHA-256 integrity digests (`sha256`/`keys_sha256` of `.env.example` in
  provenance/acceptance/manifest JSON) are classified `integrity_hash`; the
  exemption is bound to the JSON field name and unit-tested, so the same value
  under a non-hash field is not exempt;
* the active `N8N_OWNER_PASSWORD` was rotated and the obsolete salt/env backup
  removed; no credential values were written to evidence.

No history rewrite was required. Limitations: the scanner cannot prove
absence of an unknown secret outside its rules; `.git-token` is unread by
policy.

## Network enforcement — PASS

`network_enforcement.json` (`status: PASS`) and `deployment_config.json`
record the running release topology:

* only `pvcfo-egress-proxy` is on the non-internal `egress-net`; backend
  containers are internal-only; `pvcfo-port-relay` is alone on the NAT-less
  `pvcfo-edge` network; all host-published ports are loopback-only
  (`127.0.0.1`/`::1`, ports 8000-8002, 5678, 6333);
* proxy source allowlist `pvcfo-privacy-gateway,pvcfo-api,pvcfo-market-data`;
  destination allowlist `api.deepseek.com,openrouter.ai` plus
  `www.ecb.europa.eu`; gateway OpenRouter allowlists and request fields match
  the release;
* active egress **107/107**, isolated redirect lab **16/16**, isolated nftables
  netns test **8/8**;
* host table `inet pvcfo_egress` is **absent**; `net.ipv4.ip_forward` remains
  `1`; no global/host firewall change was made. Owner approval and rollback
  (`sudo ./infra/firewall/remove.sh`) are required before any future host
  firewall application.

Runtime note: the running API image was built before the rc.4 package version
bump and its `/health/live` currently reports `1.0.0rc3`; the network/salt/n8n
checks cover the running stack topology and data. Rebuild and re-run this
evidence after the rc.4 image build is finalized.

## Reproduce

```bash
.venv/bin/python scripts/verify_openrouter_privacy.py \
  --guardrail-name "PrivateVault CFO" \
  --workspace-id 440802ba-bfcf-56c7-8d11-854f0a2704ee \
  --key-fingerprint sha256:33b83cae96d67710 \
  --key-label "sk-or-v1-9eb...e54"
.venv/bin/python scripts/run_security_controls.py
.venv/bin/python scripts/scan_secrets.py --gitleaks /tmp/gitleaks
.venv/bin/python infra/scripts/verify_egress_matrix.py --active --json \
  > evidence/v1.0.0-rc.4/security/egress/active-verifier.json
.venv/bin/python infra/scripts/run_isolated_egress_lab.py --json \
  > evidence/v1.0.0-rc.4/security/egress/redirect-lab.json
.venv/bin/python infra/firewall/test_isolated.py --json \
  > evidence/v1.0.0-rc.4/security/egress/firewall-isolated.json
.venv/bin/python scripts/verify_network_enforcement.py
.venv/bin/python -m pytest -q tests/security
.venv/bin/python -m ruff check scripts/verify_openrouter_privacy.py \
  scripts/scan_secrets.py scripts/verify_network_enforcement.py \
  tests/security/test_openrouter_privacy.py
```
