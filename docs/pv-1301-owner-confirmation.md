# PV-1301 — owner attestation and closure (rc.4, 2026-12-25)

**Status: COMPLETED — owner evidence signed, final read-only verification PASS,
PV-1202 / PV-1301 READY_FOR_CLOSURE / PASS.** The agent did not sign for the
owner; the owner supplied the signed file.

* Signed file: `evidence/v1.0.0-rc.4/security/openrouter_privacy_owner_evidence.json`
  (`attested_by=SergeyGer`, `attested_at=2026-12-25T09:30:17.963Z`,
  `sanitized=true`, 12 claims, fingerprint `sha256:4e9022c98c4150c1`).
* Unsigned working drafts/templates were removed from the current public tree
  to minimize operational identifiers (they remain in git history); see
  `docs/openrouter-public-evidence-sanitization.md`.
* Final read-only run: 2026-12-25T09:39:47Z, `--guardrail-name
  "PrivateVault-CFO-Privacy"`, signed owner evidence, no Management Key, no
  paid/inference calls. Exit 0; `verdict=ready_for_closure`,
  `verdict_class=owner_attested_ready`; all 18 mandatory checks pass or
  owner-attested; 0 unconfirmed; 0 conflicts.
* Model/Azure run: `openrouter_models.json` PASS (exactly two approved models,
  canonical slugs, batch absent, Azure routes available, owner target match).

## Owner confirmations (all 8 resolved in the signed file)

1. `guardrail.is_workspace_default = false` — dedicated target-key policy, not workspace default.
2. `workspace.account_global_privacy_changed = false` — global account privacy unchanged.
3. `prompt_logging.openrouter_use_of_inputs_outputs = false` — logging, Broadcast and data-use discount disabled.
4. `prompt_publication.enable_free_model_publication = false`.
5. `key_exclusivity.other_projects_use_separate_keys = true` — account now dedicated exclusively to PrivateVault CFO; any other project would use a separate key.
6. `key_exclusivity.usage_residual_reviewed = true` — reviewed and accepted as documented unresolved residual; origin not established.
7. `inheritance.account_zdr_required` false for all five groups — global account unchanged; guardrail enforces ZDR.
8. `inheritance.account_allow_safety_retention_google/other = true` — unchanged self-serve defaults; guardrail disables all three exceptions, effective false; recorded as inferred defaults in the owner's evidence.

Additional owner decisions recorded: account used exclusively for PrivateVault
CFO; key exclusivity confirmed; residual USD 0.01252510 accepted as documented
unresolved, no further investigation for this release; ZDR policy applies to the
dedicated project key (no account-wide claim); no Management Key will be
provided.

## Verification summary

| Layer | Result |
| --- | --- |
| Effective ZDR (`/api/v1/key`) | true for Anthropic, OpenAI, Google, xAI, Other |
| Training | paid and free disabled |
| Models / provider | exactly `openai/gpt-4.1-mini` + `openai/gpt-4.1-nano`; canonical slugs match; batch absent; Azure routes available |
| Gateway vs dashboard key | hash only in `pvcfo-privacy-gateway`; fingerprint/label/workspace match |
| Guardrail / scope / Safety Retention / logging / publication / inheritance | owner-attested in signed evidence; 12 checks |
| Residual | reviewed, accepted as documented unresolved; origin not established; no extra spend since rc.3 |
| Gate | **PV-1301-OPENROUTER-ZDR PASS**; no account-wide ZDR claim |

See also `docs/release-readiness-report.md`, `docs/openrouter-zdr-owner-actions.md`
and `docs/visual-acceptance.md`.
