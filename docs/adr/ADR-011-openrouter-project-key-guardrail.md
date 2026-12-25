# ADR-011: OpenRouter project-key Guardrail Policy scope

- **Status:** Owner scope decision for `v1.0.0-rc.4` (date 2026-12-25).
  Verification is **BLOCKED (PV-1301)**; no effective ZDR-only or account-wide
  claim is made.
- **Decision owner:** Project owner
- **Related requirements:** `FR-12`, `SEC-01`, `SEC-04`, `SEC-05`, `SEC-08`,
  `NFR-01`, `T12`, `T13`

## Context

The gateway already sends explicit provider routing and privacy fields
(`zdr=true`, `data_collection=deny`, `allow_fallbacks=false`,
`require_parameters=true`) and restricts providers to `azure`. Request-level
`zdr` still follows the OpenRouter guardrail/account setting. The rc.4 target-key
`GET /key` reports `zdr_required` **false for all five groups** (observed
noncompliance) and `paid_model_training_disabled=true`;
`free_model_training_disabled=false` is reported `not_applicable` because the app
allowlist is paid-only. The management key is intentionally absent, so
guardrail assignment, Safety Retention exclusion, key exclusivity and
prompt/observability logging are not independently verified.

## Decision

Use a **separate project-key Guardrail Policy in the existing Default
Workspace** for the OpenRouter API key used by this application. **Global
account privacy settings are unchanged.** Effective ZDR-only requires all of:

1. the guardrail is assigned to this exact API key (or is the workspace default)
   and no other key shares it (key exclusivity confirmed by the owner);
2. model allowlist exactly `openai/gpt-4.1-mini` and `openai/gpt-4.1-nano`,
   provider allowlist `azure`;
3. ZDR required for all model groups and Safety Retention set to ZDR only for
   Google and all other models (Safety Retention excluded);
4. prompt/observability logging off, no Broadcast destinations, and the 1%
   data-discount use of inputs/outputs off;
5. a fresh, sanitized owner attestation is supplied and the verifier is rerun.

`OPENROUTER_MANAGEMENT_KEY` remains absent unless the owner deliberately chooses
temporary read-only management verification. Owner-attested checks are labelled
`owner_attested`, never `verified`. No ZDR-only or account-wide claim is made
until the owner completes these actions. The app-side request configuration and
non-management checks are necessary but not sufficient.

## Consequences

Positive:

* The guardrail can be scoped to this project key without asserting a change to
  global account privacy settings.
* Key exclusivity reduces the risk of another project's traffic sharing the
  guardrail.
* The evidence path uses sanitized attestations rather than storing a
  management key in the application.

Negative / accepted:

* A per-key guardrail that is not assigned, or is shared with another key, does
  not establish effective ZDR-only routing.
* Owner attestation is not independent verification, and the management key
  remains absent.
* PV-1301 remains BLOCKED until the owner acts; live OpenRouter traffic should
  stay disabled by default.

## Alternatives considered

| Alternative | Why not chosen |
| --- | --- |
| Change global account privacy to ZDR-only | The owner explicitly chose a project-key guardrail and to leave global account privacy unchanged. |
| Store a management key in `.env` | Increases credential exposure and is not required for the sanitized attestation path. |
| Trust request-level `zdr=true` alone | It follows the guardrail/account setting; ZDR required is not sufficient without Safety Retention exclusion and assignment. |
| Report account-level ZDR required as effective ZDR-only | Would overclaim and conflate required-only with ZDR-only. |

## Implementation files

- `pvcfo/gateway/provider.py`, `pvcfo/gateway/service.py`,
  `pvcfo/gateway/validation.py`
- `scripts/verify_openrouter_privacy.py`
- `docs/openrouter-zdr-owner-actions.md` (operational checklist; read with the
  project-key scope stated here)
- `tests/security/test_openrouter_privacy.py`

## Verification

`evidence/v1.0.0-rc.4/security/openrouter_privacy.json`: verdict **blocked**;
app request config passes, but the target-key effective `zdr_required` is false
for all groups; guardrail assignment, Safety Retention exclusion, allowlist
verification and prompt logging remain unverified/owner-attested. Rerun with a
sanitized `--owner-evidence` file after the owner completes the dedicated
project-key guardrail actions and the target-key flags flip true. PV-1301
remains BLOCKED.
