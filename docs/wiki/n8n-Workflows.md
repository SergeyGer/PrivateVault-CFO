# n8n Workflows

PrivateVault CFO uses **two self-hosted n8n workflows** for orchestration. Both
run in the local environment, are bound to loopback (`127.0.0.1:5678`), use only
HTTP Request/Set/If/Webhook nodes and call only the local API
(`PVC_FO_API_URL`). They carry **no cloud provider credentials**.

| Workflow | Trigger | Export |
| --- | --- | --- |
| [PVC_Workflow_A_Ingestion](Ingestion-Workflow) | `POST /webhook/pvcfo/import` | [`workflows/n8n/pvcfo_workflow_a_ingestion.json`](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/workflows/n8n/pvcfo_workflow_a_ingestion.json) |
| [PVC_Workflow_C_Advice](Advisory-Workflow) | `POST /webhook/pvcfo/advice` | [`workflows/n8n/pvcfo_workflow_c_advice.json`](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/workflows/n8n/pvcfo_workflow_c_advice.json) |

## Real editor screenshots (local n8n 3.7.4, v1.0.0)

Captured from the actual local editor; no workflow logic was changed for the
screenshots. Production Checklist panels were closed; no keys, tokens,
passwords, PII or private addresses are visible. Source/caveats:
[`docs/screenshots/n8n/README.md`](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/screenshots/n8n/README.md).

**Workflow A — overview (3840×2160):**

![PVC_Workflow_A_Ingestion overview](https://raw.githubusercontent.com/SergeyGer/PrivateVault-CFO/main/docs/screenshots/n8n/workflow-a-ingestion-overview-compact.png)

**Workflow A — detail:** compact crop <https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/screenshots/n8n/workflow-a-ingestion-detail-compact.png> · full-size 2560×1440 <https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/screenshots/n8n/workflow-a-ingestion-detail.png>.

*Compact overviews are presentation crops of the real captures; full 3840×2160 originals and all compact versions are listed in [`docs/screenshots/n8n/README.md`](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/screenshots/n8n/README.md).*

**Workflow C — overview (3840×2160):**

![PVC_Workflow_C_Advice overview](https://raw.githubusercontent.com/SergeyGer/PrivateVault-CFO/main/docs/screenshots/n8n/workflow-c-advice-overview-compact.png)

**Workflow C — detail:** compact crop <https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/screenshots/n8n/workflow-c-advice-detail-compact.png> · full-size 2560×1440 <https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/screenshots/n8n/workflow-c-advice-detail.png>.

## Architecture role

```
caller ──POST webhook──▶ n8n workflow A/C ──HTTP + service bearer──▶ local API (api:8000)
                                                                         │
                                                         local ledger / masking / RAG
                                                                         │
                                              privacy compiler → Financial Privacy Gateway
                                                                    (separate service, not an n8n node)
```

* n8n is **orchestration only**. It never calls OpenRouter/DeepSeek and never
  receives cloud credentials.
* Workflow C's `Hybrid Consent Present?` gate refuses hybrid preview/run when
  the caller does not supply a consent token (`403 CONSENT_REQUIRED`, no hybrid
  processing). The token is required for **every** hybrid request, whether it
  comes through n8n or directly to the local API; the gate is an orchestration
  control, not a condition for gateway validation. The **Financial Privacy
  Gateway** independently enforces consent/policy/schema/disclosure-budget/risk
  before any provider egress; see [Financial Privacy Gateway](Financial-Privacy-Gateway).
* A gateway denial before egress means no provider call and no disclosure
  reserved. Once approved, budget is reserved before the call; a post-egress
  provider failure or invalid proposal can only fall back or reject locally,
  with the DTO possibly already sent and disclosure already counted.
* The local RAG, deterministic engine, OCR/masking, PostgreSQL ledger, Qdrant
  and optional Ollama are described in [System Architecture](System-Architecture).

## Common runtime guarantees (both workflows)

* **No payload persistence:** workflow settings
  `saveDataSuccessExecution: "none"`, `saveDataErrorExecution: "none"`,
  `saveManualExecutions: false`, `saveExecutionProgress: false`,
  `executionTimeout: 300`, `redactionPolicy: "all"`; Compose sets
  `EXECUTIONS_DATA_SAVE_ON_SUCCESS/ERROR=none` and pruning. Statement/base64
  bodies are never written to n8n execution history.
* **No free-form code or external hosts:** only Webhook, Set, If, HTTP Request,
  Wait (A) and Respond to Webhook nodes. HTTP nodes target only
  `{{$env.PVC_FO_API_URL}}` with `Authorization: Bearer {{$env.PVC_FO_SERVICE_TOKEN}}`.
* **Bounded HTTP failures:** HTTP nodes use `neverError: true`,
  `fullResponse: true`, `onError: continueRegularOutput`, bounded built-in
  retries (`retryOnFail`, `maxTries: 3`, 1 s backoff) so 4xx/5xx/network failures
  reach clean Respond nodes instead of unhandled execution errors.
* **Service token:** kept only in `.env`/n8n container env; never in workflow
  JSON. It accesses the default workspace without CSRF; n8n is loopback-only and
  the editor is never exposed externally.
* **Exports are source of truth:** generated by `scripts/n8n_workflows.py`
  (`--check` fails on drift); do not hand-edit in the UI. Bootstrap:
  `scripts/bootstrap_n8n.py` imports, publishes and verifies both workflows.

## Documentation

* [Ingestion Workflow](Ingestion-Workflow) — Workflow A: input contract,
  node-by-node flow, polling/terminal states, retries/timeouts, error paths,
  output contract, privacy restrictions.
* [Advisory Workflow](Advisory-Workflow) — Workflow C: local-only default,
  consent gate, preview/run, fail-safe downgrade, errors, output contract.
* [docs/n8n-workflows.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/n8n-workflows.md)
  — full operator and API curl reference.
* [docs/n8n-workflows.md#no-payload-persistence](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/n8n-workflows.md#no-payload-persistence).

**Caveats:** n8n is workflow orchestration, not the privacy enforcement point;
the gateway and API remain authoritative. Screenshots show only the generic
"Personal" workspace breadcrumb and avatar initials. The updated 60-second video
uses Workflow C in its 17–23.2 s scene: [Demo & Deployment](Demo-and-Deployment).
