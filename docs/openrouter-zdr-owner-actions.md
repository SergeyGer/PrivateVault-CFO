# OpenRouter ZDR-only owner actions for the PrivateVault CFO key (PV-1202)

This runbook records the owner's **2026-12-25 clarification**: OpenRouter will
use a **separate Guardrail Policy for the PrivateVault CFO API key inside the
existing Default Workspace**. Global account privacy settings are **not** being
changed; the account may be used by other projects.

The guarantee under evaluation is therefore **project-key-only ZDR**. This repo
must not claim account-wide ZDR. The supporting evidence is
`evidence/v1.0.0-rc.4/security/openrouter_privacy.json`; the fill-in template is
`evidence/v1.0.0-rc.4/security/openrouter_privacy_owner_evidence.json`.

References:

- [Fine-Grained Management Keys](https://openrouter.ai/docs/guides/overview/auth/fine-grained-management-keys)
- [Guardrail Policies](https://openrouter.ai/docs/guides/features/guardrails/policies)
- [Management API Keys](https://openrouter.ai/docs/guides/overview/auth/management-api-keys)
- [Zero Data Retention / per-model-group enforcement](https://openrouter.ai/docs/guides/features/zdr)
- [Guardrails and Safety Retention](https://openrouter.ai/docs/guides/features/guardrails)
- [Data collection and logging](https://openrouter.ai/docs/guides/privacy/data-collection)

## Current status: BLOCKED

Re-fetched from the target inference key's read-only `GET /api/v1/key` at the
rc.4 evidence run (2026-12-25, UTC; see the evidence JSON for the exact
`generated_at`):

| Observation | Current value |
| --- | --- |
| Target key fingerprint | `sha256:33b83cae96d67710` |
| Target key masked label | `sk-or-v1-9eb...e54` |
| Target key workspace | `440802ba-bfcf-56c7-8d11-854f0a2704ee` (the existing Default Workspace, per owner) |
| Key type | standard inference key (`is_management_key=false`) |
| Key limit / reset | USD 30, weekly (`limit_remaining=25.83454262`) |
| Key usage | USD 4.16545738 (`usage_daily=0`) |
| `data_policy.zdr_required` | **false** for Anthropic, OpenAI, Google, SpaceXSI/xAI and Other |
| `paid_model_training_disabled` | true |
| `free_model_training_disabled` | false (approved app allowlist is paid-only, so this is not by itself a routed-model failure) |
| `OPENROUTER_MANAGEMENT_KEY` in the repo `.env` | absent |

**Target-key effective ZDR is not required for any model group.** This is
`observed_noncompliance`, not merely an unverified owner setting. PV-1202 MUST
remain **BLOCKED**; the verifier will not emit a passing verdict from owner
evidence while this API fact stays false.

The current report also records the separate, unverified owner-only facts:
dedicated guardrail assignment, Safety Retention exclusion, training and
prompt-publication settings, observability logging, exact allowlist
confirmation, key exclusivity, and inheritance reasoning. None may be assumed
from the current API response.

## Scope and inheritance rules

The verifier is target-key scoped and never aggregates every guardrail in the
account.

1. **Account privacy settings** are shared and remain untouched. The verifier
   does not read them independently through the target-key endpoint and does not
   claim account-wide ZDR. Owner evidence records the account layer for the
   inheritance explanation.
2. **Workspace default guardrails** can only narrow, not loosen, the target
   policy. A workspace default belonging to another project is recorded as
   ignored and is never used to prove the PrivateVault CFO policy.
3. **Target-key guardrail(s)** are selected when assigned to the target key by
   key hash, masked label, or key id. A workspace default is considered only
   when it is explicitly named/designated for PrivateVault CFO. The required
   arrangement is a separate **PrivateVault CFO** policy assigned directly to
   the key, not a workspace-wide default.
4. **Effective key policy** is the read-only `GET /api/v1/key` observation for
   the target inference key. It is authoritative for the target key. If it
   reports any ZDR group false, that is noncompliance and cannot be overridden
   by an attestation.
5. **Combination / strictest-wins:** ZDR is enforced if any applicable layer
   (account, workspace/guardrail, key effective, request) requires it;
   Safety Retention is excluded if the strictest applicable choice is
   ZDR-only; model/provider allowlists intersect; training and prompt
   publication can only be tightened by a guardrail. The verifier requires the
   selected guardrail layer itself to enforce ZDR for all five groups
   (`guardrail_zdr_required`) in addition to the target-key effective flags.
   That prevents an account-wide ZDR setting from being mistaken for the
   project-key guarantee.
6. **Other-project guardrails** are excluded. Selection logic and the resulting
   ignored list are recorded under `guardrail_resolution` and `policy_layers`
   in the evidence JSON.

The application request path already enforces `zdr=true`,
`data_collection=deny`, `allow_fallbacks=false`, `require_parameters=true`, and
provider `only=["azure"]`; this is checked separately and does not replace the
key/guardrail requirement.

## Exact owner UI actions

Do not change account-wide **Settings > Privacy**. Do not edit or delete
guardrails belonging to other projects. Do not make the PrivateVault CFO policy
a workspace-wide default.

### 1. Create or edit the dedicated Guardrail Policy

1. Sign in as an owner/admin for the Default Workspace. Open
   <https://openrouter.ai/workspaces/default/guardrails>.
2. Under **Guardrails**, choose the model/provider access policy section
   (**Guardrail Policies**; older UI: **New Guardrail**). Create a new policy,
   or edit the existing policy intended for this key, and name it exactly
   **`PrivateVault CFO`**. If the UI calls it "Model & provider access", use
   that policy type. Do not select "Make workspace default".
3. Set:
   - **Model allowlist:** exactly `openai/gpt-4.1-mini` and
     `openai/gpt-4.1-nano`. Do not leave it empty (empty means all models).
   - **Provider allowlist:** exactly `azure`.
   - **Zero Data Retention:** required for **all five groups**: Anthropic,
     OpenAI, Google, SpaceXSI/xAI, and Other.
   - **Safety Retention:** **ZDR only** for Google and for all other models;
     for OpenAI choose ZDR-only or leave it following "other" as the UI
     permits. It must not allow Safety Retention for any group. In the API the
     fields are `allow_safety_retention_google=false`,
     `allow_safety_retention_other=false`, and
     `allow_safety_retention_openai=false`.
   - **Training:** disable paid-model training and free-model training.
     (`enable_paid_model_training=false`, `enable_free_model_training=false`.)
   - **Prompt publication:** disable free-model prompt publication
     (`enable_free_model_publication=false`).
4. Save the policy. A policy that is created but not assigned enforces nothing.

### 2. Assign it to the exact inference key

1. In the Default Workspace, open **Guardrails > Assignments** (or the key's
   own Guardrails/Policy assignment view).
2. Find the target API key using the masked label `sk-or-v1-9eb...e54` and the
   workspace/name. Assign the **PrivateVault CFO** model/provider access policy
   **directly to that key**. Remove any other model-access policy from this key
   if the UI permits only one; do not change assignments for other keys.
3. Confirm this policy is not the workspace default and does not cover other
   projects' keys.
4. Do not edit global account privacy, member policies, or unrelated guardrails.

### 3. Logging and content-use controls

These are workspace-level controls and are not changed by the key guardrail:

1. Open the Default Workspace **Observability** page
   (<https://openrouter.ai/workspaces/default/observability>). Turn
   **Input & output logging** **off** (`Disabled`). If a sampling rate is
   shown, it must be off, not partial.
2. Open the Default Workspace **Settings > Budgets & data**
   (<https://openrouter.ai/workspaces/default/settings>) and turn the
   **1% data discount / OpenRouter Use of Inputs/Outputs** switch **off**.
   Do not change the account-wide "allow 1% data discount in workspaces"
   setting if that setting is shared; the workspace switch must be off.
3. Confirm **Broadcast** has no active destinations forwarding this
   workspace's traces. Do not add one while verifying.
4. These are not account-wide privacy changes; record them in the owner
   evidence as workspace controls.

### 4. Verify and rerun

The policy flags must reach the target key's effective `/api/v1/key` response.
Only read-only calls are made; no inference request is sent.

```bash
# Refresh the target-key effective policy and evidence (no management key needed)
.venv/bin/python scripts/verify_openrouter_privacy.py \
  --guardrail-name "PrivateVault CFO" \
  --workspace-id 440802ba-bfcf-56c7-8d11-854f0a2704ee \
  --key-fingerprint sha256:33b83cae96d67710 \
  --key-label "sk-or-v1-9eb...e54"

# Optional: include the filled, sanitized owner evidence
.venv/bin/python scripts/verify_openrouter_privacy.py \
  --guardrail-name "PrivateVault CFO" \
  --workspace-id 440802ba-bfcf-56c7-8d11-854f0a2704ee \
  --key-fingerprint sha256:33b83cae96d67710 \
  --key-label "sk-or-v1-9eb...e54" \
  --owner-evidence evidence/v1.0.0-rc.4/security/openrouter_privacy_owner_evidence.json
```

Before the owner actions are complete the expected result is `blocked` with
`verdict_class=observed_noncompliance` and exit code `2`. The expected end state
is `pv1202_status=READY_FOR_CLOSURE`, not an account-wide ZDR claim; release
ownership still closes PV-1202. If the target-key ZDR flags stay false, do not
treat owner evidence as a substitute and do not close PV-1202.

## Verification checklist

- [ ] Default Workspace Guardrails contains exactly one dedicated
      **PrivateVault CFO** model/provider access policy for this key.
- [ ] That policy is assigned directly to the key identified by masked label
      `sk-or-v1-9eb...e54` (and fingerprint `sha256:33b83cae96d67710`).
- [ ] Policy is not the workspace default and does not cover other projects.
- [ ] ZDR required for Anthropic, OpenAI, Google, SpaceXSI/xAI, Other.
- [ ] Safety Retention excluded for Google, other (and OpenAI if shown).
- [ ] Both paid and free model training disabled; prompt publication disabled.
- [ ] Model allowlist exactly `openai/gpt-4.1-mini`, `openai/gpt-4.1-nano`;
      provider allowlist exactly `azure`.
- [ ] Workspace Observability input/output logging off; 1% data discount off;
      no Broadcast destinations.
- [ ] No fallback and data collection deny still present in the application
      request config.
- [ ] `GET /api/v1/key` now reports `zdr_required` true for all five groups and
      the evidence JSON reflects it.
- [ ] Owner evidence is complete, sanitized, fresh, bound to the target key and
      reports key exclusivity; it is labelled `owner_attested`, not `verified`.
- [ ] Global account privacy was not changed and no other-project guardrail was
      edited.
- [ ] PV-1202 remains BLOCKED until every mandatory check is confirmed; the
      script never emits an account-wide ZDR claim.

## Sanitized owner evidence

Use the template at
`evidence/v1.0.0-rc.4/security/openrouter_privacy_owner_evidence.json` and save
the completed copy outside the repo (for example an ignored
`data/owner-evidence/openrouter-zdr-rc4.json`) before passing it with
`--owner-evidence`. Do not commit screenshots containing email addresses,
user/org/workspace identifiers, credit balances, API key values, passwords,
cookies, or recovery codes. Redact or crop those fields.

Required claims (`schema_version=2.0`, all twelve claims required):

| Claim | Fields | Why |
| --- | --- | --- |
| `target_key` | `fingerprint`, `masked_label`, `workspace_id`, `is_management_key=false` | Binds the attestation to the exact key; a mismatch invalidates it. |
| `guardrail` | `name=PrivateVault CFO`, `workspace_id`, `assigned_to_target_key=true`, `is_workspace_default=false`, `assignment_method` | Proves the dedicated key assignment when management API access is not used. |
| `workspace` | `workspace_id`, `guardrail_scope=api_key`, `account_global_privacy_changed=false` | Records key-only scope and that global privacy was not modified. |
| `effective_zdr` | `zdr_required` true for all five groups | Confirms the API-observed effective flags; cannot override an API false. |
| `safety_retention` | `allow_safety_retention_google=false`, `allow_safety_retention_other=false`, `allow_safety_retention_openai=false` | Safety Retention endpoints excluded. |
| `prompt_logging` | `private_input_output_logging=false`, `openrouter_use_of_inputs_outputs=false`; optional `broadcast_forwarding_enabled=false` | Prompt/response observability and 1% data use off; no Broadcast forwarding. |
| `prompt_publication` | `enable_free_model_publication=false` | No prompt publication. |
| `allowlist` | exact model and provider lists | Approved routing only. |
| `fallback` | `allow_fallbacks=false`, `zdr=true`, `data_collection=deny` | Request path no-fallback/no-collection. |
| `training` | `enable_paid_model_training=false`, `enable_free_model_training=false` | Training on prompt data excluded. |
| `key_exclusivity` | `exclusive_to_privatevault_cfo=true`, `other_consumers=[]`, account-sharing fields, `usage_residual_reviewed=true` | **Owner claim** for the separate key-exclusivity question below. |
| `inheritance` | account/guardrail/effective ZDR and Safety Retention maps, `rule`, `reasoning` | Documents the layer-by-layer strictest-wins result; the verifier checks OR for ZDR and AND/strictest for Safety Retention. |

Attestation rules:

- `sanitized=true`, valid ISO-8601 `attested_at` with timezone, not in the
  future, and no older than 30 days; `attested_by` and `source` are required.
- The file is secret-scanned against current env secret values and token-like
  strings. A full API key, management key or private key invalidates it.
- API failures cannot be overridden by owner claims. If the API inventory is
  complete and shows no qualifying guardrail, the owner claim is rejected. The
  target `/api/v1/key` ZDR false result is never overridable.
- Owner evidence is stored only as normalized claim values and a file
  fingerprint in the report (never the raw file). Checks filled by it remain
  `owner_attested`, not `verified`.

The template uses actual target-key identity fields (safe: the masked label and
fingerprint are not secret values) and `status="pending"` placeholders. It is
intentionally invalid until the owner completes and re-attests it. No real
management key, password, token, email, user id, or credit balance belongs in it.

## Minimal temporary Management Key (optional)

Owner evidence is sufficient for the owner-only checks. If independent API
verification is preferred, the owner should create a **temporary, least-privilege
workspace-scoped management key**. A full Read/Write, personal, or organization
management key is not approved and is not needed.

- **Scope:** Workspace-scoped to the existing Default Workspace
  (`440802ba-bfcf-56c7-8d11-854f0a2704ee`), not organization-scoped and not
  personal. The target inference key, its guardrail policy, its assignments and
  its `workspace_id` all belong to that workspace.
- Where to create it: Open the workspace, then **Keys > Management keys** (or
  the equivalent workspace management-key page), set a short expiration, and
  choose **Access level: Custom**. Organization/Personal management keys are
  broader than necessary.

| Resource grant | Level | Why it is needed |
| --- | --- | --- |
| **Guardrails** | **Read Only** | List/read model-availability Guardrail Policies, read policy details (which include `api_key_hashes`), and list legacy guardrail key assignments. |
| **API keys** | **Read Only** | Resolve the target key's masked label from `/api/v1/key` to the key hash used in guardrail assignments. |
| **Billing / credits** | **None** | Not needed. The script reads the target key's usage, limit and effective budget from `GET /api/v1/key` using the inference key. It does not call `/api/v1/credits`. |
| **Workspaces** | **None** | Logging, the 1% data discount and Broadcast are owner-attested workspace/account settings. The verifier does not read workspace metadata, so even Read Only is unnecessary for the target-key/guardrail checks. |

Do **not** grant API keys Read & Write, Workspaces Read or Write, Workspace members,
Organization settings, BYOK, Analytics, Activity, Presets, Skills, SCIM, or any
other resource. A workspace-scoped key cannot read organization-only account
policies; that is intentional and outside this key-scoped guarantee. If the
workspace-scoped Guardrails or API keys read endpoint returns `403`, check the
grant and scope rather than widening to organization scope.

**Important caveat:** OpenRouter documents that the individual key-policy
assignment GET route
`GET /api/v1/guardrails/policies/assignments/api-keys/{hash}` requires
**Guardrails Read & Write** because reading can create a missing assignment.
This verifier does **not** call that route. It uses the read-only policy list and
policy-detail endpoints (and legacy assignment list) instead. Do not grant
Read & Write just to read an individual assignment; use a policy detail, or
cover the assignment with owner evidence.

**Lifecycle / revocation:**

1. Create the key only for this verification, with an expiry of a few hours
   (for example 2-4 hours). Never create one without an expiry.
2. Pass it through an ephemeral process environment, for example:

   ```bash
   read -rs OPENROUTER_MANAGEMENT_KEY
   export OPENROUTER_MANAGEMENT_KEY
   .venv/bin/python scripts/verify_openrouter_privacy.py \
     --guardrail-name "PrivateVault CFO" \
     --workspace-id 440802ba-bfcf-56c7-8d11-854f0a2704ee \
     --key-fingerprint sha256:33b83cae96d67710 \
     --key-label "sk-or-v1-9eb...e54"
   unset OPENROUTER_MANAGEMENT_KEY
   ```

3. Never put it in `.env`, shell command text, a committed file, an owner
   evidence file, or evidence JSON. Do not leave it in a running container.
4. Revoke/delete it immediately after the run. Confirm a follow-up request gets
   HTTP 401. Rotation/expiry and deletion are your responsibility. Record only
   that it was temporary and revoked; never record its value.
5. The report records only its SHA-256 fingerprint and presence flag, never the
   value.

## Key exclusivity assessment (separate from ZDR)

Question: is the existing OpenRouter inference API key used exclusively by
PrivateVault CFO? At the rc.4 check the answer is **not proven; owner/provider
attestation is required**. The following is provable locally:

- The repo `.env` has one `OPENROUTER_API_KEY` and no
  `OPENROUTER_MANAGEMENT_KEY`. The key fingerprint is
  `sha256:33b83cae96d67710`; only its masked label, workspace, usage and limit
  are recorded.
- Production `docker-compose.yml` maps `OPENROUTER_API_KEY` only into the
  `privacy-gateway` service; `.env.example` documents the same. The demo override
  sets `OPENROUTER_API_KEY: ""`. Runtime container environment inspection found
  the target key hash only in `pvcfo-privacy-gateway`; `pvcfo-demo-privacy-gateway`
  has the variable but a different/blank value.
- Repository references are limited to the privacy gateway, settings/config,
  the live benchmark harness, and scripts (including helper/acceptance scripts
  that only clear or inspect the variable). No other application service in this
  repo consumes it.
- `GET /api/v1/key` reports a standard inference key in the workspace, usage USD
  4.16545738, limit USD 30/weekly, daily usage 0. It is key-scoped, not an
  account credit balance.
- Usage reconciliation: rc.3 recorded documented visible live ledgers of USD
  4.15282928 and key/account usage of USD 4.16545738, leaving USD 0.0125251
  unexplained after the documented direct probe. The current key usage is still
  USD 4.16545738, so **no additional target-key spend is observed since rc.3**
  (and no spend is observed in the current UTC day). The residual from rc.3 is
  still not explained by the private ledger alone.

What is **not** provable from this repo or the API:

- Whether an external process, another account member, a different project, or
  an undocumented workflow used the same key. The masked label hides the key
  name, and `GET /api/v1/key` cannot show all callers. The account is shared by
  the owner's statement; other projects may use other keys.
- Whether the local/container inspection covers every host or process.
- The precise source of the rc.3 USD 0.0125251 residual.

The `key_exclusivity` owner claim in the template requires the owner to state
that only PrivateVault CFO uses this key, list any other consumers (empty when
exclusive), confirm the account is shared but other projects use separate keys,
and review the usage residual. That is an owner attestation, not independent
verification. Provider attestation may be needed if the owner cannot establish
exclusivity for this key. Keep PV-1202 BLOCKED until this claim is resolved.

## What the verifier checks and what it will not do

- Reads the target inference key's `GET /api/v1/key` (read-only) and records
  fingerprint, masked label, workspace, usage/limits and effective data policy.
- Accepts `--guardrail-name` (default `PrivateVault CFO`), `--workspace-id`,
  `--key-fingerprint`, and `--key-label` to bind the run to the intended key.
- When a temporary management key is present, uses guarded read-only list/detail
  routes for Guardrail Policies and legacy guardrails/assignments. It selects
  only target-key assignments or PrivateVault CFO-named workspace defaults;
  unrelated guardrails are listed under `guardrail_resolution.ignored` and never
  aggregated.
- Evaluates layer-separated account/workspace/key/guardrail evidence, but only
  the target `/api/v1/key` effective observation can satisfy the key ZDR check.
  A management policy that claims ZDR while `/key` says false is an observed
  noncompliance, not a pass.
- Never calls an inference endpoint, never makes a paid request, never stores or
  prints a key value, and never calls the per-key assignment GET that can create
  missing assignments.
- Does not change `.env`, management keys, account privacy or guardrails.
- Never claims account-wide ZDR. A ready-for-closure result remains scoped to
  this target key and its dedicated guardrail, and closure remains a release
  owner action.
