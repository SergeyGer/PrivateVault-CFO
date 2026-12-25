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
| OpenRouter project-key privacy | **PASS/READY_FOR_CLOSURE** (signed owner evidence verified; effective ZDR true all five; owner-attested checks labelled) | `openrouter_privacy.json`, `openrouter_models.json`, `openrouter_usage_residual.json` |
| n8n owner password rotation | **PASS** | `n8n_owner_password_rotation.json` |
| Obsolete masking-salt backup cleanup | **PASS** (backup removed; DB/Qdrant/audit validated; isolated restore passed) | `salt_backup_cleanup.json` |
| Secret exposure scan | **PASS** (0 real/suspected; 190 classified findings) | `secret_scan.json` |
| Security tests | **PASS** (30 tests) | `/tmp` output; rerun command below |
| Ruff on changed security files | **PASS** | rerun command below |

## OpenRouter project-key privacy — PASS (ready_for_closure)

**PV-1202/PV-1301: READY_FOR_CLOSURE / PASS. Guarantee scope: PrivateVault CFO
inference API key and its dedicated guardrail only — no account-wide ZDR
claim.** Global account privacy settings are unchanged (owner-confirmed).

Final read-only verification (2026-12-25T09:39:47Z; `--guardrail-name
"PrivateVault-CFO-Privacy"`; signed owner evidence; no Management Key, no
inference/paid calls; exit 0): `verdict=ready_for_closure`,
`verdict_class=owner_attested_ready`, `pv1202_status=READY_FOR_CLOSURE`, 18/18
mandatory checks pass or owner-attested, 0 unconfirmed, 0 conflicts. Owner
evidence: `openrouter_privacy_owner_evidence.json`, `attested_by=SergeyGer`,
`attested_at=2026-12-25T09:30:17.963Z`, fingerprint
`sha256:4e9022c98c4150c1`. Unsigned working drafts/templates were removed from
the current tree to minimize operational identifiers
(`docs/openrouter-public-evidence-sanitization.md`); git history retains them.

API/gateway-verified (6): application request config (models
`openai/gpt-4.1-mini,openai/gpt-4.1-nano`; provider `azure`; ZDR; data
collection deny; no fallbacks; prompt logging off; safety retention off);
target identity (fingerprint `sha256:33b83cae96d67710`; masked label/workspace
are binding identifiers in the signed evidence; standard inference key); effective
`data_policy.zdr_required` **true all five groups**; `paid_model_training_disabled=true`
and `free_model_training_disabled=true`; budget/usage USD 4.16545738 / limit USD
30 weekly / daily 0 (no additional spend since rc.3); runtime key hash only in
`pvcfo-privacy-gateway` (14 containers scanned).

Models (`openrouter_models.json`, PASS): `/api/v1/models/user` returns exactly
the two approved IDs; canonical slugs `...-2025-04-14` match the public catalog;
`openai/gpt-4.1-mini:batch` exists publicly but is absent from the key allowlist;
Azure routes available for both (`status=0`, `uptime_last_30m=100`); privacy
requirements not loosened.

Owner-attested (12, labelled): dedicated `PrivateVault-CFO-Privacy` guardrail
in the Default Workspace assigned directly to the key (not workspace default);
key-only scope/global unchanged; Safety Retention exceptions Google, OpenAI and
All other off; guardrail ZDR all five; input/output logging off; OpenRouter use
of inputs/outputs off; no active Broadcast forwarding; free-model prompt
publication off; allowlists; inheritance (account ZDR false, guardrail true,
effective true; account Safety Retention defaults true, guardrail false,
effective false; ZDR OR / retention AND); exclusive account/key use. Owner
decisions: account and key exclusively PrivateVault CFO; residual
USD 0.01252510 accepted as documented unresolved (origin not established; no
further investigation for this release); ZDR policy applies to the dedicated
project key; Management Key not provided.

Residual: `openrouter_usage_residual.json`, `docs/openrouter-usage-residual.md`.
No account-wide claim. Runbook/evidence:
`docs/openrouter-zdr-owner-actions.md`, `docs/pv-1301-owner-confirmation.md`,
`docs/release-readiness-report.md`, `openrouter_privacy.json`,
`openrouter_privacy.md`, `openrouter_models.json`.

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

* 190 findings, **0 real/suspected**: 61 placeholder, 86 synthetic corpus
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
  --workspace-id <workspace-id-from-signed-evidence> \
  --key-fingerprint sha256:33b83cae96d67710 \
  --key-label "<masked-label-from-signed-evidence>"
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
