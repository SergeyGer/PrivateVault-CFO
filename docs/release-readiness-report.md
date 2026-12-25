# Release Readiness Report — PrivateVault CFO v1.0.0-rc.4 → v1.0.0

**Date:** 2026-12-25 · **Prepared by:** development agent ·
**Decision authority:** owner (Sergey Ger) · **Final for rc.4 closure.**

## Decision

**READY FOR OWNER APPROVAL — `v1.0.0` is NOT yet authorized.** All acceptance
criteria and all five mandatory gates **PASS**; PV-1301 is closed on the basis
of the signed owner attestation (owner-attested checks clearly labelled; no
account-wide ZDR claim). `release_ready_for_owner_approval=true` in the
acceptance matrix. The remaining blockers in the release decision are the
explicit owner approvals listed below, not technical failures.

`v1.0.0` requires the owner's separate explicit approval. No `v1.0.0` tag or
GitHub release exists. No paid inference/benchmark calls, GPU rental or hardware
purchase was made for this verification or closure.

## Release identity

| Item | Value |
| --- | --- |
| rc.4 tag | `v1.0.0-rc.4` → `aa55b3a` (annotated tag `d3712cc`) |
| Tested runtime/provenance commit | `816a6e6` — clean-checkout 9/9, 0 blockers |
| Tag commit | `aa55b3a` — adds only provenance/acceptance/docs (0 runtime-file changes vs `816a6e6`) |
| Main before PV-1301 closure | `da522f0` (verification/model/residual/release-readiness report, PR #13) |
| PV-1301 closure commit | final merge of PR #14 (signed owner evidence, final acceptance, README/CHANGELOG/wiki/report/visual links) |
| Versions | Python `1.0.0rc4`, API `1.0.0rc4`, web `1.0.0-rc.4`, UI `v1.0.0-rc.4` |
| CI | 7/7 required checks green on `816a6e6`, `aa55b3a`, `672315c`, `da522f0` and the closure commit; `main` protected |
| `v1.0.0` | **not created / not authorized**; GitHub releases list is empty |

## Acceptance matrix

**12 PASS, 0 FAIL, 0 BLOCKED, 0 NOT RUN** (final matrix regenerated
2026-12-25T09:49:33Z; `docs/acceptance-matrix.md`). AC-11/AC-12 pass on the
rc.4 synthetic demo and 60-second video. 12/12 alone does not authorize
`v1.0.0`.

| Gate | Status | Summary |
| --- | --- | --- |
| RAG-HARD-01 | **PASS** | Frozen held-out 235 (177 answerable/58 unanswerable) + expanded 58: Tx R@10 1.000000, Doc R@10 0.994350, Tx precision 0.988701, Doc precision 0.985876, unanswerable detection 1.000000, false abstention 0.000000, false citations 0, cross-profile 0, oracle 1.000000; old 9 → 9/9; expanded 58/58; BGE-M3 primary; MiniLM/hashing identical decisions |
| PV-1302-ARM-E | **PASS** | 3/3 repeats, 120/120 E+F; R1 0.89375, R2/R3 0.854167, combined 0.867361 (CI 0.854167–0.879861), validity 0.575 / 0.469444; 191/360 invalid rejected, 0 accepted; 7B reference: 12 attempted, 9 complete, 3 `PROPOSAL_JSON_PARSE_ERROR`, 0 timeouts; selected model remains 3B |
| PV-1301-OPENROUTER-ZDR | **PASS** | Final read-only run 2026-12-25T09:39:47Z with signed owner evidence: `ready_for_closure` / `owner_attested_ready`; 18/18 mandatory checks pass or owner-attested; 0 unconfirmed; 0 conflicts; models/Azure PASS; residual accepted as documented unresolved; no account-wide claim |
| PV-1305-PROVENANCE | **PASS** | tested runtime == `816a6e6`; worktree clean; clean-checkout 9/9; images 11/11, 14 containers, 0 version mismatches; models PASS; rc.3 evidence preserved (1 133 A–D/F checks, 5 reviewed RAG changes); 4 skipped explained; 0 blockers |
| NET-ENFORCE-01 | **PASS** | Egress 107/107, redirect 16/16, netns 8/8; host firewall **not applied** (optional) |

## PV-1301 / OpenRouter closure

Owner evidence: `evidence/v1.0.0-rc.4/security/openrouter_privacy_owner_evidence.json`
— signed `attested_by=SergeyGer`, `attested_at=2026-12-25T09:30:17.963Z`,
sanitized, 12 claims, SHA-256 fingerprint `sha256:4e9022c98c4150c1`; template
preserved; DRAFT_03 kept as unsigned history. Owner decisions: account
exclusively for PrivateVault CFO; key exclusivity confirmed; residual
USD 0.01252510 reviewed and accepted as documented unresolved (no further
investigation for this release); ZDR policy applies to the dedicated project
key; Management Key not provided.

Final verification (`openrouter_privacy.json`, emit 2026-12-25T09:39:47Z;
`--guardrail-name "PrivateVault-CFO-Privacy"`; no Management Key, no inference,
no paid calls; exit 0):

* **API/gateway-verified:** application request config (allowlists
  `openai/gpt-4.1-mini`, `openai/gpt-4.1-nano` + provider `azure`; ZDR; data
  collection deny; no fallbacks; prompt logging off; safety retention off);
  target identity `sk-or-v1-9eb...e54` / `sha256:33b83cae96d67710` / Default
  Workspace; effective `data_policy.zdr_required` **true for all five groups**;
  paid and free training disabled; budget/usage unchanged USD 4.16545738 (limit
  USD 30 weekly, daily 0); runtime key hash only in `pvcfo-privacy-gateway`
  (14 containers scanned).
* **Owner-attested (12 checks, labelled):** dedicated
  `PrivateVault-CFO-Privacy` guardrail assigned directly to the key (not
  workspace default); key-only scope/global unchanged; Safety Retention
  exceptions Google/OpenAI/All other off; guardrail ZDR all five; OpenRouter use
  of inputs/outputs off; no active Broadcast; free-model prompt publication off;
  allowlists; inheritance (account ZDR false, guardrail true, effective true;
  account Safety Retention defaults true, guardrail false, effective false; ZDR
  OR / retention AND); key/account exclusivity.
* **Models/Azure (`openrouter_models.json`, PASS):** `/api/v1/models/user` returns
  exactly the two approved IDs; canonical slugs `...-2025-04-14` match the
  public catalog; `openai/gpt-4.1-mini:batch` public but absent from the key;
  Azure routes `status=0`, `uptime_last_30m=100`; privacy requirements not
  loosened.
* **Residual:** USD 0.01252510 remains unattributed; reviewed and accepted as
  documented unresolved (`docs/openrouter-usage-residual.md`,
  `openrouter_usage_residual.json`); no extra spend since rc.3. Key-exclusivity
  confirmation is not treated as proof of the residual's origin.

## Remaining limitations (for the owner's release decision)

1. **`v1.0.0` is not authorized.** The owner's explicit approval is required
   before creating any `v1.0.0` tag/release; no v1.0.0 tag/release exists.
2. **Fresh provenance before `v1.0.0`.** The PV-1305 report covers tested
   runtime `816a6e6` / tag `aa55b3a`. Post-tag commits (`672315c`, `da522f0`,
   the PV-1301 closure commit and the future v1.0.0 tag commit) add verification
   tooling, evidence and documentation only (no application runtime change).
   A fresh provenance/clean-checkout run on the final v1.0.0 commit and a fresh
   `v1.0.0` tag are required before release; rc.4 tag must not be reused for
   `v1.0.0`.
3. **Owner visual/real-device acceptance and Social Preview upload** are
   pending: demo/video links, 22 screenshots and artwork are in
   `docs/visual-acceptance.md` and `evidence/v1.0.0-rc.4/{screenshots,video,public-demo,social-preview}`.
4. **No account-wide ZDR claim.** The guarantee is the dedicated project key
   and guardrail; account privacy was not independently verified or changed.
   Safety Retention/logging/publication/inheritance/guardrail scope and key
   exclusivity are owner-attested, not independently API-verified (no
   Management Key); the key-scoped API cannot prove absence of external use.
5. **Usage residual USD 0.01252510** remains unattributed; accepted as
   documented unresolved. Provider Activity/Billing evidence would be needed to
   attribute it precisely.
6. **Host firewall not applied.** Optional; needs explicit owner approval and a
   tested rollback before any global/host change. Network enforcement PASS is
   at the container/egress-proxy/redirect/netns layers.
7. **Durable demo/video URLs not provided.** Public acceptance and video review
   used ephemeral Cloudflare Quick Tunnels; durable artifacts are the
   GitHub-hosted video/poster/captions and evidence. No YouTube upload, no
   per-visitor isolation or session reset in the shared synthetic demo.
8. **Evidence limitations carried forward:** RAG-HARD authoring bias, 3
   `FX Transfer` extra-citation queries and 1 doc miss; 7B is a post-selection
   reference with 3 parse failures (no 7B utility claim; selected model 3B);
   reasoning coverage partial (21/40) and negative incremental value; benchmark
   oracle/ceiling effects; NFR-02 performance and NFR-03 coverage not measured;
   rc.2/rc.3 historical gaps remain documented.
9. **Code scanning:** pre-existing open CodeQL alerts remain (range-server
   path-injection in video review server, mock-api clear-text logging, masking
   detector ReDoS, dev-static logging); they are not required CI checks and
   were not introduced by the PV-1301 changes. The new model verifier's
   SHA-256 fingerprint alert on the PR was a false positive (non-secret
   equality fingerprint; not password storage) and is not in the open alert
   list after merge; no open alert is attributed to the PV-1301 verification
   scripts.
10. **No paid calls / GPU / hardware:** no additional paid LLM calls or
    repeated benchmarks were performed for closure; no GPU/hardware spend.

## Public-repository readiness checks

* Repository public: <https://github.com/SergeyGer/PrivateVault-CFO>; default
  branch `main`; protection enabled (PR-only, 7 required checks, strict,
  linear history, no force-push/deletion, admin enforcement, 0 approving
  reviews, conversation resolution).
* CI 7/7 green on the release and post-release commits; `main` clean.
* Tags: `v1.0.0-rc.3`, `v1.0.0-rc.4`; **no `v1.0.0`**; GitHub releases empty.
* Final secret scan on the closure tree (`evidence/v1.0.0-rc.4/security/secret_scan.json`,
  commit before closure): **PASS, 190 findings, 0 real/suspected** (61
  placeholder, 86 synthetic, 34 test fixture, 5 docs, 4 SHA-256 integrity
  hashes); 17 commits, 2,298 tracked files, 2 untracked closure files committed
  immediately after; `.env` and `.git-token` ignored/untracked; the static
  secret check passes on the closure branch; no key values in evidence.
* Issues: #1–#5, #7, #10 closed; **#6 closed on PV-1301 closure**; #8 (v1.0.0
  owner gate) and #9 (roadmap) open. PRs #11–#14 merged.
* Visual acceptance links: `docs/visual-acceptance.md`.
* The only remaining release action is the owner's decision: approve `v1.0.0`
  (then fresh provenance + v1.0.0 tag), the visual/Social Preview items, and
  optionally the host firewall/durable URLs.

## Owner approvals still required

1. Explicit approval to create the `v1.0.0` tag and GitHub release (not granted;
   rc.4 only). After approval: fresh provenance on the final commit, v1.0.0 tag,
   CI verification, no change to the rc.4 tag.
2. Visual/real-device acceptance of rc.4 demo, screenshots and 60-second video.
3. Approval to upload the Social Preview artwork to GitHub (not uploaded by
   automation).
4. Optional: host firewall change (requires tested rollback) and durable
   demo/video URLs.
