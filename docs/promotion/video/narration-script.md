# Narration script — 60-second demo v2

English synthetic voiceover (Edge TTS, `en-US-AndrewNeural`; new segments at
−4% / +5% / −5% rate). No human narrator; no paid LLM/API calls. The v1.0.0
baseline segments 1, 4, 5, 7 and 8 are reused unchanged; segments 2, 3 and 6 are
new for this update. Timings include the existing pauses and are aligned to the
edited video.

| # | Time (s) | Voice segment | Text |
| --- | --- | --- | --- |
| 1 | 0.0–5.0 | existing | Financial AI is powerful. But your raw banking data should never be its input. |
| 2 | 5.3–14.05 | **new** (−4%) | PrivateVault CFO runs on your machine. It reads synthetic bank statements with OCR, reconciles the balance, and builds a double-entry ledger. |
| 3 | 17.15–23.25 | **new** (+5%) | n8n orchestrates local workflows, while privacy policies govern every cloud AI request. |
| 4 | 23.45–32.8 | existing | Before any cloud reasoning, a dedicated privacy gateway permits only typed features: never raw statements, identifiers, or exact balances. |
| 5 | 32.95–39.65 | existing | The replay evidence shows a forbidden field blocked before any provider call, with a reason code and an audit trail. |
| 6 | 40.25–48.1 | **new** (−5%) | The deterministic engine stress-tests the plan, recalculates every number, and shows auditable forecasts and scenarios. |
| 7 | 48.25–53.3 | existing | Reproducible benchmarks and negative controls show what was measured, and what was not. |
| 8 | 54.6–60.0 | existing (trimmed) | Local by default. Hybrid by consent. Explore PrivateVault CFO on GitHub. |

## On-screen scene text (not burned-in subtitles)

* n8n scene (17–23.2 s): **Consent-Gated Workflow Orchestration** /
  **Local API · Explicit Consent · Auditable Decisions** / “n8n · PVC_Workflow_C_Advice · consent branch shown”.
* Opening and closing cards are the established baseline brand cards; the
  closing card carries `github.com/SergeyGer/PrivateVault-CFO`.
* Captions are provided as SRT, WebVTT and embedded `mov_text`; no burned-in
  subtitle track. Captions 9/14-style short cues in the baseline wording were
  replaced by longer natural phrases in the new caption map (see
  `verification.md` for reading-rate checks).

## Disclosure

Synthetic-data reference implementation; mock/replay labels shown; no live
provider traffic is depicted. OpenRouter ZDR is key-scoped (request config
API/gateway-verified; guardrail scope partly owner-attested); no account-wide
ZDR, independent-audit or absolute-confidentiality claim. Not a certified
financial product.
