# System Architecture

PrivateVault CFO v1.0.0 is a local-first financial-intelligence reference
implementation built around one rule: **AI proposes. Code verifies. Privacy
policies enforce.** Raw financial data stays in the private environment;
deterministic code owns ledger facts and arithmetic; cloud models may only
propose typed values through a separate consent-gated gateway.

![PrivateVault CFO system architecture and trust boundaries](https://raw.githubusercontent.com/SergeyGer/PrivateVault-CFO/main/docs/architecture/system-architecture.png)

*Editable source:* [system-architecture.svg](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/architecture/system-architecture.svg)
· *Hybrid sequence:* [Hybrid AI Data Flow](Hybrid-AI-Data-Flow)
· *Captures/caveats:* [docs/architecture/README.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/architecture/README.md).

## Components

* **User interface (local browser):** React 19 + TypeScript + Vite, built into
  the API image; financial dashboard, documents, advisor, scenario lab, privacy
  inspector and audit trail. Loopback via port-relay; auth + CSRF; no external
  fonts, analytics or telemetry; synthetic data only in the demo.
* **Workflow orchestration:** self-hosted n8n (loopback 127.0.0.1:5678) with
  Workflow A (ingestion) and Workflow C (consent-gated advisory); HTTP nodes call
  only the local API; no cloud credentials; editor never exposed. See
  [n8n Workflows](n8n-Workflows), [Ingestion Workflow](Ingestion-Workflow),
  [Advisory Workflow](Advisory-Workflow).
* **Private financial processing:** FastAPI local API; OCR/document ingestion
  (PDF/CSV/image, OCR fallback, masking-api + vault); reconciliation;
  multi-currency double-entry ledger in PostgreSQL; deterministic forecasting and
  scenario engine; local RAG with Qdrant and local embeddings; optional
  CPU-only Ollama (loopback 11434).
* **Privacy and security:** Privacy Compiler (in API) builds allowlisted coarse
  features and risk context; typed data contracts/allowlists; separate
  Financial Privacy Gateway (consent, policy, schema, disclosure budget, risk,
  egress proxy, response schema validation, gateway DB/audit); local response
  validator; API audit trail; optional project nftables template (not applied).
  The gateway's checks apply to every hybrid request, whether or not n8n is
  used; a consent token is required for hybrid requests.
* **External AI provider:** OpenRouter with a dedicated project key and approved
  Azure routes; key-scoped ZDR; no account-wide ZDR claim; provider responses
  are untrusted structured proposals.

## Trust boundaries and crossing rules

| Boundary | Inside | Outside | What may cross / condition |
| --- | --- | --- | --- |
| **B1 local browser** | React UI, user session | loopback API | Loopback only; auth + CSRF; synthetic demo data |
| **B2 private environment** | local API, OCR/masking/vault, ledger/PostgreSQL, deterministic engine, local RAG/Qdrant, Ollama, Privacy Compiler, local validator, audit, n8n | — | Raw statements, identifiers, merchant text and exact balances stay here; n8n calls only local API |
| **B2→B3 typed crossing** | Privacy Compiler | Financial Privacy Gateway | Only allowlisted, coarse, typed features + destination/policy metadata + a signed consent token required for every hybrid request; gateway independently checks consent/policy/schema/budget/risk (n8n or direct) and fails closed before egress |
| **B3 egress** | gateway, egress proxy, gateway DB/audit | provider cloud | Only after approval; CONNECT host allowlist; provider key exists only in gateway; OpenRouter approved Azure routes + key-scoped ZDR |
| **B4 cloud response** | OpenRouter/Azure | gateway → local validation | Structured JSON only; untrusted; gateway schema check + API deterministic validation/recalculation; accept/reject/degrade to local-only. **Post-egress** failure or invalid proposal can happen after the budget was reserved and the approved DTO sent; local fallback does not undo disclosure. |

Full crossing rules and the numbered sequence are in
[Hybrid AI Data Flow](Hybrid-AI-Data-Flow). **Pre-egress denial** (consent,
policy, schema, risk, destination or budget failure before approval) makes no
provider call and reserves no disclosure. **Post-egress** provider failure or
invalid proposal can occur after approval, when the budget is already reserved
and the approved DTO may already have been sent; it resolves to local fallback
or rejection and does not undo disclosure. The n8n consent gate and the gateway
are independent controls; the **gateway is a separate service, not an n8n
node**, and its validation applies to every hybrid request whether or not n8n is
used. n8n has no cloud credentials.

## Deployment topology

* Docker Compose profiles: `local` (default; mock/replay; no outbound path),
  `hybrid` (egress proxy + explicit live opt-in), `test` (capture sink/egress
  lab), `demo` (separate project/volumes; forced local-only; no provider key).
* Published ports bind loopback via port-relay; PostgreSQL/Qdrant/internal
  services are not published; Qdrant is a rebuildable masked index.
* Host firewall: pre-existing UFW active (only SSH 22); the project's nftables
  template is not applied. Public demo/video review tunnels are ephemeral and
  are not durable deployments.

Detailed operator documentation:
[docs/architecture.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/architecture.md)
· [docs/deployment.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/deployment.md)
· [Security & Threat Model](Security-and-Threat-Model) · [Demo & Deployment](Demo-and-Deployment).

**Claims/limitations:** OpenRouter ZDR is key-scoped; request config is
API/gateway-verified and guardrail scope is owner-attested (no Management Key).
No account-wide ZDR, independent-audit, absolute-confidentiality or
certification claim. RAG/Arm E/risk figures are the accepted v1.0.0 baseline;
no new v1.0.0 live calls. Evidence: [evidence/v1.0.0/](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/evidence/v1.0.0/README.md).
