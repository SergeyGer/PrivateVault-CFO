# Publication notes — DEV article

**Status: not published; owner review required.** Draft target: PrivateVault CFO v1.0.0. No external publication was performed.

## Suggested metadata

- **Title:** Building a Privacy-First Personal CFO with n8n, Local RAG and a Financial Privacy Gateway
- **Canonical description:** Open-source, synthetic-data personal CFO reference: n8n, local RAG, deterministic finance and a consent-gated Financial Privacy Gateway. v1.0.0.
- **Tags (exactly four):** `ai`, `privacy`, `fintech`, `n8n`
- **Cover image:** `docs/promotion/dev/article-cover.png` — 1600×900; editable `article-cover.svg`. The cover has a dark gradient background and the main title is visible; owner to confirm and upload as the DEV cover.
- **Canonical URL:** set after publication.
- **Article path:** `docs/promotion/dev/privatevault-cfo-article.md`
- **Current word count:** **1,450 words** including title, headings, image captions and disclosure — within the requested 1,000–1,500 range. The refinement replaces detailed operational/financial metadata with accuracy notes and evidence links while keeping the total at 1,450 words.

## Images and placement

The draft uses four inline images (the 2–4 limit). All use `raw.githubusercontent.com/SergeyGer/PrivateVault-CFO/main/...` URLs. The n8n figures are now the **compact presentation crops**; full-size originals remain in `docs/screenshots/n8n/` and are linked from the image README.

| Figure | Placement | Source path | Alt text | Status |
|---|---|---|---|---|
| 1 | End of **Architecture** | `docs/architecture/system-architecture.png` | PrivateVault CFO system architecture and trust boundaries | Updated in this refinement PR; raw URL resolves after merge to `main` (verify HTTP 200 before publishing) |
| 2 | After the Workflow A description | `docs/screenshots/n8n/workflow-a-ingestion-overview-compact.png` (1920×541; full original `workflow-a-ingestion-overview.png` 3840×2160) | n8n PVC_Workflow_A_Ingestion overview | Compact presentation crop from the real local capture; in this PR; verify HTTP 200 after merge |
| 3 | After the Workflow C description | `docs/screenshots/n8n/workflow-c-advice-overview-compact.png` (1920×573; full original `workflow-c-advice-overview.png` 3840×2160) | n8n PVC_Workflow_C_Advice overview, including the consent gate | Compact presentation crop from the real local capture; in this PR; verify HTTP 200 after merge |
| 4 | End of **Hybrid AI Without Unrestricted Data Exposure** | `docs/architecture/hybrid-ai-data-flow.png` | Hybrid AI data flow with pre/post-egress distinction | Updated in this refinement PR (pre-egress denial vs post-egress fallback); verify HTTP 200 after merge |

**Lead actions — finalize links and media:**

1. Verify the four article images and their updated versions are committed; raw URLs return HTTP 200 from `main` after merge. Editable SVG sources exist for both architecture diagrams; compact and full-size n8n captures are in `docs/screenshots/n8n/`.
2. The article uses compact overviews for Workflow A/C; full-size originals and compact details are linked from `docs/screenshots/n8n/README.md`. The compact overviews are composed from the real captures (top-bar strip + graph crop; empty canvas removed) — they are not regenerated or edited UI.
3. `docs/promotion/dev/article-cover.png` (1600×900) is final; do not publish until owner approval and merge.
4. Review the n8n overview captures for the generic workspace label/avatar if that matters; the article currently uses compact overviews, which retain the top bar ("Personal" / workflow name / avatar initials). No account identifier, key, token, password, PII or private address is present.
5. If DEV requires media-library hosting rather than raw GitHub URLs, upload the same files and retain alt text/captions; update all four image links if assets are renamed.

No ephemeral tunnel links, host-specific IP addresses, keys, workspace/account identifiers or raw PII may be added. Raw GitHub links resolve after merge; verify before publishing. The updated video is `docs/video/privatevault-cfo-60s-v2.mp4`; the release MP4 remains the fallback. The article now links the **OpenRouter usage/residual evidence** instead of stating exact historical spend/residual amounts.

## Fact-check notes

| Claim in the draft | Evidence source |
|---|---|
| v1.0.0 is stable and public; release status and scope | `docs/release-notes-v1.0.0.md`; `docs/release-readiness-report.md`; `evidence/v1.0.0/`; GitHub release |
| Architecture, n8n boundary, typed DTOs, local validation, audit chain | `docs/architecture.md`; `docs/n8n-workflows.md`; `workflows/n8n/*.json`; `docs/privacy-gateway.md`; `docs/privacy.md`; ADR-002 |
| **Pre-egress denial vs post-egress fallback** (article, Figure 4): pre-egress consent/policy/schema/risk/destination/budget denial → no provider call, no DTO sent, no disclosure reserved; post-egress provider timeout/error → `DEGRADED_LOCAL`; malformed/schema/semantic-invalid proposal → `REJECTED_RESPONSE`; approved DTO may already have been sent and budget reserved; local fallback/rejection does not undo disclosure | `docs/privacy-gateway.md` (states/reason codes, reservation before provider call); `pvcfo/gateway/service.py` (reservation step before provider call); `evidence/v1.0.0/acceptance/` / `docs/known-limitations.md`; `docs/wiki/Hybrid-AI-Data-Flow` |
| **Consent token required for every hybrid request; gateway validation independent of n8n** | `docs/privacy-gateway.md`; `workflows/n8n/pvcfo_workflow_c_advice.json`; `docs/n8n-workflows.md`; `docs/wiki/Financial-Privacy-Gateway`; `docs/wiki/Advisory-Workflow` |
| n8n node sequences, bounded polling, no payload persistence, consent gate | `workflows/n8n/*.json`; `docs/n8n-workflows.md`; compact/full captures in `docs/screenshots/n8n/` |
| RAG-HARD-01 counts, metrics and limitations; **false citations 0 applies to unanswerable sets**; three answerable `FX Transfer` queries with extra citations (per-query precision 0.333); one document miss; authoring bias | `evidence/v1.0.0-rc.4/rag-hard/report.md`; `evidence/v1.0.0-rc.4/rag-hard/README.md` (known limitations); `docs/rag-hard-gate.md` |
| Arm E counts, utility, validity, 7B pilot, CPU-only; deterministic Arm F utility 1.0 and paired incremental value −0.132639 | `evidence/v1.0.0-rc.4/arm-e/README.md`; `docs/arm-e.md`; `docs/release-notes-v1.0.0.md` |
| Security evidence: controls, egress/redirect/netns tests, secret scan, CodeQL 8 open (synthetic/test or rc.3 historical, none runtime), UFW SSH-22-only, no host firewall change, loopback | `evidence/v1.0.0-rc.4/security/`; `docs/security-triage-v1.0.0.md`; `docs/known-limitations.md`; `docs/release-readiness-report.md` |
| OpenRouter key-scoped ZDR: API/gateway-verified request settings; owner-attested guardrail scope, Safety Retention, logging, inheritance/key exclusivity; no Management Key; no account-wide claim | `docs/openrouter-zdr-owner-actions.md`; `docs/release-notes-v1.0.0.md`; `docs/security-final-review.md` |
| Historical live work stayed within its approved budget cap; a small unexplained usage residual is documented as unresolved; no new v1.0.0 live calls — exact amounts deliberately omitted from the article and linked to evidence | `docs/benchmark-live.md`; `docs/openrouter-usage-residual.md`; `evidence/v1.0.0-rc.4/security/openrouter_usage_residual.json`; `docs/release-notes-v1.0.0.md` |
| Retention, host trust and other limits | `docs/known-limitations.md`; `docs/privacy.md` |

**Do not add:** certification or regulatory approval; independent audit; account-wide ZDR; absolute anonymity, absolute security or "zero leakage"; claims that mock/replay results or local CPU runs are live cloud calls; claims that all fallback paths avoid disclosure or budget reservation; claims that n8n is required for gateway validation; owner titles, professional history or achievements not already documented; raw PII; keys; account or workspace identifiers; ephemeral Cloudflare Quick Tunnel URLs; or any paid-inference/procurement suggestion. No new paid calls, GPU rental or procurement are claimed for v1.0.0.

## Publication checklist

- [ ] Owner review of title, claims, tone and disclosure.
- [ ] Confirm the article still reads as a synthetic-data reference implementation, not a certified product.
- [ ] Confirm the cover (1600×900, dark gradient, title visible), approve it.
- [ ] Verify the updated architecture diagrams and the two compact n8n overviews are committed; confirm all four raw image URLs resolve from `main`.
- [ ] Confirm exact four tags: `ai`, `privacy`, `fintech`, `n8n`.
- [ ] Recheck word count (currently **1,450**) and the ten-section structure.
- [ ] Preview rendered Markdown: headings, compact n8n images, alt text, captions, links and code formatting.
- [ ] Recheck the three technical-accuracy edits: (1) pre-egress denial vs post-egress fallback; (2) consent token required for every hybrid request and gateway validation independent of n8n; (3) false citations 0 on unanswerable sets, with answerable extra citations and one document miss preserved.
- [ ] Confirm no exact historical spend/residual amount remains in the article (linked to evidence instead).
- [ ] Confirm no ephemeral URLs, host IPs, keys, workspace/account identifiers or raw PII.
- [ ] Confirm no prohibited claims and no new-live-call implication.
- [ ] Publish only after approval; set the canonical URL and save the published URL for the owner.
- [ ] No paid promotion, paid inference or procurement is proposed.

**Not published; owner review required.**
