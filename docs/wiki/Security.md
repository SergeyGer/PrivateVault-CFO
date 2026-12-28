# Security

> **v1.0.1 released (2026-12-28; tag `v1.0.1` → `3fbb526`; 14 verified assets; maintenance mode).** Owner accepted the individual CodeQL
> #9–12 false-positive dismissals; historical residual accepted (#34 open; no
> history/tag/signed-evidence change). CodeQL **0 open** (8 → 0: rc.3 helper retired from current branch, synthetic alerts 9–12 dismissed individually as false positives); Dependabot 0; secret scanning 0 with push protection; private vulnerability reporting enabled. See [security triage v1.0.1](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/security-triage-v1.0.1.md). The v1.0.0 sections below are historical baseline evidence.

> Threat model, defenses and residual risks: [Security & Threat Model](Security-and-Threat-Model).
> Historical v1.0.0 triage: 8 open CodeQL alerts (synthetic/test or rc.3 historical); v1.0.1 rescan: 0 open. See [security triage v1.0.1](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/security-triage-v1.0.1.md).

PrivateVault CFO treats privacy and security as testable controls, not claims.
The security lab (ST-01–ST-16) runs real components in temporary databases and
uses active egress probes for ST-09.

## Nightly CI fix (PR #38)

The scheduled Nightly run `52281166042` failed ST-07 because the web bundle was
not built. PR #38 adds Node 22 + `npm ci`/`npm run build`, Qdrant readiness and
separate mandatory integration/security steps; exit code 5 is no longer
allowed. Manual full `workflow_dispatch` run `52287979960`: all jobs success,
ST-07 PASS, 16/16 controls. No test disabled or criterion weakened.

## Controls (v1.0.0; rc.4 baseline evidence)

* **CodeQL final triage (v1.0.0):** 8 open alerts, all synthetic/test (9–12) or
  immutable rc.3 historical (3–6); **no open alert on release runtime code**;
  alerts 1/7/8/13 fixed/closed (egress-probe TLS, bootstrap-n8n logging/storage);
  2/22/23 reviewed false positives; 24 closed. See
  `docs/security-triage-v1.0.0.md`, Issue #18.
* **Network (read-only review, no changes):** UFW active, only SSH 22 public;
  app/DB/demo/LLM/UI loopback; Docker published ports loopback; internal
  networks; external-IP probes closed; demo no key/mock/demo mode; public
  demo/video tunnels ephemeral.
* **OpenRouter:** PV-1301 PASS (6 API/gateway-verified + 12 owner-attested);
  key-scoped only, no account-wide ZDR; residual USD 0.01252510 accepted;
  v2 sanitization deferred; no Management Key.

* **ST-01–ST-16: 16/16 PASS**, 0 FAIL/NOT_RUN/BLOCKED.
* **ST-09 active egress: 107/107** checks (17 read-only + 90 active) from all six
  private services; redirect lab 16/16; isolated nftables netns 8/8.
* **Host firewall is NOT applied** and no host change was made in rc.4.
  Enforcement here is Docker network isolation plus the egress proxy
  allowlist/source restriction. T09 remains a documented residual risk.
* Other controls exercised include malformed/oversized/scripted files, German
  formats and balance mismatch, concurrent reimport, auth/CSRF/cross-workspace,
  prompt injection, canary scans, CSP/local assets, demo guards and rate limits,
  provider timeout/429/503/circuit, FX, audit/policy tamper detection and the
  disclosure budget. Evidence: `evidence/v1.0.0-rc.4/security/`.

## Masking-salt rotation, reindex and backup cleanup

Production `MASKING_SALT` was rotated in rc.3 (fingerprints `033db5b2b7c5d3d8`
→ `50205bab5ed7b0dd`); target services recreated (Compose `restart` kept the old
env), 4/4 live tokens differ, default workspace 101 docs/210 chunks remasked,
Qdrant 1,165 points verified, audit chain valid 403→405, 4/4 IBAN identifier
hashes updated. In rc.4 the obsolete old-salt backup was validated (including an
isolated logical restore) and removed. **Residual:** historical artifacts with
pre-rotation tokens cannot be re-derived; do not reuse the old salt.

## N8N password rotation and secret scan

`N8N_OWNER_PASSWORD` was rotated and validated in rc.4 (fingerprints only;
`evidence/v1.0.0-rc.4/security/n8n_owner_password_rotation.json`). The rc.4
secret scan classified **190 findings with 0 real/suspected** (placeholders,
tests, synthetic corpus values, documentation examples). `.env` and
`.git-token` are ignored, untracked and absent from git history; `.git-token`
content is not read. No history rewrite was performed.

## Account-number detector

The standalone 8–9 digit detector rejects ratio numerators/denominators and bare
JSON number literals while retaining labelled/string matches. Frozen-corpus
bare/labelled recall 45/45, masking 45/45, 41 adversarial fixtures exact, non-PII
false positives 0/21. This explains the as-run repeat-2 `ACCOUNT_NUMBER` false
positives that the current-detector rescan reports as zero.

## OpenRouter project-key feature — PASS (PV-1301)

Application request config passes (allowlist, provider `azure`, `zdr=true`,
`data_collection=deny`, `allow_fallbacks=false`, prompt logging false, safety
retention false). The target inference key's effective `zdr_required` is **true
for all five groups** (API-verified 2026-12-25T08:49Z); paid and free training
are disabled; `/api/v1/models/user` returns exactly the two approved models,
canonical slugs match the public catalog, batch is absent and Azure routes are
available; the gateway key hash matches the target key/dashboard label.

The signed owner evidence (`attested_by=SergeyGer`,
`attested_at=2026-12-25T09:30:17.963Z`, `sha256:4e9022c98c4150c1`, all 8
confirmations supplied) confirms the dedicated `PrivateVault-CFO-Privacy`
guardrail in the existing Default Workspace (not workspace-wide default),
Safety Retention exceptions off (Google/OpenAI/All other), logging/Broadcast/
data-use discount off, prompt publication off, inheritance and exclusive
account/key use. Final read-only verification is **`ready_for_closure` /
`owner_attested_ready`**; PV-1301 is **PASS**. The rc.3 usage residual
USD 0.01252510 is reviewed and accepted as documented unresolved. Global account
privacy settings are unchanged; **no account-wide ZDR claim** is made.

Public-evidence audit: no full key public; binding identifiers (masked label,
workspace UUID, fingerprint) remain only in signed/verifier evidence; unsigned
drafts removed from the current tree; v2 hash-commitment proposal in
`docs/openrouter-public-evidence-sanitization.md` (owner re-sign required).
Release finalization security review: `docs/security-final-review.md` — four
requested CodeQL categories reviewed/fixed; no open alert remains in those rc.4
categories; 12 pre-existing alerts remain; read-only network review: UFW active
(only SSH 22 public), app/DB/demo/LLM/UI loopback-only, Docker published ports
loopback, internal networks; demo has no OpenRouter key/mock/demo mode.
Evidence: `evidence/v1.0.0-rc.4/security/openrouter_privacy.json`,
`openrouter_models.json`, `openrouter_usage_residual.json`,
`openrouter_privacy_owner_evidence.json` (signed), `final_review.json`; release gate:
[`docs/release-readiness-report.md`](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/release-readiness-report.md).

## References

* [docs/security-testing.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/security-testing.md)
* [docs/threat-model.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/threat-model.md)
* [docs/operations.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/operations.md)
* [Security controls evidence](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/evidence/v1.0.0-rc.4/security/summary.md)
