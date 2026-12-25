# Secret exposure scan summary — rc.4

**Verdict: PASS** — 0 real/suspected findings. Evidence:
`secret_scan.json` (metadata only; no values stored).

Scope: 17 git commits, 2,298 tracked files, 2 untracked non-ignored files (the
new closure evidence files, committed immediately after), 2,272 current files,
plus evidence/logs/test fixtures. gitleaks 8.24.2 produced 1,413 raw history
matches; custom rules supplement provider tokens, assignments, `MASKING_SALT`
and bearer tokens. History findings whose old line numbers no longer match the
current evidence file are still classified field-bound `integrity_hash` when
the same SHA-256 digest is present in a `sha256`/`keys_sha256` field there.

* `.env` and `.git-token` are ignored, untracked and absent from git history.
  `.git-token` content was never read; `.env` values were used only as
  in-memory fingerprints.
* 190 deduplicated findings, all non-secret: 61 placeholder, 86 synthetic
  corpus value, 34 test fixture, 5 documentation example, 4 integrity hash.
* Classification now treats the synthetic account-key pattern
  (`P07-fx-gbp`-style) and acceptance run/document keys
  (`acceptance-<run>-<uuid>`-style) as non-secret identifiers. This removes
  generic-api-key false positives on JSON field names (`account_key`, `key`)
  without suppressing known provider tokens or active `.env` values.
* The earlier exposed `N8N_OWNER_PASSWORD` was rotated in rc.4 (see
  `n8n_owner_password_rotation.json`); the obsolete `.env` salt backup was
  removed (see `salt_backup_cleanup.json`). No history rewrite was required.

Limitations: rule-based scanning cannot prove the absence of an unknown secret
outside its rules; test/documentation paths can still contain a real credential
that differs from active `.env` values and would need manual review.
