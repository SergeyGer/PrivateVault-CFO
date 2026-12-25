# OpenRouter project-key privacy — rc.4 evidence

**Verdict: BLOCKED (unverified owner checks; API checks pass).**
**PV-1202 status: BLOCKED. No account-wide ZDR claim.**

Scope is the **PrivateVault CFO inference API key and its dedicated Guardrail
Policy only**. Global account privacy settings are not changed and are not
claimed to be account-wide ZDR.

Evidence: `openrouter_privacy.json` (API-only run at 2026-12-25T08:49:32Z;
`--guardrail-name "PrivateVault-CFO-Privacy"`, no Management Key, no paid
calls), `openrouter_models.json` (models/Azure/canonical mapping),
`openrouter_usage_residual.json`, `openrouter_privacy_owner_evidence.DRAFT_03.json`
(unsigned owner attestation), `docs/pv-1301-owner-confirmation.md`.
Runbook: `docs/openrouter-zdr-owner-actions.md`.

## Effective target-key observation

Read-only `GET /api/v1/key` (target inference key only; no inference):

- masked label `sk-or-v1-9eb...e54`; fingerprint `sha256:33b83cae96d67710`;
  workspace `440802ba-bfcf-56c7-8d11-854f0a2704ee`;
- standard inference key (`is_management_key=false`); limit USD 30 weekly, usage
  USD 4.16545738, daily usage 0; **no additional spend since rc.3**;
- `data_policy.zdr_required` = **true for Anthropic, OpenAI, Google, xAI and
  Other** (previous 06:48Z/08:09Z checks were false for all five);
- `paid_model_training_disabled=true`, `free_model_training_disabled=true`
  (free training changed to disabled after the dedicated guardrail was saved);
- `OPENROUTER_MANAGEMENT_KEY` is **absent**; no Management API call was made.

API/gateway-verified checks: application request config (ZDR, deny data
collection, no fallbacks, strict schema, prompt logging off), target-key
identity, effective ZDR all five groups, paid/free training disabled, key budget,
gateway key hash matching the target key/dashboard label (target key appears
only in `pvcfo-privacy-gateway`), and allowed-model availability.

Owner-attested checks (not exposed by the target-key API without a Management
Key): dedicated guardrail assignment/scope and "not workspace default",
workspace scope/global-unchanged, Safety Retention exceptions for Google/OpenAI/
Other, OpenRouter use of inputs/outputs, prompt publication, logging/Broadcast,
inheritance reasoning and key exclusivity. The owner evidence is **unsigned**;
8 confirmations remain (see `docs/pv-1301-owner-confirmation.md`). Owner
evidence cannot override API values; audit and noncompliance checks are
separate. The unsigned dry-run shows all 18 checks would be confirmed with no
conflicts once the 8 items are confirmed and signed.

## Models and Azure availability

`/api/v1/models/user` returns exactly `openai/gpt-4.1-mini` and
`openai/gpt-4.1-nano` (no `:batch` or aliases). Public catalog confirms:
`openai/gpt-4.1-mini` → `openai/gpt-4.1-mini-2025-04-14`,
`openai/gpt-4.1-nano` → `openai/gpt-4.1-nano-2025-04-14`;
`openai/gpt-4.1-mini:batch` exists publicly but is absent from the key
allowlist. Azure endpoints are available for both models (`status=0`,
`uptime_last_30m=100`). Provider allowlist `azure` is owner-attested and also
enforced by the application request configuration. Privacy requirements were
not loosened to obtain availability.

## Usage residual

The rc.3 usage residual **USD 0.01252510** remains unattributed; it was reviewed
and documented in `docs/openrouter-usage-residual.md` without paid calls. The
owner's key-exclusivity confirmation does not establish the residual's origin.
See that document for facts, possible causes and what provider-side evidence
would resolve it.

## Current gate state

`openrouter_privacy.json` has `verdict=blocked`, `verdict_class=unverified`,
`pv1202_status=BLOCKED`, 12 mandatory checks unconfirmed (all owner-attestable;
no API noncompliance). After the owner signs the final attestation, rerun:

```bash
.venv/bin/python scripts/verify_openrouter_privacy.py \
  --guardrail-name "PrivateVault-CFO-Privacy" \
  --owner-evidence evidence/v1.0.0-rc.4/security/openrouter_privacy_owner_evidence.json \
  --output evidence/v1.0.0-rc.4/security/openrouter_privacy.json
```

Expected: `ready_for_closure` / `owner_attested_ready`; owner-attested labels
preserved; no account-wide ZDR claim.
