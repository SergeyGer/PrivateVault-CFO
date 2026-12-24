# Security

PrivateVault CFO treats privacy and security as testable controls, not claims.
The security lab (ST-01–ST-16) runs real components in temporary databases and
uses active egress probes for ST-09.

## Controls (rc.3)

* **ST-01–ST-16: 16/16 PASS**, 0 FAIL/NOT_RUN/BLOCKED.
* **ST-09 active egress: 107/107** checks (17 read-only + 90 active) from all six
  private services; redirect lab 16/16; isolated nftables netns 8/8.
* **Host firewall is NOT applied.** Enforcement here is Docker network
  isolation plus the egress proxy allowlist/source restriction. T09 remains a
  documented residual risk.
* Other controls exercised include malformed/oversized/scripted files, German
  formats and balance mismatch, concurrent reimport, auth/CSRF/cross-workspace,
  prompt injection, canary scans, CSP/local assets, demo guards and rate limits,
  provider timeout/429/503/circuit, FX, audit/policy tamper detection and the
  disclosure budget.

## Masking-salt rotation and reindex

Production `MASKING_SALT` rotated (fingerprints `033db5b2b7c5d3d8` →
`50205bab5ed7b0dd`); target services recreated (Compose `restart` kept the old
env), 4/4 live tokens differ, default workspace 101 docs/210 chunks remasked,
Qdrant 1,165 points verified, audit chain valid 403→405, 4/4 IBAN identifier
hashes updated. The old-salt backup remains ignored with mode 0600. **Residual:**
do not reuse it; rotate `N8N_OWNER_PASSWORD`.

## Secret scan

Final scan classified 126 findings as placeholder/test/synthetic and **0
real/suspected**. `.env` and `.git-token` are ignored, untracked and absent from
git history. One active `N8N_OWNER_PASSWORD` was found in an ignored rc.2
stdout log, redacted and not in git; the owner should rotate it. No history
rewrite was performed.

## Account-number detector

The standalone 8–9 digit detector now rejects ratio numerators/denominators and
bare JSON number literals while retaining labelled/string matches. Frozen-corpus
bare/labelled recall 45/45, masking 45/45, 41 adversarial fixtures exact, non-PII
false positives 0/21. This explains the as-run repeat-2 `ACCOUNT_NUMBER` false
positives that the current-detector rescan reports as zero.

## OpenRouter account/ZDR — FAIL/BLOCKED

Application request config passes (allowlist, provider `azure`, `zdr=true`,
`data_collection=deny`, `allow_fallbacks=false`, prompt logging false, safety
retention false). Account verification does not: the management key is absent,
and the non-management key info reports `zdr_required=false` and
`free_model_training_disabled=false`. **No ZDR-only claim.** Owner actions:
add `OPENROUTER_MANAGEMENT_KEY`, enable ZDR for all account groups, confirm both
Safety Retention flags are false, confirm the exact model allowlist/provider,
disable training, and attest prompt logging/observability is off. Evidence:
`evidence/v1.0.0-rc.3/security/openrouter_privacy.json`.

## References

* [docs/security-testing.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/security-testing.md)
* [docs/threat-model.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/threat-model.md)
* [docs/operations.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/operations.md)
* [Security controls evidence](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/evidence/v1.0.0-rc.3/security/summary.md)
