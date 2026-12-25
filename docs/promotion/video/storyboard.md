# Storyboard — PrivateVault CFO 60-second demo v2

Total: **60.0 s**, 1920×1080, 30 fps, H.264/AAC. All UI footage is the
owner-accepted v1.0.0 baseline (synthetic demo, mock/replay labels); the n8n
scene is captured from the real local n8n editor. No live OpenRouter call is
shown.

| Time (s) | Scene | Visual | Narration | Caption cues |
| --- | --- | --- | --- | --- |
| 0.0–5.0 | Introduction | Opening card: project name, problem statement, synthetic-data label | “Financial AI is powerful. But your raw banking data should never be its input.” | 0.1–2.4; 2.4–5.0 |
| 5.0–17.0 | Financial Dashboard & OCR | Dashboard → Documents/extraction/reconciliation views from the accepted baseline | “PrivateVault CFO runs on your machine. It reads synthetic bank statements with OCR, reconciles the balance, and builds a double-entry ledger.” | 5.4–7.83; 7.83–14.06 |
| **17.0–23.2** | **n8n Orchestration** | **Real n8n editor: `PVC_Workflow_C_Advice` overview → zoom to consent branch; title overlay “Consent-Gated Workflow Orchestration”; subtitle “Local API · Explicit Consent · Auditable Decisions”** | **“n8n orchestrates local workflows, while privacy policies govern every cloud AI request.”** | **17.25–19.6; 19.6–23.25** |
| 23.2–40.0 | Financial Privacy Gateway | Privacy Inspector allowed/blocked replay evidence, decision trace, audit excerpt from the accepted baseline | “Before any cloud reasoning, a dedicated privacy gateway permits only typed features: never raw statements, IDs, or exact balances.” / “The replay evidence shows a forbidden field blocked before any provider call, with a reason code and an audit trail.” | 23.55–25.9; 25.9–32.9; 33.05–37.17; 37.48–39.57 |
| 40.0–48.0 | Predictive Analytics | Scenario Lab / deterministic plan view from the accepted baseline | “The deterministic engine stress-tests the plan, recalculates every number, and shows auditable forecasts and scenarios.” | 40.35–43.0; 43.0–48.05 |
| 48.0–54.6 | Security & Audit | Benchmark & Security Lab report stills from the accepted baseline; audit/evidence claims visible | “Reproducible benchmarks and negative controls show what was measured, and what was not.” | 48.35–52.1; 52.1–54.55 |
| 54.6–60.0 | Closing | End card: PrivateVault CFO branding, “Local by default. Hybrid by consent.”, GitHub URL | “Local by default. Hybrid by consent. Explore PrivateVault CFO on GitHub.” | 54.7–55.9; 55.9–57.1; 57.1–59.95 |

## Scene notes / factual boundaries

* **n8n scene:** Workflow C is shown because its consent gate is the clearest
  privacy control; Workflow A is documented with overview/detail screenshots in
  the README and Wiki. The gateway is **not** an n8n node; n8n calls only the
  local API. Consent is also enforced independently by the gateway.
* **Gateway scene:** replay evidence is mock/replay, not a live provider call;
  captions and labels say so. No raw statements, identifiers or exact balances
  are claimed to cross to the provider. This scene illustrates a **pre-egress
  denial** (blocked before any provider call); it does not depict or claim the
  post-egress fallback path. Post-egress provider failure or invalid proposal
  can occur after the approved DTO was sent and disclosure budget reserved;
  local fallback/rejection does not undo disclosure. Consent is required for
  every hybrid request, and gateway validation is independent of n8n; see
  `docs/architecture/hybrid-ai-data-flow.png`.
* **Predictive scene:** deterministic local engine; no LLM arithmetic.
* **Security scene:** results are the accepted baseline; the security lab and
  benchmarks are reproducible local evidence, not an independent audit.
* **Closing:** persistent GitHub URL `https://github.com/SergeyGer/PrivateVault-CFO`
  is present on the end card (5 s), matching the repository.
* **Timing:** n8n scene is 6.2 s (within the requested ~5–6 s); other scenes were
  lightly re-timed only at the 17–23.2 s splice. The full timeline is verified in
  [`verification.md`](verification.md).
