# OpenRouter public-evidence audit and sanitization proposal

**Status:** audit complete; **current PV-1301 PASS preserved** (no re-signing in
this stage). Scope: public repository identifiers, API-key fragments and
operational metadata related to OpenRouter.

## 1. What is public

* **No full API key is public.** `.env` and `.git-token` are ignored, untracked
  and absent from git history. Search found only: a masked label
  `sk-or-v1-…` (prefix + last three characters), the non-secret key fingerprint
  `sha256:33b83cae96d67710`, and a synthetic test fixture
  `sk-or-v1-test-secret-value` (not a real key). No owner email/account ID was
  found; the GitHub login `SergeyGer` is public by design.
* **Binding identifiers** in the signed owner attestation and verifier outputs:
  target-key fingerprint, masked label and Default Workspace UUID. These are
  not credentials, but the masked label is a key fragment and the workspace UUID
  is an account-level identifier.
* **Copies:** the same binding identifiers appear in
  `openrouter_privacy_owner_evidence.json` (signed), `openrouter_privacy.json`,
  `openrouter_models.json`, `acceptance-matrix.json`/`manifest.json` (evidence
  aggregates), and — reduced by this stage — in a few narrative files.
* **No account-wide ZDR, independent audit or absolute confidentiality claim**
  is made. Public materials separate **API/gateway-verified** controls from
  **owner-attested** controls (see `openrouter_privacy.md`, release report,
  `security-testing.md`, `openrouter-zdr-owner-actions.md`).

## 2. Minimization applied in this stage

* Removed the unsigned working draft and blank template
  (`openrouter_privacy_owner_evidence.DRAFT_03.json`,
  `.TEMPLATE.json`) from the **current** public tree; they remain in git
  history (no history rewrite). They duplicated identifiers and were not needed
  after the signed attestation.
* Removed masked label and workspace UUID from `openrouter_usage_residual.json`
  (fingerprint retained) and from narrative docs (release report, runbook,
  security-testing, security README); commands now use placeholders supplied
  from the signed evidence.
* Replaced the real workspace UUID in `tests/security/test_openrouter_privacy.py`
  with a synthetic fixture; tests no longer embed the owner's workspace.
* Removed the real label/workspace from `openrouter_privacy.md` prose where not
  required for binding.

## 3. What still contains binding identifiers (and why)

| Location | Identifier | Why it remains |
| --- | --- | --- |
| `openrouter_privacy_owner_evidence.json` (signed) | fingerprint, masked label, workspace UUID | Owner-signed attestation; verifier binds target-key claims to the observed key/workspace. Redacting it would invalidate the signature and PV-1301. |
| `openrouter_privacy.json` | fingerprint, masked label, workspace UUID | Verifier output; target identity binding and target-vs-owner match. |
| `openrouter_models.json` | fingerprint, masked label, workspace UUID | Owner-target match and model-availability binding. |
| `manifest.json`, `acceptance-matrix.json` | copies of the above | Evidence integrity/checksums and acceptance gate; regenerated from the evidence. |

## 4. Proposal (requires owner decision, not implemented)

To remove the masked fragment and workspace UUID from the **public** evidence
while retaining verifiability:

1. **Attestation v2.0 (or v2.1):** keep the key fingerprint; replace the masked
   label and workspace UUID with domain-separated SHA-256 commitments
   (`label_commitment`, `workspace_commitment`) plus the signed raw file's
   SHA-256. The verifier computes the same commitments from `GET /api/v1/key`
   and checks them; no raw label/workspace is published.
2. Owner re-signs the v2 attestation (agent does not sign). The old signed v1
   file and its hash are archived privately by the owner, or only its hash is
   public.
3. Update the verifier to accept either v1 (legacy, full identifiers) or v2
   (commitments), rerun the read-only verification, and update evidence/
   acceptance. PV-1301 status must remain PASS only if all 18 checks are still
   confirmed; no owner-attested/API distinction changes.
4. Remove the raw identifiers from the current public evidence copies and
   regenerate manifest/checksums/acceptance.

**Interim recommendation:** current public evidence is safe to retain for the
owner-approved rc.4 record (no key value; binding identifiers only). If the
owner wants minimal public metadata, approve the v2 path before `v1.0.0`; the
agent will not rewrite history or re-sign on the owner's behalf. Full API key
and `.env`/`.git-token` never appear in the public tree or history.

## 5. API/gateway-verified vs owner-attested (public summary)

* **API/gateway-verified:** target identity binding, request config (ZDR,
  data_collection=deny, allow_fallbacks=false, allowlists, prompt logging off,
  safety retention off), effective `zdr_required` true all five groups, paid/free
  training disabled, budget/usage, gateway key hash match, model allowlist,
  canonical-slug mapping, Azure route availability.
* **Owner-attested (signed, not independently verified without a Management
  Key):** dedicated `PrivateVault-CFO-Privacy` policy assigned directly to the
  key (not workspace default), key-only scope/global unchanged, Safety
  Retention exceptions off, OpenRouter use of inputs/outputs off, Broadcast
  off, prompt publication off, allowlist/provider policy, inheritance,
  exclusive account/key use, residual review acceptance.
