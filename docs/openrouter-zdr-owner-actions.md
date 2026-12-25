# OpenRouter project-key ZDR — owner actions and verification runbook (PV-1202/PV-1301)

**Updated:** 2026-12-25 after the owner saved the dedicated guardrail and
confirmed key exclusivity. **Status: BLOCKED (owner attestation unsigned; 8
confirmations open).** No account-wide ZDR claim is made; global account privacy
settings were not changed.

The owner's clarification: OpenRouter uses a **separate Guardrail Policy for the
PrivateVault CFO API key inside the existing Default Workspace**; the account may
be used by other projects and **global account privacy settings are not
changed**. The guarantee is **project-key-only ZDR**.

## What the owner reported vs what the API shows

| Item | Owner report / current state | Independent verification |
| --- | --- | --- |
| Target key | `sk-or-v1-9eb...e54`, fingerprint `sha256:33b83cae96d67710`, workspace `440802ba-bfcf-56c7-8d11-854f0a2704ee`, standard inference key | `GET /api/v1/key` 2026-12-25T08:47:26Z |
| Effective ZDR | true for Anthropic, OpenAI, Google, xAI, Other | **true all five** (was false at 06:48Z/08:09Z) |
| Training | paid and free training disabled | `paid_model_training_disabled=true`, `free_model_training_disabled=true` (free changed to disabled after the guardrail was saved) |
| Guardrail | `PrivateVault-CFO-Privacy`; target key `PrivateVault-CFO`; dedicated policy (not workspace default) | owner-attested; no Management Key |
| Safety Retention exceptions | Google, OpenAI, All other models: **off** | owner-attested; not exposed by `/api/v1/key` |
| Logging / Broadcast | input/output logging off; no active Broadcast recipients | owner-attested; `openrouter_use_of_inputs_outputs` still to confirm |
| Models / provider | GPT-4.1 Mini and Nano; Azure only; batch excluded | `/api/v1/models/user` returns exactly the two models, no batch; public catalog canonical slugs match; Azure routes available (`status=0`, `uptime=100`) |
| Usage | USD 4.16545738; limit USD 30 weekly; daily 0 | no additional spend since rc.3; residual USD 0.01252510 unexplained |
| Key exclusivity | owner confirms exclusive creation/use; no other consumers known | runtime hash only in `pvcfo-privacy-gateway`; API cannot prove absence of external use; residual review separate |

**No API-vs-dashboard contradiction** was found on exposed fields. Safety
Retention, logging, publication, inheritance and the exact assigned policy are
not exposed by the target-key API without a Management Key; they remain
owner-attested and the gate stays BLOCKED until the owner signs the final
attestation.

## Remaining owner confirmations and signature

See `docs/pv-1301-owner-confirmation.md` for the 8 items, the prepared
`evidence/v1.0.0-rc.4/security/openrouter_privacy_owner_evidence.DRAFT_03.json`
(unsigned) and the read-only rerun command. The agent does not sign the
attestation; the owner fills `attested_by` and `attested_at`, then the read-only
verifier is run once with:

```bash
.venv/bin/python scripts/verify_openrouter_privacy.py \
  --guardrail-name "PrivateVault-CFO-Privacy" \
  --owner-evidence evidence/v1.0.0-rc.4/security/openrouter_privacy_owner_evidence.json \
  --output evidence/v1.0.0-rc.4/security/openrouter_privacy.json
```

Expected after a complete signed attestation: `verdict=ready_for_closure`,
`verdict_class=owner_attested_ready`; every mandatory check is `pass` or
`owner_attested`; no API conflict; **no account-wide ZDR claim**. Owner evidence
can never override an API failure (e.g., if ZDR is false, the gate stays BLOCKED
with `observed_noncompliance`).

Also run the read-only model check:

```bash
.venv/bin/python scripts/verify_openrouter_models.py \
  --owner-evidence evidence/v1.0.0-rc.4/security/openrouter_privacy_owner_evidence.json \
  --output evidence/v1.0.0-rc.4/security/openrouter_models.json
```

## Verification commands (read-only; no inference, no paid calls)

* `GET /api/v1/key` — target-key identity, effective data policy, usage/limit.
* `GET /api/v1/models/user` — key-scoped model allowlist.
* Public `GET /api/v1/models` and `GET /api/v1/models/{id}/endpoints` — catalog,
  canonical slugs, batch variants and Azure availability.
* `GET /api/v1/guardrails...` — only with a temporary minimal Management Key;
  not required for the sanitized-owner-evidence path and not currently provided.
* Runtime hash inspection — `docker inspect` (hash comparison only); target key
  hash found only in `pvcfo-privacy-gateway` (14 containers scanned).
* Never call `GET /api/v1/guardrails/policies/assignments/api-keys/{hash}`
  (requires Guardrails Read & Write and can create missing assignments).

## Minimal temporary Management Key (only if the owner chooses independent guardrail verification)

* Workspace-scoped **Custom** key for the Default Workspace;
* **Guardrails Read Only** + **API keys Read Only** only;
* no Billing/credits, no Workspaces read/write, no organization/personal scope,
  no write grants, no full admin;
* shortest practical expiry (2–4 h), ephemeral environment variable only
  (`OPENROUTER_MANAGEMENT_KEY`), never in `.env`/git/evidence; revoke immediately
  and confirm a subsequent call returns 401;
* the verifier never calls the per-key assignment GET route.

## Inheritance rules

1. Account privacy settings are shared and unchanged; account-wide ZDR is not
   claimed or independently verified.
2. Workspace defaults can only narrow; other-project guardrails are ignored and
   never used to prove the PrivateVault CFO policy.
3. The dedicated target-key policy must itself require ZDR all five groups (not
   merely inherit an account setting).
4. Effective ZDR = strictest applicable layer (account OR guardrail/request);
   effective Safety Retention is allowed only if all applicable layers allow it
   (account AND guardrail); allowlists intersect.
5. Owner evidence is labelled `owner_attested` and can never override API
   failures. `verdict=ready_for_closure` with `owner_attested_ready` means the
   API-visible policy is compliant and the remaining facts are owner-attested.

## Usage residual USD 0.01252510

Reviewed and documented in `docs/openrouter-usage-residual.md` and
`evidence/v1.0.0-rc.4/security/openrouter_usage_residual.json`. It remains
unattributed; no additional target-key spend since rc.3. Key-exclusivity
confirmation does not establish the residual's origin. Provider-side
Activity/Billing export or support attribution would resolve it; no paid calls
or extra Management Key permissions are needed for closure if the owner accepts
the documented residual as reviewed.

## Current evidence files

* `evidence/v1.0.0-rc.4/security/openrouter_privacy.json` — API-only run,
  blocked/unverified (12 owner-attestable checks unconfirmed);
* `openrouter_models.json` — PASS (2 models, canonical mapping, Azure routes,
  owner target match);
* `openrouter_usage_residual.json` / `docs/openrouter-usage-residual.md`;
* `openrouter_privacy_owner_evidence.DRAFT_03.json` — unsigned final draft;
* `openrouter_privacy_owner_evidence.json` — original fill-in template;
* `openrouter_privacy.md` — human-readable report;
* `docs/pv-1301-owner-confirmation.md` — 8 remaining confirmations;
* `docs/release-readiness-report.md` — release gate summary.
