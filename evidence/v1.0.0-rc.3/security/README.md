# PrivateVault CFO rc.3 — security evidence

Generated on 2026-12-24 (UTC) against the running Compose project
`privatevault-cfo` (`docker-compose.yml` + `docker-compose.hybrid.yml`).
No secret values are stored in this directory; key identifiers are SHA-256
fingerprints only. The rc.2 evidence tree was preserved, except that one
ignored rc.2 log value was redacted (see below).

## Summary

| Area | Result | Evidence |
| --- | --- | --- |
| Security controls ST-01..ST-16 | **PASS 16 / FAIL 0 / NOT_RUN 0 / BLOCKED 0** | `controls.json`, `summary.md`, `controls.junit.xml` |
| ST-09 active egress matrix | **PASS 107/107** (17 read-only + 90 active) | `controls.json`, `egress/active-verifier.json` |
| Isolated redirect lab | **PASS 16/16** | `egress/redirect-lab.json` |
| Isolated nftables netns test | **PASS 8/8** | `egress/firewall-isolated.json` |
| Host firewall | **not applied** (`inet pvcfo_egress` absent) | `deployment_config.json`, `egress/firewall-isolated.json` |
| Release deployment config | source allowlist, internal networks, NAT-less edge, gateway allowlists recorded | `deployment_config.json` |
| OpenRouter account privacy | **FAIL / BLOCKED** | `openrouter_privacy.json` |
| Masking-salt rotation + reindex | **PASS** | `salt_rotation.json` |
| Secret scan | **PASS** after redaction (0 real/suspected remaining) | `secret_scan.json` |
| PII detector recall | **PASS** targets (account-number 45/45; non-PII FP 0/21) | `../metrics/pii_detector_recall.json` |

## OpenRouter account privacy — release blocker

The application request config passes: model allowlist
`openai/gpt-4.1-mini,openai/gpt-4.1-nano`, provider `azure`, `zdr=true`,
`data_collection=deny`, `allow_fallbacks=false`, `require_parameters=true`.
Fail-closed tests are in `tests/security/test_openrouter_privacy.py`.

The account-side verification is **not compliant**:

* `OPENROUTER_MANAGEMENT_KEY` is absent and key/guardrail fields are blocked.
* The non-management `GET /api/v1/key` response shows
  `data_policy.zdr_required=false` for all groups (`anthropic`, `google`,
  `openai`, `xai`, `other`) and `free_model_training_disabled=false`
  (`paid_model_training_disabled=true`).
* Guardrail assignment, `allow_safety_retention_google`,
  `allow_safety_retention_other`, credits and the management allowlist are
  blocked until the management key is supplied.
* Prompt logging is not exposed by the API and remains `not_verifiable`; an
  owner attestation is required.

Exact owner actions are in the JSON `owner_actions` field: add the management
key, set ZDR required for all groups, confirm both Safety Retention flags are
false on the assigned guardrail, confirm the exact model/provider allowlist,
disable training for prompt data, and attest prompt logging is disabled.

## Masking-salt rotation

The production `.env` `MASKING_SALT` was rotated atomically (mode 0600, ignored
backup under `data/backups/env/`); only hashes are recorded:

* fingerprint before `033db5b2b7c5d3d8` -> after `50205bab5ed7b0dd`
  (length 48 -> 64);
* live masking API tokens differ for 4/4 identical samples;
* workspace `default`: 101/101 documents remasked, 210 chunks, 0 fallback
  rechunks; Qdrant collection `pvcfo_chunks_v1` rebuilt and verified at 1,165
  points;
* audit chain valid before (403 events) and after (405 events, two sanitized
  `security.masking_salt_rotated` events);
* 4/4 salt-bound account identifier hashes updated (0 unresolved; two matched
  uniquely by kind+suffix because live subtype text differed from the corpus).

Compose `restart` did not reload the new env; `masking-api`, `privacy-gateway`
and `api` were recreated with `up -d --no-build`. The public demo stack was not
touched.

## Secret scan and remediation

`scripts/scan_secrets.py` used gitleaks 8.24.2 (history, `--log-opts=--all`) and
custom rules over history, the tracked/untracked tree, logs, evidence and tests.
`.env` and `.git-token` are ignored, untracked and absent from git history;
`.git-token` content was never read.

Final scan: 5 commits, 1,714 current files scanned, 0 real/suspected findings.
The 126 deduplicated findings are 55 placeholders, 28 test fixtures, 40
synthetic-corpus values and 3 documentation examples. gitleaks produced 938 raw
history matches, mostly synthetic corpus values.

One active secret was found during the scan in the **ignored** file
`evidence/v1.0.0-rc.2/security/logs/stdout.log`: the active
`N8N_OWNER_PASSWORD`. It was not in git history or the tracked tree. The value
was replaced in place with `[REDACTED_SECRET]`; no history rewrite was needed.
The owner should rotate `N8N_OWNER_PASSWORD` as a precaution.

## Account-number detection

`pvcfo/masking/detectors.py` now detects 8–9 digit standalone account-number
canaries with date/amount/reference/IBAN/card guards. The rc.3 metrics report
records:

* frozen corpus account-number recall 45/45 bare and 45/45 labelled, masking
  45/45;
* adversarial fixtures: 41 cases, 100% exact, non-PII false-positive rate 0/21;
* seeded canary recall 1.0; structured PII recall 1.0.

Bare numeric identifiers are inherently ambiguous; the detector intentionally
over-masks some ambiguous values rather than risk an unmasked canary.

## Network enforcement

The rc.3 run verifies:

* only `pvcfo-egress-proxy` is attached to the non-internal `egress-net`;
* backend containers are on the internal `pvcfo-net` only; `port-relay` is on
  the NAT-less `pvcfo-edge`;
* egress source allowlist `pvcfo-privacy-gateway,pvcfo-api,pvcfo-market-data`;
* destination allowlist `api.deepseek.com,openrouter.ai` plus
  `www.ecb.europa.eu`;
* direct DNS/HTTPS/IPv4/IPv6, proxy CONNECT denies, plain-HTTP and source
  restriction checks all pass (107/107 in the active matrix);
* isolated redirect and firewall namespace labs pass; **host firewall rules
  are not applied** on the shared VPS and were not modified.

## Reproduce

```bash
.venv/bin/python scripts/run_security_controls.py
.venv/bin/python scripts/verify_openrouter_privacy.py
.venv/bin/python scripts/scan_secrets.py --gitleaks /tmp/gitleaks
.venv/bin/python scripts/evaluate_pii_detection.py
PVC_FO_RELEASE=v1.0.0-rc.3 .venv/bin/python infra/scripts/verify_egress_matrix.py --active --json
.venv/bin/python infra/scripts/run_isolated_egress_lab.py --json
.venv/bin/python infra/firewall/test_isolated.py --json
```

Note: `verify_openrouter_privacy.py` exits non-zero while the account is
noncompliant or the management key is absent.
