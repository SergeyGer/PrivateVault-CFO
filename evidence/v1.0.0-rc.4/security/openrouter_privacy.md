# OpenRouter project-key privacy — rc.4 evidence (final)

**Verdict: READY_FOR_CLOSURE (`owner_attested_ready`). PV-1202: READY_FOR_CLOSURE;
PV-1301: PASS.** No account-wide ZDR claim; the guarantee is the dedicated
PrivateVault CFO project key and its guardrail only.

Final read-only verification: 2026-12-25T09:39:47Z with the signed owner
evidence (`openrouter_privacy_owner_evidence.json`, `attested_by=SergeyGer`,
`attested_at=2026-12-25T09:30:17.963Z`, fingerprint `sha256:4e9022c98c4150c1`),
`--guardrail-name "PrivateVault-CFO-Privacy"`, no Management Key, no inference
or paid calls. Exit code 0; all 18 mandatory checks are `pass` or
`owner_attested`; no unconfirmed checks; no owner-evidence conflicts.

## API/gateway-verified (6 checks)

* application request config: allowlists `openai/gpt-4.1-mini`,
  `openai/gpt-4.1-nano`; provider `azure`; `zdr=true`; `data_collection=deny`;
  `allow_fallbacks=false`; `require_parameters=true`; prompt logging off;
  safety retention off;
* target key identity: standard inference key, fingerprint
  `sha256:33b83cae96d67710`; masked label and Default Workspace ID are binding
  identifiers recorded in the signed owner evidence;
* target-key effective `data_policy.zdr_required` = **true for Anthropic,
  OpenAI, Google, xAI and Other**;
* `paid_model_training_disabled=true`; `free_model_training_disabled=true`;
* no-fallback request policy; key-scoped budget/usage (USD 4.16545738, limit
  USD 30 weekly, daily 0; no additional spend since rc.3);
* runtime key hash appears only in `pvcfo-privacy-gateway` (14 containers
  scanned); fingerprint/label/workspace match `/api/v1/key`.

Model/availability evidence (`openrouter_models.json`, PASS):
`/api/v1/models/user` returns exactly the two approved models; canonical slugs
`openai/gpt-4.1-mini-2025-04-14` and `openai/gpt-4.1-nano-2025-04-14` match the
public catalog; `openai/gpt-4.1-mini:batch` exists publicly but is absent from
the key allowlist; Azure routes are available for both (`status=0`,
`uptime_last_30m=100`). Privacy requirements were not loosened.

## Owner-attested (12 checks; signed sanitized attestation; no Management Key)

* dedicated `PrivateVault-CFO-Privacy` guardrail in the existing Default
  Workspace, assigned directly to the target key and **not** a workspace default;
* key-only guardrail scope; global account privacy settings unchanged;
* Safety Retention exceptions Google, OpenAI and All other models **off**;
  guardrail ZDR for all five groups; effective ZDR true all five;
* input/output logging off; OpenRouter use of inputs/outputs (data-use discount)
  off; no active Broadcast forwarding; free-model prompt publication off;
* allowlists models `openai/gpt-4.1-mini,openai/gpt-4.1-nano` + provider
  `azure`; fallback disabled; paid and free training disabled;
* inheritance: account ZDR false all five (unchanged), guardrail ZDR true all
  five, effective true all five; account Safety Retention defaults true
  (unchanged), guardrail false, effective false; effective ZDR = OR, Safety
  Retention = AND, allowlists intersect;
* key exclusivity: key and account used exclusively for PrivateVault CFO; no
  other consumers; other projects would use separate keys; usage residual
  reviewed and accepted as documented unresolved (origin not established).

Owner decisions recorded 2026-12-25: account dedicated exclusively to
PrivateVault CFO; key exclusivity confirmed; residual USD 0.01252510 accepted
as documented unresolved with no further investigation required for this
release; ZDR policy applies to the dedicated project key only; Management Key
will not be provided.

## Residual

USD 0.01252510 remains unattributed and is accepted by the owner as a documented
unresolved residual (`openrouter_usage_residual.json`,
`docs/openrouter-usage-residual.md`). No additional target-key spend since
rc.3; the residual review does not establish its origin or attribute it to
another consumer.

No account-wide ZDR claim is made; global account privacy settings were not
changed by this work.
