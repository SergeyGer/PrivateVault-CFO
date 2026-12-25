# PV-1301 — owner confirmation and signature (rc.4, 2026-12-25)

**Status:** API/read-only verification is green; the gate remains **BLOCKED**
only until the owner confirms the remaining items below and signs the
attestation. The agent has **not** signed on the owner's behalf and has not
changed global OpenRouter account privacy settings.

Prepared attestation: `evidence/v1.0.0-rc.4/security/openrouter_privacy_owner_evidence.DRAFT_03.json`
(unsigned; `attested_by`/`attested_at` intentionally empty). Supporting evidence:
`openrouter_privacy.json`, `openrouter_models.json`,
`openrouter_usage_residual.json`, `evidence/v1.0.0-rc.4/security/README.md`.

## What is already verified (API / read-only, no paid calls)

| Check | Result | Evidence |
| --- | --- | --- |
| Target key identity | `sk-or-v1-9eb...e54`, `sha256:33b83cae96d67710`, workspace `440802ba-bfcf-56c7-8d11-854f0a2704ee`, standard inference key | `GET /api/v1/key` 2026-12-25T08:47:26Z |
| Effective ZDR | **true for Anthropic, OpenAI, Google, xAI, Other** | `GET /api/v1/key` |
| Paid / free training | **disabled / disabled** (`paid_model_training_disabled=true`, `free_model_training_disabled=true`) | `GET /api/v1/key` |
| Usage / limit | USD 4.16545738 / USD 30 weekly; daily 0; **no spend above rc.3** | `GET /api/v1/key` |
| Application request config | allowlist `openai/gpt-4.1-mini`, `openai/gpt-4.1-nano`; provider `azure`; `zdr=true`, `data_collection=deny`, `allow_fallbacks=false`, `prompt_logging=false`, `require_parameters=true` | verifier `app_request_config` PASS |
| Allowed models | exactly **2** returned by `/api/v1/models/user`: `openai/gpt-4.1-mini`, `openai/gpt-4.1-nano`; no batch variant | `openrouter_models.json` |
| Canonical mapping | mini → `openai/gpt-4.1-mini-2025-04-14`; nano → `openai/gpt-4.1-nano-2025-04-14`; matches public catalog; `:batch` exists publicly but is **not** in the key allowlist | `openrouter_models.json` |
| Azure routes | Azure endpoint present for both models (`status=0`, `uptime_last_30m=100`) | public endpoint catalog |
| Gateway key match | target key hash appears only in `pvcfo-privacy-gateway`; fingerprint/label/workspace match `/key`; 14 containers scanned | verifier runtime evidence |
| Guardrail name | owner reports `PrivateVault-CFO-Privacy`; verifier run used `--guardrail-name "PrivateVault-CFO-Privacy"` | owner message + run |
| Owner evidence (unsigned) | 12 claims; 8 fields still need owner confirmation; evaluator dry-run (not a signature) confirms all 18 mandatory checks would be confirmed with no conflicts | DRAFT_03 + preview |
| Usage residual | USD 0.01252510 remains **unattributed**; reviewed and documented; no evidence of additional spend after rc.3 | `openrouter_usage_residual.json`, `docs/openrouter-usage-residual.md` |

No contradiction was found between the API and the owner's dashboard report on
the fields the API exposes. ZDR/training are now true/disabled, whereas the
2026-12-25 06:48Z/08:09Z observations were false/free-training allowed; the
change is consistent with the owner's saved dedicated guardrail. Safety
Retention, logging, publication and inheritance are **not exposed** by the
target-key API without a Management Key; they are owner-attested, not
independently verified.

The owner referenced screenshots in the message, but only Owner Evidence Draft
01/02 JSON files were delivered to this session; no sanitized screenshot files
were available. Private source hashes are recorded in DRAFT_03; the final
attestation can either list sanitized attachments or remain without attachments.

## Remaining owner confirmations (the 8 null fields in DRAFT_03)

1. **`guardrail.observed.is_workspace_default`** — confirm `PrivateVault-CFO-Privacy`
   is assigned directly to the target key and is **not** the workspace default.
2. **`workspace.observed.account_global_privacy_changed`** — confirm global
   OpenRouter account privacy settings were not changed.
3. **`prompt_logging.observed.openrouter_use_of_inputs_outputs`** — confirm
   OpenRouter use of inputs/outputs (including any 1% discount/data-use option)
   is **off**.
4. **`prompt_publication.observed.enable_free_model_publication`** — confirm
   free-model prompt publication is **off**.
5. **`key_exclusivity.observed.other_projects_use_separate_keys`** — other
   projects share the account; confirm they use separate keys and do not use the
   PrivateVault CFO key.
6. **`key_exclusivity.observed.usage_residual_reviewed`** — confirm the
   USD 0.01252510 residual is reviewed/documented in
   `docs/openrouter-usage-residual.md`; this means reviewed, **not** that its
   origin is established.
7. **`inheritance.observed.account_zdr_required`** — confirm account-level ZDR
   was false for all five groups and unchanged; the dedicated guardrail is the
   layer enforcing ZDR.
8. **`inheritance.observed.account_allow_safety_retention_google` /
   `..._other`** — confirm account-level Safety Retention exception values. The
   dedicated guardrail disables Google, OpenAI and All other models, so effective
   values are false either way.

Also confirm the two account-level values are acceptable in the inheritance
reasoning (`rule`: effective ZDR = account OR guardrail; effective Safety
Retention = account AND guardrail).

## How to finish PV-1301

1. Review DRAFT_03 and the eight items above; confirm or correct them.
2. Fill `attested_by` (owner identity) and `attested_at` (ISO-8601 with timezone)
   in DRAFT_03 and save it as the signed owner evidence; the agent will not sign
   it for you.
3. Rerun exactly one read-only verification with the signed file:

   ```bash
   .venv/bin/python scripts/verify_openrouter_privacy.py \
     --guardrail-name "PrivateVault-CFO-Privacy" \
     --owner-evidence evidence/v1.0.0-rc.4/security/openrouter_privacy_owner_evidence.json \
     --output evidence/v1.0.0-rc.4/security/openrouter_privacy.json
   ```

   Expected (from the unsigned dry-run, **not** a promise of independent
   verification): `verdict=ready_for_closure`, `verdict_class=owner_attested_ready`,
   all 18 mandatory checks pass or owner-attested, no API conflicts. The gate
   then flips to `PASS` with owner-attested labels preserved; no account-wide
   ZDR claim is made.
4. `v1.0.0` still requires a separate, explicit owner approval; no `v1.0.0` tag
   or release will be created before that.

No paid inference or benchmark calls were made for this verification.
