# PrivateVault CFO

![PrivateVault CFO — local-first, privacy-preserving personal CFO](docs/assets/privatevault-cfo-banner.png)

**A local-first, privacy-preserving personal CFO reference implementation.** It
ingests synthetic bank statements, reconciles a multi-currency double-entry
ledger, forecasts and stress-tests scenarios locally, and lets a cloud model
propose options **only through a separate consent-gated Financial Privacy
Gateway** — never with raw statements, identifiers, merchant text or exact
balances.

> **AI proposes. Code verifies. Privacy policies enforce.**
>
> Synthetic-data reference implementation and control demonstrator — **not** a
> certified financial product, not an independently audited service, and not a
> guarantee of absolute anonymity, security or account-wide ZDR.

## Watch the 60-second demo

[![Watch the 60-second PrivateVault CFO demo](docs/video/privatevault-cfo-youtube-thumbnail.png)](https://youtu.be/G3Ae4k0_Zo0)

[Watch the demo on YouTube](https://youtu.be/G3Ae4k0_Zo0) · [Video materials,
captions and archive](docs/video/README.md)

The video is a synthetic-data walkthrough: local finance views, a real n8n
consent-gated workflow scene, a pre-egress gateway denial, deterministic
scenarios, benchmark/security stills and a closing GitHub card. No live
provider call is depicted. English captions are archived as SRT/WebVTT and
embedded in the MP4. The owner confirmed publication and retains the YouTube
Studio caption check; it is not a release blocker, and no caption-track PASS is
claimed. The MP4 and poster are archived in [`docs/video/`](docs/video/).

**How AI is used.** PrivateVault CFO searches financial records locally and checks whether the evidence supports an answer. With your consent, a cloud model can suggest options using only approved, aggregated indicators. Local code calculates balances and forecasts, validates each proposal and rejects unsupported results.

## Release status

**Latest published stable release:** [`v1.0.1`](https://github.com/SergeyGer/PrivateVault-CFO/releases/tag/v1.0.1)
(2026-12-28; tag `v1.0.1` → `3fbb526`; normal **Latest** release with 14
checksum-verified assets). v1.0.0 and its 10 assets remain available and
unchanged. v1.0.1 adds synthetic-generator data-loss protection, security/triage
cleanup, the Nightly CI fix (PR #38), public documentation and YouTube/video
materials, and fresh verification; see [release notes](docs/release-notes-v1.0.1.md),
[CHANGELOG](CHANGELOG.md), [security triage](docs/security-triage-v1.0.1.md) and
[known limitations](docs/known-limitations.md). Historical `v1.0.0`, rc.3 and
rc.4 tags/evidence are not moved or rewritten.

**Maintenance mode.** v1.0.1 closes the current development stage. The
repository remains **public** and **not archived**; no new feature development is
planned. Security/critical maintenance fixes may be prepared as a future patch
with explicit owner approval. Roadmap items remain in Issues #28–#34 (#18
umbrella); #32 (NFR-02/03) and #34 (historical residual) stay open.

## Try the isolated synthetic demo

Prerequisites: Git, Docker with Compose v2, and `make` (Linux/macOS; WSL2 on
Windows). The demo runs in its own Compose project, volumes and ports; it does
not touch the local/private stack.

```bash
git clone https://github.com/SergeyGer/PrivateVault-CFO.git
cd PrivateVault-CFO
cp .env.example .env
# For the isolated demo, replace change_me_* with local values only if your
# Docker setup requires it; never commit .env. Demo login is intentionally public.
make demo-up
make demo-seed
# Open http://127.0.0.1:28000 and sign in with the synthetic demo credentials:
#   username: demo   password: synthetic-demo-2026
make demo-down
```

`make demo-seed` imports the synthetic corpus through the real pipeline (100
P10 documents, 955 transactions, 28 accounts, 5 holdings, 3 goals) and seeds
mock/replay privacy evidence. The demo has **no OpenRouter key**, forces
`local_only`, and runs the deterministic `mock/replay` provider. Full
instructions, demo-mode limits, troubleshooting and manual login overrides:
[docs/demo.md](docs/demo.md#demo-login).

**Demo limits:** synthetic P10 data only; shared demo workspace without
per-visitor reset; no uploads or live cloud; public review tunnels used during
earlier acceptance are ephemeral and are **not** durable links. To run from a
clean checkout with a full local stack or live hybrid configuration, see
[docs/deployment.md](docs/deployment.md). Never use real statements or real
credentials in the demo.

## Architecture

![PrivateVault CFO system architecture and trust boundaries](docs/architecture/system-architecture.png)

* **Local-first data plane:** React 19/TypeScript/Vite UI, FastAPI, OCR/PII
  masking, PostgreSQL double-entry ledger, deterministic forecasting/scenario
  engine, local RAG (Qdrant), optional CPU-only Ollama, and self-hosted n8n.
* **Orchestration only:** n8n runs Workflow A (ingestion) and Workflow C
  (advisory) and calls only the local API. It holds no cloud credentials. A
  consent token is required for **every** hybrid request, n8n or direct; the
  gateway validates consent/policy independently of n8n.
* **Privacy boundary:** the Privacy Compiler emits typed, coarse-grained
  features; the separate Financial Privacy Gateway checks consent, policy,
  schema, disclosure budget and risk. **Pre-egress denial** makes no provider
  call and reserves no disclosure. Once approved, budget is reserved before the
  call and the approved DTO may already be sent; a **post-egress** provider
  failure or invalid proposal falls back or rejects locally with disclosure
  already counted and not undone.
* **Untrusted output:** provider JSON is schema-checked in the gateway and
  deterministically validated/recalculated by the API; it never becomes truth
  on its own.

[Hybrid AI data flow](docs/architecture/hybrid-ai-data-flow.png) ·
[Architecture notes](docs/architecture.md) · [Privacy Gateway](docs/privacy-gateway.md) ·
[Wiki](https://github.com/SergeyGer/PrivateVault-CFO/wiki)

### n8n workflows (real local editor captures)

**PVC_Workflow_A_Ingestion** — validates/normalises input, submits the import,
polls with a two-second wait up to 30 attempts, returns a terminal status, and
routes invalid/submit/poll errors to explicit Respond nodes. No external hosts
or cloud credentials. [JSON export](workflows/n8n/pvcfo_workflow_a_ingestion.json).

![n8n PVC_Workflow_A_Ingestion overview — compact presentation crop](docs/screenshots/n8n/workflow-a-ingestion-overview-compact.png)

**PVC_Workflow_C_Advice** — validates input and checks `Hybrid Consent
Present?`: without a caller consent token it returns `Consent Required` and
skips hybrid processing; with one it previews, creates the run, summarises and
responds. The gateway remains a separate service, not an n8n node.
[JSON export](workflows/n8n/pvcfo_workflow_c_advice.json).

![n8n PVC_Workflow_C_Advice overview — compact presentation crop](docs/screenshots/n8n/workflow-c-advice-overview-compact.png)

[Workflow guide](docs/n8n-workflows.md) · [Screenshots and full-size originals](docs/screenshots/n8n/README.md) ·
[Ingestion](https://github.com/SergeyGer/PrivateVault-CFO/wiki/Ingestion-Workflow) ·
[Advisory](https://github.com/SergeyGer/PrivateVault-CFO/wiki/Advisory-Workflow)

## Verified results and limits

| Area | Current evidence |
| --- | --- |
| v1.0.0 release baseline | 12/12 acceptance criteria, 5/5 mandatory gates, owner GO; provenance PASS on runtime tested `a7d2327`; 7/7 CI. Baseline evidence is preserved for v1.0.0. |
| RAG-HARD-01 (deterministic local) | Frozen 235-query set + 58 expanded unanswerables: Tx Recall@10 1.000000, Doc Recall@10 0.994350, unanswerable detection 1.000000; **false citations 0 on unanswerable sets**. Limits: 3 answerable `FX Transfer` extra-citation queries, 1 document miss, authoring bias. |
| Arm E local 3B (CPU-only, mock/replay) | 3/3 repeats; utility 0.867361 (CI 0.854167–0.879861); validity 0.469444; 191/360 invalid proposals rejected, none accepted; 7B pilot worse. |
| Security controls | ST-01–ST-16 16/16; egress 107/107; redirect 16/16; netns 8/8; secret scan 190 findings / 0 real or suspected (v1.0.0 evidence). Current CodeQL/Dependabot/secret-scanning state: [security triage](docs/security-triage-v1.0.1.md). |
| v1.0.1 (released) | PR #35/#36/#37/#38 CI 7/7; **final manual full workflow dispatch run [52289059655](https://github.com/SergeyGer/PrivateVault-CFO/actions/runs/52289059655) success** — all 7 required jobs + Nightly: integration 46 (0 failed, 3 skipped), security 45 (0 failed, 0 skipped), ST-07 PASS; CodeQL 0 open; Dependabot 0; secret scanning 0; generator 35 tests + byte-identical 995-file regeneration; clean-checkout demo and demo-from-published-tag: health 1.0.1, 100 synthetic imports/28 accounts/955 transactions, login, RAG answer with 4 citations, no-data abstention, upload 403 guard; gateway no-consent negative tests pass. 14 release assets downloaded and checksum-verified. NFR-02 NOT RUN; NFR-03 not verified at ≥85% (owner-accepted limits). Details: [release notes](docs/release-notes-v1.0.1.md). |

**Not established:** live accuracy for arbitrary real statements, formal
anonymity/differential privacy, account-wide ZDR, independent audit or
certification, NFR-02 latency targets and full NFR-03 branch-coverage targets
(see [known limitations](docs/known-limitations.md) and
[testing](docs/testing.md)). RAG/Arm E are accepted rc.4 local baselines, not new
live-provider calls. OpenRouter ZDR is **key-scoped**; request settings are
API/gateway-verified and guardrail scope is owner-attested (no Management Key).
No paid calls, GPU rental or procurement were used for v1.0.0 or the v1.0.1
candidate.

## Security and reporting

The threat model, trust boundaries, residual risks and current alerts are in
[docs/threat-model.md](docs/threat-model.md),
[SECURITY.md](SECURITY.md) and [security triage](docs/security-triage-v1.0.1.md).
Report vulnerabilities **privately** via GitHub's enabled private vulnerability
reporting: [Report a vulnerability](https://github.com/SergeyGer/PrivateVault-CFO/security/advisories/new).
Do not open a public issue with exploit details, credentials or real data.

## Documentation and materials

* **Video:** [archive and YouTube links](docs/video/README.md) · [public materials
  index](docs/public-artifacts.md)
* **Run and operate:** [clean-checkout demo](docs/demo.md) · [deployment](docs/deployment.md) ·
  [runbook](docs/runbook.md) · [testing](docs/testing.md)
* **Design and evidence:** [v1.0.1 evidence](evidence/v1.0.1/README.md) · [architecture](docs/architecture.md) ·
  [privacy gateway](docs/privacy-gateway.md) · [data model](docs/data-model.md) ·
  [RAG-HARD](docs/rag-hard-gate.md) · [Arm E](docs/arm-e.md) · [security testing](docs/security-testing.md) ·
  [known limitations](docs/known-limitations.md) · [v1.0.0 evidence index](evidence/v1.0.0/README.md)
* **Releases:** [v1.0.1 release notes](docs/release-notes-v1.0.1.md) · [v1.0.1 readiness report](docs/release-readiness-report-v1.0.1.md) ·
  [v1.0.0 release notes](docs/release-notes-v1.0.0.md) ·
  [CHANGELOG](CHANGELOG.md) · [roadmap/wiki](https://github.com/SergeyGer/PrivateVault-CFO/wiki/Roadmap) ·
  [Issue #18](https://github.com/SergeyGer/PrivateVault-CFO/issues/18)
* **Contributing:** [CONTRIBUTING.md](CONTRIBUTING.md) · [AGENTS.md](AGENTS.md) ·
  [security policy](SECURITY.md)

## Repository map

```
apps/web/          React 19 + TypeScript + Vite UI
pvcfo/             FastAPI app, deterministic ledger/engine, privacy compiler, RAG, benchmark lab
services/          API, masking-api, privacy-gateway, crypto/relay helpers
workflows/n8n/     sanitized n8n exports (Workflow A ingestion, Workflow C advice)
schemas/ policies/ versioned contracts and policy digests
datasets/synthetic/corpus_v1/  frozen synthetic corpus (10 profiles; CC0 data)
scripts/           verification, acceptance, provenance, benchmark and release tooling
docs/              architecture, privacy, security, demo, deployment, video, Wiki sources
evidence/          immutable release evidence (v1.0.0 and historical rc.3/rc.4) + v1.0.1 evidence
```

## License and attribution

Apache-2.0 for code; generated synthetic corpus data is CC0-1.0; see
[LICENSE](LICENSE) and [NOTICE](NOTICE). No real bank, customer, scraped or
personal data is included. Third-party services and trademarks belong to their
owners. See [notices](NOTICE) and [docs/known-limitations.md](docs/known-limitations.md).
