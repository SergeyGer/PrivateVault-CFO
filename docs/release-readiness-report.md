# Release Readiness Report — PrivateVault CFO v1.0.0-rc.4 → v1.0.0

**Date:** 2026-12-25 (Europe/Berlin) · **Prepared by:** development agent ·
**Decision authority:** owner (Sergey Ger).

## Decision

**NOT READY to create `v1.0.0`.** The rc.4 release candidate is published
(`v1.0.0-rc.4`, tag commit `aa55b3a`, tested runtime/provenance commit
`816a6e6`; main `672315c` plus the PV-1301 verification/evidence update) and
**12/12 AC PASS**, with four of five mandatory gates **PASS**. The only
mandatory-gate blocker is **PV-1301-OPENROUTER-ZDR**.

PV-1301's OpenRouter **technical/API side now passes**: effective ZDR is true for
all five groups, both training flags are disabled, allowed models are available
and only the two approved models are returned, canonical mapping matches the
public catalog, Azure routes are available, and the gateway key hash matches the
target key/dashboard label. The gate remains **BLOCKED** because the sanitized
owner attestation is **unsigned** and **eight owner confirmations** are still
open (see `docs/pv-1301-owner-confirmation.md`). No account-wide ZDR claim is
made.

`v1.0.0` additionally requires the owner's separate explicit approval. No
`v1.0.0` tag or GitHub release exists. No paid inference/benchmark calls, GPU
rental or hardware purchase was made for this verification.

## Release identity

| Item | Value |
| --- | --- |
| rc.4 tag | `v1.0.0-rc.4` → `aa55b3a` (annotated tag `d3712cc`) |
| Tested runtime/provenance commit | `816a6e6` (clean-checkout 9/9, 0 blockers) |
| Release/tag commit | `aa55b3a` (adds only provenance/acceptance/docs; 0 runtime-file changes vs `816a6e6`) |
| Post-release main | `672315c` + PV-1301 verification/evidence commit (tooling/evidence/docs only; tag unchanged) |
| Versions | Python `1.0.0rc4`, API `1.0.0rc4`, web `1.0.0-rc.4`, UI `v1.0.0-rc.4` |
| CI | 7/7 required checks green on `816a6e6`, `aa55b3a`, `672315c`; branch protection enabled |
| `v1.0.0` | **not created / not authorized**; GitHub releases list is empty |

## Mandatory gates (separate from AC-01..AC-12)

| Gate | Status | Evidence |
| --- | --- | --- |
| RAG-HARD-01 | **PASS** | Frozen held-out 235 (177 answerable/58 unanswerable) + expanded 58: Tx R@10 1.000000, Doc R@10 0.994350, Tx precision 0.988701, Doc precision 0.985876, unanswerable detection 1.000000, false abstention 0.000000, false citations 0, cross-profile 0, oracle 1.000000; old 9 → 9/9; expanded 58/58; BGE-M3 primary; MiniLM/hashing identical decisions |
| PV-1302-ARM-E | **PASS** | 3/3 repeats, 120/120 E+F; R1 0.89375, R2/R3 0.854167, combined 0.867361 (CI 0.854167–0.879861), validity 0.575 / 0.469444; 191/360 invalid rejected, 0 accepted; 7B reference: 12 attempted, 9 complete, 3 `PROPOSAL_JSON_PARSE_ERROR`, 0 timeouts; selected model remains 3B |
| NET-ENFORCE-01 | **PASS** | Egress 107/107, redirect 16/16, netns 8/8; host firewall **not applied** (optional, needs owner approval + tested rollback) |
| PV-1305-PROVENANCE | **PASS** | tested runtime == commit `816a6e6`; worktree clean; clean-checkout 9/9; images 11/11 + 14 containers, 0 version mismatches; models PASS; rc.3 cloud evidence preserved (1 133 A–D/F checks, 5 reviewed RAG changes); 4 skipped tests explained; 0 blockers |
| PV-1301-OPENROUTER-ZDR | **BLOCKED** | API checks pass (below); owner attestation unsigned + 8 confirmations; residual unresolved; no account-wide claim |

## AC-01..AC-12

**12 PASS, 0 FAIL, 0 BLOCKED, 0 NOT RUN** (final matrix regenerated
2026-12-25T08:53:01Z; report `docs/acceptance-matrix.md`). AC-11/AC-12 pass on
the rc.4 synthetic demo and 60-second video. 12/12 does not authorize `v1.0.0`.

## PV-1301 — current OpenRouter state

Read-only verification at 2026-12-25T08:49:32Z
(`evidence/v1.0.0-rc.4/security/openrouter_privacy.json`):

* target key `sk-or-v1-9eb...e54`, fingerprint `sha256:33b83cae96d67710`,
  workspace `440802ba-bfcf-56c7-8d11-854f0a2704ee`, standard inference key;
* effective `data_policy.zdr_required` = **true** for Anthropic, OpenAI,
  Google, xAI and Other (previous 06:48Z/08:09Z checks were false for all five);
* `paid_model_training_disabled=true`, `free_model_training_disabled=true`
  (free training changed to disabled after the guardrail was saved);
* usage USD 4.16545738, limit USD 30 weekly, daily 0; **no additional spend
  since rc.3**;
* `OPENROUTER_MANAGEMENT_KEY` absent; no `/credits` or per-key assignment GET
  call; verifier run used `--guardrail-name "PrivateVault-CFO-Privacy"`;
* `no_fallbacks`, `app_request_config`, `target_key_identity` and
  `paid_model_training_disabled` are API/gateway-verified;
* guardrail assignment/scope (including "not workspace default"), workspace
  scope/global-unchanged, Safety Retention (Google/OpenAI/Other), OpenRouter
  use of inputs/outputs, prompt publication, logging/Broadcast, inheritance and
  key exclusivity are **owner-attested only** (no Management Key):
  verdict remains `blocked`/`unverified` with 12 unconfirmed checks until the
  signed attestation is supplied.

Model/availability verification (`openrouter_models.json`): **PASS** —
`/api/v1/models/user` returns exactly `openai/gpt-4.1-mini` and
`openai/gpt-4.1-nano`; batch variant `openai/gpt-4.1-mini:batch` exists publicly
but is absent from the key allowlist; canonical slugs
`...-2025-04-14` match the public catalog; Azure routes are available for both
(`status=0`, `uptime_last_30m=100`); provider allowlist `azure` is owner-attested
and enforced by the application request config. Privacy requirements were not
loosened to obtain availability.

Key exclusivity / residual: owner explicitly confirms creating the key only for
PrivateVault CFO, giving it only to the project developer and using it nowhere
else; no other consumers are known. Runtime hash inspection finds the target key
only in `pvcfo-privacy-gateway` (demo blank); usage is unchanged since rc.3.
The rc.3 usage residual **USD 0.01252510 remains unattributed**; it is reviewed
and documented in `docs/openrouter-usage-residual.md` /
`openrouter_usage_residual.json`. The owner's exclusivity confirmation is not
treated as establishing the residual's origin.

Owner evidence: `openrouter_privacy_owner_evidence.DRAFT_03.json` (unsigned;
`attested_by`/`attested_at` blank) with 8 remaining confirmations listed in
`docs/pv-1301-owner-confirmation.md`. The unsigned evaluator dry-run shows that
if those 8 items are confirmed, all 18 mandatory checks would be confirmed with
no conflicts and the verifier would emit `ready_for_closure` /
`owner_attested_ready`. This is a dry-run, not a signature and not an
independent verification of the owner-attested fields.

## Other release results

* **Security:** ST-01..ST-16 16/16; N8N owner-password rotated; obsolete salt
  backup validated and removed; final secret scan **PASS, 188 findings, 0
  real/suspected** (59 placeholder, 86 synthetic, 34 test fixture, 5 docs,
  4 SHA-256 integrity hashes; gitleaks 8.24.2); `.env`/`.git-token` ignored and
  untracked; host firewall not applied.
* **Provenance:** clean-checkout suites 9/9; 11 images/14 containers, 0 version
  mismatches; models PASS; rc.3 evidence preserved (A–D/F equivalence 1 133
  checks, 5 reviewed RAG changes); 4 skipped tests explained; 0 blockers.
* **Demo/video:** rc.4 isolated synthetic demo; local 15/15, public 15/15;
  22 screenshots; 60.000 s 1920×1080 H.264/AAC video with English SRT/VTT +
  `mov_text`; mobile playback; Social Preview prepared, **not uploaded**;
  quick-tunnel URLs are ephemeral. Owner visual/real-device review and Social
  Preview approval remain pending.
* **CI/governance:** 7/7 required checks green; `main` protected (PR-only,
  required checks/strict, linear history, no force push/deletion, admin
  enforcement, 0 approving reviews); issues #1–#5, #7, #10 closed; open #6
  (PV-1301), #8 (v1.0.0 gate), #9 (roadmap). PRs #11/#12 merged.

## What remains before `v1.0.0`

1. Owner reviews DRAFT_03, confirms the 8 remaining items and signs the owner
   evidence (`attested_by` + `attested_at`); agent reruns the read-only verifier
   with `--guardrail-name "PrivateVault-CFO-Privacy" --owner-evidence <signed>`.
2. If `ready_for_closure` with models PASS: PV-1301 gate flips to PASS
   (owner-attested labels preserved; no API conflicts, no account-wide claim).
3. A fresh provenance run on the final commit (the current PV-1305 report covers
   `816a6e6`/tag `aa55b3a`; the PV-1301 verification tooling/evidence and this
   report are post-tag changes and are not covered by that clean-checkout).
4. Owner visual review of rc.4 screenshots/video; Social Preview approval/upload;
   optional durable demo/video URLs; optional host firewall (not applied).
5. Explicit owner approval for `v1.0.0`; then tag/release only after approval.
