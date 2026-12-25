# OpenRouter project-key ZDR — owner actions and verification runbook (PV-1202/PV-1301)

**Status: COMPLETED (2026-12-25).** PV-1202/PV-1301 are **READY_FOR_CLOSURE / PASS**:
signed owner evidence was verified read-only with no Management Key and no paid
calls, and all 18 mandatory checks are `pass` or `owner_attested`. No account-wide
ZDR claim is made; the guarantee is the dedicated PrivateVault CFO project key
and its guardrail only.

## Final verified state

| Item | Value | Verification |
| --- | --- | --- |
| Target key | fingerprint `sha256:33b83cae96d67710`; masked label and workspace ID are binding identifiers recorded in the signed owner evidence; standard inference key | `GET /api/v1/key` 2026-12-25T08:47:26Z |
| Effective ZDR | true for Anthropic, OpenAI, Google, xAI, Other | `GET /api/v1/key` |
| Training | paid and free training disabled | `GET /api/v1/key` |
| Usage / limit | USD 4.16545738 / USD 30 weekly; daily 0; no spend since rc.3 | `GET /api/v1/key` |
| Guardrail | `PrivateVault-CFO-Privacy`, assigned directly to target key, not workspace default | owner-attested (signed) |
| Safety Retention | Google, OpenAI, All other models: off | owner-attested (signed) |
| Logging / Broadcast / data-use discount | off / no active recipients / off | owner-attested (signed) |
| Prompt publication | off | owner-attested (signed) |
| Models / provider | GPT-4.1 Mini + Nano; Azure only; batch excluded | `/models/user`: exactly 2; canonical slugs match; Azure routes available; provider allowlist owner-attested + app config |
| Inheritance | account ZDR false; guardrail ZDR true; effective true; account Safety Retention defaults true; guardrail false; effective false; ZDR OR / retention AND / allowlists intersect | owner-attested (signed) |
| Key exclusivity | key and account exclusive to PrivateVault CFO; no other consumers | owner-confirmed; gateway hash only in `pvcfo-privacy-gateway`; API cannot prove external absence |
| Residual | USD 0.01252510 reviewed and accepted as documented unresolved; origin not established; no extra spend since rc.3 | `docs/openrouter-usage-residual.md` |
| Management Key | not provided and not needed for this path | verified absent |

Owner evidence: `evidence/v1.0.0-rc.4/security/openrouter_privacy_owner_evidence.json`
(`attested_by=SergeyGer`, `attested_at=2026-12-25T09:30:17.963Z`, fingerprint
`sha256:4e9022c98c4150c1`). The agent did not sign it.

## Final verification run (read-only; no inference, no paid calls)

```bash
.venv/bin/python scripts/verify_openrouter_privacy.py \
  --guardrail-name "PrivateVault-CFO-Privacy" \
  --owner-evidence evidence/v1.0.0-rc.4/security/openrouter_privacy_owner_evidence.json \
  --output evidence/v1.0.0-rc.4/security/openrouter_privacy.json

.venv/bin/python scripts/verify_openrouter_models.py \
  --owner-evidence evidence/v1.0.0-rc.4/security/openrouter_privacy_owner_evidence.json \
  --output evidence/v1.0.0-rc.4/security/openrouter_models.json
```

Result: policy `verdict=ready_for_closure`, `verdict_class=owner_attested_ready`,
`pv1202_status=READY_FOR_CLOSURE`, 18/18 mandatory checks pass or
owner-attested, 0 unconfirmed, 0 conflicts, exit 0; models PASS. The verifier
never calls `/credits`, the per-key assignment GET, or inference endpoints; no
Management Key was used.

## Method and rules (retained for audit)

1. Target-key scoped only; no account-wide ZDR claim; global account privacy
   unchanged (owner-confirmed).
2. Workspace defaults can only narrow; other-project guardrails are ignored and
   never used to prove the PrivateVault CFO policy.
3. The dedicated target-key policy itself must require ZDR all five groups.
4. Effective ZDR = strictest applicable layer (account OR guardrail/request);
   Safety Retention allowed only if all layers allow it (account AND guardrail);
   allowlists intersect.
5. Owner evidence is labelled `owner_attested` and can never override an API
   failure; API/gateway checks remain independently verified.
6. Only the sanitized path was used; no Management Key was requested or
   provided. If one is ever used: workspace-scoped Custom, Guardrails Read Only
   + API keys Read Only, no Billing/Workspaces/org/write grants, short expiry,
   ephemeral env only, revoke immediately; never call the per-key assignment
   GET route.

## Remaining limitations

* No account-wide ZDR claim; global account settings were not verified
  independently.
* Safety Retention, logging, publication, inheritance and guardrail scope are
  owner-attested, not independently API-verified (no Management Key).
* Key exclusivity is owner-confirmed and consistent with gateway/usage evidence
  but cannot be proven absent external use by the key-scoped API.
* Residual USD 0.01252510 remains unattributed; owner accepted it as documented
  unresolved for this release. Provider billing/Activity evidence would be
  required to attribute it precisely.
* The owner must separately approve `v1.0.0`; a fresh provenance run on the
  final commit is required before a `v1.0.0` tag.

Evidence: `openrouter_privacy.json`, `openrouter_privacy.md`,
`openrouter_models.json`, `openrouter_usage_residual.json`,
`openrouter_privacy_owner_evidence.json` (signed); `docs/release-readiness-report.md`.
Unsigned working drafts/templates were removed from the current public tree to
minimize operational identifiers (they remain in git history); see
`docs/openrouter-public-evidence-sanitization.md`.
