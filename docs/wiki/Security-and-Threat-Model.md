# Security & Threat Model

PrivateVault CFO treats privacy/security as testable controls, not claims. The
implementation is a synthetic-data reference platform, **not** a certified
financial product or an independently audited service. This page summarises the
threat model, defensive mechanisms and residual risks; detailed control evidence
is in [Security](Security), [docs/security-testing.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/security-testing.md)
and [docs/security-final-review.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/security-final-review.md).

## Primary threats and defenses

| Threat | Defensive mechanism |
| --- | --- |
| Raw financial data sent to a cloud LLM | Local-first default; Privacy Compiler emits typed coarse features only; gateway + egress proxy enforce destination; raw statements/identifiers/merchant text/exact balances never cross; provider response locally validated. |
| Missing/over-broad consent | Workflow C consent gate (403 `CONSENT_REQUIRED` without token; no API call) + gateway independent consent-claim verification; local-only default; fail-safe downgrade. |
| Excessive disclosure / inference | Allowlisted DTO fields, risk bands/context, atomic disclosure budget reserved before provider call, policy/schema checks, gateway fail-closed before egress; pre-egress denial reserves nothing. Risk evaluation is a policy heuristic, **not** an anonymity/DP proof. |
| Disclosure already made cannot be undone by fallback | Post-egress provider failure or invalid proposal falls back/rejects locally after the approved DTO may already have been sent and budget reserved; audit records the budget use; local fallback is not a no-disclosure claim. |
| Prompt injection / malicious provider response | Provider output is untrusted structured JSON; schema validation, fixed template, deterministic ID/range/allocation validation and recalculation; no HTML rendered; invalid output rejected/degraded. |
| Credential exposure | Provider key only in the gateway process; n8n has no cloud credentials; `.env`/`.git-token` ignored; secret scan 190 findings / 0 real or suspected; public-evidence minimization; no Management Key. |
| Unauthorized local access | Loopback bindings via port-relay; single-workspace auth + CSRF + role checks; n8n editor not exposed; demo mode guards; anonymous API 401. |
| Exfiltration beyond the gateway | Egress proxy CONNECT allowlist (only provider path); Docker internal networks; app/demo/LLM/UI loopback; host firewall optional. |
| Tampering with decisions/history | Hash-chained API + gateway audit; disclosure/budget locks; deterministic recalculation; tests for tamper detection. |
| Malicious/malformed files | MIME-by-magic validation, size/page limits, encrypted/malicious PDF rejection, scripted-file tests, masking/OCR handling. |
| Supply-chain/CI risk | Pinned container tags, CI checks, protected main, PR review, secret/policy/schema/workflow scans, CodeQL/secret scanning, provenance. |
| Evidence/claim overreach | Synthetic-only data; no account-wide ZDR/independent-audit/absolute-confidentiality/certification claims; API/gateway-verified vs owner-attested controls separated; limitations recorded. |

## Current control evidence (v1.0.0 baseline)

* **ST-01–ST-16:** 16/16 PASS. **Active egress:** 107/107; **redirect lab:**
  16/16; **isolated netns:** 8/8.
* **Network exposure (read-only review):** pre-existing UFW active (only SSH 22);
  only SSH public; app/DB/demo/LLM/UI/cloudflared-control listeners loopback;
  Docker published ports loopback; internal networks; external-IP probes
  closed. Project nftables template not applied; no host firewall change.
* **Demo isolation:** public demo has no OpenRouter key, provider `mock`,
  demo mode, anonymous API 401, synthetic P10 only; separate Compose project.
* **Secret scan:** 190 findings, 0 real/suspected (61 placeholder, 86 synthetic,
  34 test fixture, 5 documentation example, 4 integrity hash; gitleaks 1.4k raw).
* **CodeQL final state:** 8 open alerts — synthetic/test corpus writers (9–12)
  and immutable rc.3 historical non-running video helper (3–6); **none on release
  runtime code**. Alerts 1/7/8/13 fixed and closed; 2/22/23 reviewed false
  positives; 24 closed. Roadmap: Issue #18; no artificial zero target.
* **OpenRouter:** PV-1301 PASS; 6 API/gateway-verified + 12 owner-attested;
  key-scoped only; no Management Key; residual USD 0.01252510 accepted as
  documented unresolved; v2 hash-commitment sanitization deferred.
* **Provenance:** fresh PASS on runtime tested `a7d2327`; clean-checkout 9/9;
  images/models/rc.3 PASS; 0 blockers; tag `v1.0.0` → `86060dc`.

## Residual risks / limitations

1. **Owner-attested properties:** guardrail scope, Safety Retention/logging,
   publication, inheritance and key exclusivity are not independently verified
   (no Management Key); the key-scoped API cannot prove absence of external use.
2. **No account-wide ZDR/independent audit/absolute confidentiality.** Global
   account privacy is unchanged; the guarantee is key-scoped.
3. **Risk evaluation** is a heuristic on synthetic fixtures — not
   anonymity/differential-privacy proof; known-anchor assumptions apply.
4. **Host firewall** template not applied; network enforcement relies on Docker
   isolation + egress allowlist; UFW is pre-existing and only SSH 22 is allowed.
5. **Historical/synthetic CodeQL alerts** remain (8); rc.3 helper must not be run.
6. **Demo** is a shared synthetic workspace without per-visitor reset; public
   tunnel links are ephemeral; no durable public deployment.
7. **No paid/GPU/independent security audit** was performed; budget $0; no new
   live inference for v1.0.0.
8. **Post-egress fallback is not a privacy reset:** a provider failure or invalid
   proposal can follow an approved DTO that was already sent and a disclosure
   budget already reserved; fallback/rejection does not undo disclosure.

See [Known Limitations](Limitations), [Security](Security),
[Financial Privacy Gateway](Financial-Privacy-Gateway),
[Hybrid AI Data Flow](Hybrid-AI-Data-Flow), [Evaluation & Benchmarks](Evaluation-and-Benchmarks)
and Issue [#18](https://github.com/SergeyGer/PrivateVault-CFO/issues/18).
