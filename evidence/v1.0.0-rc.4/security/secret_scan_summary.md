# Secret exposure scan summary — rc.4

**Verdict: PASS** — 0 real/suspected findings. Evidence:
`secret_scan.json` (metadata only; no values stored).

Scope: 7 git commits, 1,968 tracked files, 42 untracked non-ignored files,
1,971 current files, plus evidence/logs/test fixtures. gitleaks 8.24.2
produced 1,183 raw history matches; custom rules supplement provider tokens,
assignments, `MASKING_SALT` and bearer tokens.

* `.env` and `.git-token` are ignored, untracked and absent from git history.
  `.git-token` content was never read; `.env` values were used only as
  in-memory fingerprints.
* 160 deduplicated findings, all non-secret: 57 placeholder, 66 synthetic
  corpus value, 32 test fixture, 5 documentation example.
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
