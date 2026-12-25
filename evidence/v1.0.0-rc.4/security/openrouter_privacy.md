# OpenRouter project-key privacy — rc.4 evidence

**Verdict: BLOCKED — observed noncompliance and unverified owner checks.**
**PV-1202 status: BLOCKED. No account-wide ZDR claim.**

Scope is the **PrivateVault CFO inference API key and its dedicated Guardrail
Policy only**. The 2026-12-25 owner clarification says the account may be shared
with other projects and **global account privacy settings are not being
changed**. This report does not claim account-wide ZDR and does not claim the
account's privacy settings were modified or independently verified.

Evidence: `openrouter_privacy.json` (key fingerprints, masked label, workspace
and normalized sanitized claims only). Runbook:
[`docs/openrouter-zdr-owner-actions.md`](../../../docs/openrouter-zdr-owner-actions.md).
Owner template:
`openrouter_privacy_owner_evidence.json`.

## Effective target-key observation

Re-fetched from the standard inference key's read-only
`GET /api/v1/key` (no inference/paid call; exact timestamp in the JSON):

- masked label `sk-or-v1-9eb...e54`;
- fingerprint `sha256:33b83cae96d67710`;
- workspace `440802ba-bfcf-56c7-8d11-854f0a2704ee`;
- standard inference key (`is_management_key=false`), limit USD 30 weekly, usage
  USD 4.16545738, daily usage 0;
- `data_policy.zdr_required` is **false for Anthropic, OpenAI, Google,
  SpaceXSI/xAI and Other**;
- `paid_model_training_disabled=true`, `free_model_training_disabled=false`;
- `OPENROUTER_MANAGEMENT_KEY` is **absent** (no value stored in the repo).

Therefore the target key's current **effective policy is not ZDR-only** and the
target-key effective ZDR check is a hard **fail**. Owner evidence cannot
override this observation. The guardrail assignment must first make the key's
effective ZDR flags true.

## Checks

| Check | Result | Basis |
| --- | --- | --- |
| Application request config (`zdr=true`, `data_collection=deny`, no fallbacks, provider only `azure`, exact models, prompt logging false) | **PASS** | running privacy-gateway / fail-closed resolver |
| Target key identity (fingerprint/label/workspace, standard inference key) | **PASS** | `GET /api/v1/key` + pinned CLI options |
| Target key effective ZDR all groups | **FAIL** | all five groups false in target-key `data_policy` |
| Paid-model training disabled | **PASS** | target-key `data_policy` |
| Free-model training disabled | **NOT_APPLICABLE** | target key free flag false, but approved app allowlist is paid-only; dedicated guardrail still must disable training for the key-only guarantee |
| Guardrail assigned to this key | **BLOCKED** | no management key; owner evidence required |
| Dedicated key scope (not workspace default) | **BLOCKED** | owner evidence required; policy must be assigned to this key |
| Guardrail ZDR all groups | **BLOCKED** | no guardrail identified; dedicated policy must enforce ZDR |
| Safety Retention excluded | **BLOCKED** | no guardrail identified; owner evidence required |
| Training and prompt publication disabled | **BLOCKED** | no guardrail identified; owner evidence required |
| Prompt/observability logging off | **BLOCKED** | not exposed by target-key/guardrail routes used; owner evidence required |
| Guardrail allowlists exact | **BLOCKED** | no guardrail identified; owner evidence required |
| No fallbacks | **PASS** | application request config |
| Prompt/response retention excluded (ZDR + Safety Retention + logging) | **FAIL** | target effective ZDR is false |
| Workspace/key-only scope and inheritance reasoning | **BLOCKED** | owner evidence required |
| Key exclusivity | **BLOCKED** | owner attestation required (see below) |
| Key budget/usage | **PASS** | target-key `GET /api/v1/key`; no Billing/`/credits` grant needed |

Checks covered by the sanitized owner evidence are labelled `owner_attested`,
never `verified`. An API `fail` or a complete-API absence of the dedicated
guardrail cannot be overridden by owner evidence.

## Guardrail selection and scope

The verifier selects only guardrails assigned to the target key (by key hash or
masked label) or PrivateVault CFO-named workspace defaults. Guardrails belonging
to other projects or other workspaces are recorded under
`guardrail_resolution.ignored` and are **not aggregated** into the target key's
effective guardrail values. The required arrangement is a **separate
PrivateVault CFO policy assigned directly to this key**, not a workspace-wide
default.

The target-key effective `GET /api/v1/key` observation is authoritative. ZDR is
OR across applicable layers; Safety Retention is strictest-wins; allowlists
intersect. The verifier separately requires the selected guardrail layer to
enforce ZDR for all five groups, so an account-level default cannot be mistaken
for the project-key guarantee. The runbook records the inheritance rules and
owner evidence requirements.

## Owner-only requirements still open

1. Create/edit a separate **Guardrails → model & provider access** policy named
   `PrivateVault CFO` inside the Default Workspace; do not use global Settings >
   Privacy and do not make this policy the workspace default.
2. Assign it directly to the key with masked label `sk-or-v1-9eb...e54`.
3. Set ZDR required for all five groups; Safety Retention ZDR-only; disable paid
   and free training and free prompt publication; set the exact model and
   provider allowlists; keep no fallbacks.
4. In Default Workspace Observability, turn input/output logging off, turn the
   1% data discount off, and confirm no Broadcast forwarding.
5. Verify target-key `GET /api/v1/key` now reports `zdr_required=true` for all
   groups. Do not continue on owner evidence alone if it stays false.
6. Fill the sanitized owner evidence template, including target-key,
   guardrail/workspace, effective-ZDR, Safety Retention, logging, publication,
   training, allowlist, fallback, inheritance and key-exclusivity claims.
7. Keep **PV-1202 BLOCKED** until every mandatory check is confirmed.

## Key exclusivity (provable vs attestation)

Provable locally/repo-side at this run:

- The target inference key is a standard key; no `OPENROUTER_MANAGEMENT_KEY` is
  in `.env`. Runtime environment-hash inspection found the target key only in
  `pvcfo-privacy-gateway`; the demo gateway has the variable blank/different.
- Production compose injects `OPENROUTER_API_KEY` only into the privacy gateway;
  the demo override sets it blank. Tracked references are in the gateway,
  settings/config, live benchmark harness and scripts.
- Target-key usage is USD 4.16545738, unchanged from rc.3, with daily usage 0.
  The documented private ledger was USD 4.15282928; the rc.3 reconciliation left
  USD 0.0125251 unexplained after a documented USD 0.000103 probe. No additional
  target-key spend is observed since rc.3.

Not provable, and requiring owner/provider attestation:

- The account is shared and this key could be used by an external process,
  another account member, another project or an undocumented workflow. The
  masked label hides the key name, and key-scoped `GET /api/v1/key` cannot
  enumerate all callers.
- The source of the rc.3 USD 0.0125251 residual.
- Local container/repo inspection does not cover other hosts or processes.

The template's `key_exclusivity` claim requires the owner to state exclusivity,
list other consumers, confirm shared-account/separate-key usage and review the
usage residual. Until resolved, PV-1202 stays BLOCKED.

## Minimal temporary Management Key (optional)

Owner evidence is the approved path for logging/data-discount/Broadcast
settings that are outside the target-key and guardrail routes used here; the
workspace metadata API could read some of these only with an additional
Workspaces grant, which is deliberately not part of the minimal scope. If the
owner prefers independent verification of the target-key/guardrail facts, the
least-privilege option is a **temporary workspace-scoped Custom key** for the
Default Workspace:

- **Guardrails → Read Only** — list/read model-availability policies, policy
  details (including `api_key_hashes`) and legacy key-assignment lists.
- **API keys → Read Only** — map the masked label to the target key hash.
- **Billing/credits → None** — the target inference key's `GET /api/v1/key`
  supplies key usage/limits; the script does not call `/credits`.
- No other grants; no organization/personal scope; no full-admin key.

**Caveat:** `GET /api/v1/guardrails/policies/assignments/api-keys/{hash}` requires
Guardrails Read & Write because reading can create missing assignments. The
verifier avoids that route. Do not widen grants for it. Set an expiry of a few
hours, pass the key only through an ephemeral `OPENROUTER_MANAGEMENT_KEY`
environment variable, never write it to `.env` or evidence, and revoke/delete it
immediately after the run. Confirm a follow-up request returns 401.

The script uses only these management read paths: `/keys`,
`/guardrails/policies/model-availability` (list and detail),
`/guardrails`, and `/guardrails/assignments/keys`. It does not use
`/credits` or any `/assignments/api-keys/{hash}` route.

## Reproduce

```bash
.venv/bin/python scripts/verify_openrouter_privacy.py \
  --guardrail-name "PrivateVault CFO" \
  --workspace-id 440802ba-bfcf-56c7-8d11-854f0a2704ee \
  --key-fingerprint sha256:33b83cae96d67710 \
  --key-label "sk-or-v1-9eb...e54"

.venv/bin/python -m pytest -q tests/security
.venv/bin/ruff check scripts/verify_openrouter_privacy.py \
  tests/security/test_openrouter_privacy.py
```

Expected current result: exit 2, `verdict=blocked`,
`verdict_class=observed_noncompliance`, `pv1202_status=BLOCKED`. The script never
emits an account-wide ZDR claim; once all project-key requirements are confirmed
it can report `pv1202_status=READY_FOR_CLOSURE`, which still requires release
owner closure.
