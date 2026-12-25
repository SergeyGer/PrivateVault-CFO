# Publication notes — DEV article

**Status: not published; owner review required.** Draft target: PrivateVault CFO v1.0.0.

## Suggested metadata

- **Title:** Building a Privacy-First Personal CFO with n8n, Local RAG and a Financial Privacy Gateway
- **Canonical description:** Open-source, synthetic-data personal CFO reference: n8n, local RAG, deterministic finance and a consent-gated Financial Privacy Gateway. v1.0.0.
- **Tags (exactly four):** `ai`, `privacy`, `fintech`, `n8n`
- **Cover image:** `docs/promotion/dev/article-cover.png` — 1600×900, Lead-provided; present in this PR (editable source: `article-cover.svg`). The cover was re-rendered with a dark gradient background and the main title is visible; confirm it once more before upload, then upload it as the DEV cover image.
- **Canonical URL:** set after publication.
- **Article path:** `docs/promotion/dev/privatevault-cfo-article.md`
- **Current word count:** 1,450 words including title, headings, image captions and disclosure; the narrative body is within the requested 1,100–1,500 range.

## Images and placement

The draft uses four inline images, at the 2–4 limit. All use `raw.githubusercontent.com/SergeyGer/PrivateVault-CFO/main/...` URLs, as allowed by the brief.

| Figure | Placement | Source path | Alt text | Status at drafting |
|---|---|---|---|---|
| 1 | End of **Architecture** | `docs/architecture/system-architecture.png` | PrivateVault CFO system architecture and trust boundaries | Committed in this docs/promotion PR; raw URL resolves after merge to main (verify HTTP 200 before publishing) |
| 2 | After the Workflow A description | `docs/screenshots/n8n/workflow-a-ingestion-detail.png` | n8n PVC_Workflow_A_Ingestion detail | Committed in this docs/promotion PR; raw URL resolves after merge to main (verify HTTP 200 before publishing) |
| 3 | After the Workflow C description | `docs/screenshots/n8n/workflow-c-advice-detail.png` | n8n PVC_Workflow_C_Advice detail | Committed in this docs/promotion PR; raw URL resolves after merge to main (verify HTTP 200 before publishing) |
| 4 | End of **Hybrid AI Without Unrestricted Data Exposure** | `docs/architecture/hybrid-ai-data-flow.png` | Hybrid AI data flow with consent-gated Financial Privacy Gateway | Committed in this docs/promotion PR; raw URL resolves after merge to main (verify HTTP 200 before publishing) |

**Lead actions — finalize links and media:**

1. Verify the four article images are committed in this PR and their SVG sources are present; if not, commit them: `docs/architecture/system-architecture.png`, `docs/architecture/hybrid-ai-data-flow.png`, `docs/screenshots/n8n/workflow-a-ingestion-detail.png` and `docs/screenshots/n8n/workflow-c-advice-detail.png`. Their editable SVGs and the four overview screenshots also exist in the working tree. Verify every raw image URL returns HTTP 200 from `main` before publication.
2. The article now uses the requested `system-architecture.png` and `hybrid-ai-data-flow.png` paths. The previously used `docs/architecture/end-to-end-architecture.png` remains a tracked alternative, but switching to it would require removing another figure to stay within the four-image limit.
3. `docs/promotion/dev/article-cover.png` (1600×900) is present in this PR. Do not publish until the owner approves it and the PR is merged.
4. The `workflow-*-overview.png` captures available in the working tree include the n8n workspace label and avatar. The draft uses the tighter detail captures to avoid publishing those elements. Review the overview images before any use and keep the no-account-identifier rule.
5. If DEV requires media-library hosting rather than raw GitHub URLs, upload the same files and retain the alt text and captions. If assets are renamed, update all four `raw.githubusercontent.com/...` links.

No ephemeral tunnel links, host-specific IP addresses, keys, workspace/account identifiers or raw PII should be added. The architecture diagrams contain generic loopback labels, not a host-specific address; confirm owner approval for both diagrams as published. Raw GitHub links in the article resolve after the docs/promotion PR is merged to main; verify before publishing. The updated video is `docs/video/privatevault-cfo-60s-v2.mp4` (60.0 s, 1920×1080, H.264/AAC, 30 fps, SRT/VTT + embedded captions, poster); the release MP4 remains the fallback. n8n screenshots show only the generic "Personal" workspace breadcrumb and avatar initials; no API keys, tokens, passwords, PII or private addresses (verified).

## Fact-check notes

| Claim in the draft | Evidence source |
|---|---|
| v1.0.0 is stable and public; release status and scope | `docs/release-notes-v1.0.0.md`; `docs/release-readiness-report.md`; `evidence/v1.0.0/`; GitHub release |
| Tag/runtime identity: tag `v1.0.0` points to commit `86060dc`; runtime tested at `a7d2327` | `docs/release-readiness-report.md`; `evidence/v1.0.0/provenance/`. Not currently cited in the article; add only after owner review. |
| 12/12 acceptance criteria and 5/5 mandatory gates | `docs/acceptance-matrix.md`; `evidence/v1.0.0/acceptance/acceptance-matrix.md` |
| Architecture, n8n boundary, typed DTOs, local validation, audit chain | `docs/architecture.md`; `docs/n8n-workflows.md`; `workflows/n8n/pvcfo_workflow_a_ingestion.json`; `workflows/n8n/pvcfo_workflow_c_advice.json`; `docs/privacy-gateway.md`; `docs/privacy.md`; `docs/adr/ADR-002-separate-compiler-gateway-local-default.md` |
| n8n node sequences, bounded polling, no payload persistence | `workflows/n8n/*.json`; `docs/n8n-workflows.md` |
| RAG-HARD-01 counts, metrics, misses and limitations | `evidence/v1.0.0-rc.4/rag-hard/report.md`; `docs/rag-hard-gate.md`. The accepted rc.4 baseline is reused by v1.0.0; no new v1.0.0 retrieval run is claimed. |
| Arm E counts, utility, validity, 7B pilot, CPU-only and latency figures | `evidence/v1.0.0-rc.4/arm-e/README.md`; `docs/arm-e.md`; `docs/release-notes-v1.0.0.md`. The selected model is the 3B model; the 7B row is post-selection only. |
| Deterministic Arm F utility 1.0 and paired incremental value −0.132639 | `docs/arm-e.md` (section 5 and validity analysis) |
| ST-01–ST-16 16/16; egress 107/107; redirect 16/16; netns 8/8; secret scan 190 findings/0 real or suspected | `evidence/v1.0.0-rc.4/security/README.md`; `evidence/v1.0.0-rc.4/security/secret_scan_summary.md` |
| CodeQL 8 open alerts, all synthetic/test or immutable rc.3 historical; UFW pre-existing and SSH 22 only; no host firewall change; loopback services | `docs/security-triage-v1.0.0.md`; `docs/known-limitations.md`; `docs/release-readiness-report.md` |
| OpenRouter key-scoped ZDR: API/gateway-verified request settings; owner-attested guardrail scope, Safety Retention, logging, inheritance and key exclusivity; no Management Key; no account-wide claim | `docs/openrouter-zdr-owner-actions.md`; `docs/release-notes-v1.0.0.md`; `docs/security-final-review.md` |
| Historical live benchmark spend USD 4.15282928 against a USD 5.00 cap; residual USD 0.01252510 unresolved; no new v1.0.0 live calls | `docs/benchmark-live.md`; `docs/openrouter-usage-residual.md`; `docs/release-notes-v1.0.0.md` |
| Retention, host trust and other limits | `docs/known-limitations.md`; `docs/privacy.md` |

**Do not add:** certification or regulatory approval; independent audit; account-wide ZDR; absolute anonymity, absolute security or "zero leakage"; claims that mock/replay results or local CPU runs are live cloud calls; owner titles, professional history or achievements not already documented; raw PII; keys; account or workspace identifiers; ephemeral Cloudflare Quick Tunnel URLs; or any paid-inference/procurement suggestion. No new paid calls, GPU rental or procurement are claimed for v1.0.0.

## Publication checklist

- [ ] Owner review of title, claims, tone and disclosure.
- [ ] Confirm the article still reads as a synthetic-data reference implementation, not a certified product.
- [ ] Verify the 1600×900 cover renders the main title (dark gradient background; fixed before PR), commit it, and approve it.
- [ ] Verify the two architecture diagrams and n8n detail screenshots are committed; confirm all four raw image URLs resolve from `main`.
- [ ] Confirm exact four tags: `ai`, `privacy`, `fintech`, `n8n`.
- [ ] Recheck word count (currently 1,450) and the ten-section structure.
- [ ] Preview rendered Markdown: headings, image alt text, captions, links and code formatting.
- [ ] Confirm no ephemeral URLs, host IPs, keys, workspace/account identifiers or raw PII.
- [ ] Confirm no prohibited claims and no new-live-call implication.
- [ ] Publish only after approval; then set the canonical URL and save the published URL for the owner.
- [ ] No paid promotion, paid inference or procurement is proposed.

**Not published; owner review required.**
