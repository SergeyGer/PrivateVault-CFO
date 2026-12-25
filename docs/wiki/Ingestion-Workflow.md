# Ingestion Workflow — PVC_Workflow_A_Ingestion

**Purpose:** accept a synthetic statement/CSV/receipt request over a webhook,
submit it to the local PrivateVault CFO API, follow bounded polling until a
terminal import status, and return a clean response while routing invalid input
and API/transport errors to explicit branches. n8n orchestrates only local API
calls; it never calls a cloud provider.

**Export:** [`workflows/n8n/pvcfo_workflow_a_ingestion.json`](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/workflows/n8n/pvcfo_workflow_a_ingestion.json)
· **Screenshots:** [compact overview](https://raw.githubusercontent.com/SergeyGer/PrivateVault-CFO/main/docs/screenshots/n8n/workflow-a-ingestion-overview-compact.png) · [full overview 3840×2160](https://raw.githubusercontent.com/SergeyGer/PrivateVault-CFO/main/docs/screenshots/n8n/workflow-a-ingestion-overview.png) · [compact detail](https://raw.githubusercontent.com/SergeyGer/PrivateVault-CFO/main/docs/screenshots/n8n/workflow-a-ingestion-detail-compact.png) · [full detail](https://raw.githubusercontent.com/SergeyGer/PrivateVault-CFO/main/docs/screenshots/n8n/workflow-a-ingestion-detail.png)
· [capture notes](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/screenshots/n8n/README.md).

![PVC_Workflow_A_Ingestion overview](https://raw.githubusercontent.com/SergeyGer/PrivateVault-CFO/main/docs/screenshots/n8n/workflow-a-ingestion-overview-compact.png)

## Trigger and input contract

`POST /webhook/pvcfo/import` (`Content-Type: application/json`,
`responseMode: responseNode`, no webhook auth — loopback only; the local API
still authenticates the service token). Required strings: `filename` and
`content_base64`. Optional: `kind` (`statement` | `csv` | `receipt`),
`account_id`, `mapping` (object), `auto_commit` (boolean). The Normalize Input
Set node projects only these six fields; other headers/query data are dropped.
Invalid input returns HTTP 400 `INVALID_REQUEST`; `auto_commit:false` is used by
the smoke test so no ledger transactions are posted.

## Node-by-node

1. **Import Webhook** — receives JSON; response delegated to a Respond node.
2. **Normalize Input** — projects the six documented fields.
3. **Input Valid?** — requires non-empty `filename` and `content_base64`; false → **Respond Invalid** (HTTP 400, `job_id: null`, `status: INVALID_REQUEST`, reason codes, empty review/transactions, `http_status`).
4. **Submit Import** — `POST {PVC_FO_API_URL}/v1/automation/imports` with `{filename, content_base64, kind?, account_id?, mapping?, auto_commit?}` and the service bearer token; captures full response.
5. **Submit OK?** — true when `statusCode` is 2xx **and** a non-empty `job_id` exists; false → **Respond Submit Error** (relays 4xx–5xx API status or 502; `status: ERROR`, `job_id: null`).
6. **Init Poll State** — stores `{job_id, document_id, status, review_reasons, committed_transactions, poll_count}`.
7. **Poll Wait** — waits **2 seconds**.
8. **Poll Import** — `GET {PVC_FO_API_URL}/v1/imports/{job_id}` (URL-encoded), full response.
9. **Poll OK?** — non-2xx → **Respond Poll Error** (relays status or 502; includes `job_id`); otherwise continues.
10. **Update Poll State** — copies status/review reasons/committed transactions and increments `poll_count` with the n8n run index.
11. **Terminal Or Exhausted?** — stops on `COMMITTED`, `REVIEW_REQUIRED`, `REJECTED`, `FAILED`, `INDEX_PENDING`, `INDEXED`, **or after 30 polls** (≈60 s of waiting). Terminal → **Finalize Response** (HTTP 200); exhausted → same response with `http_status: 504` and the last observed status.
12. **Finalize Response** — assembles `{job_id, status, document_id, review_reasons, committed_transactions, http_status}`.
13. **Respond Result** — returns JSON with HTTP code from `http_status` (200 terminal, 504 timeout). Error branches are described above.

## Success path / error paths / retry & timeout

* **Success:** valid request → import submitted → polls until terminal status → HTTP 200 with the six-key response; the terminal status is reported exactly as observed.
* **Invalid:** missing fields → 400 `INVALID_REQUEST`, no API call.
* **Submit failure:** API 4xx/5xx or transport failure after bounded retries → 4xx/5xx or 502 `ERROR`; no polling starts.
* **Poll failure:** non-2xx poll → healthy error response with job id and status.
* **Timeout/exhaustion:** 30 polls (≈60 s) → HTTP 504 with the last observed status; the API worker may continue; the workflow is bounded.
* **Retry policy:** built-in HTTP retries are bounded — `retryOnFail`, `maxTries: 3`, 1 s backoff; HTTP nodes use `neverError:true` + `fullResponse:true` + `onError:continueRegularOutput`; polling is bounded by counter, not unbounded. Workflow execution timeout 300 s; n8n container timeout 360 s.

## Output contract

```json
{
  "job_id": "job-...",
  "status": "COMMITTED",
  "document_id": "doc-...",
  "review_reasons": [],
  "committed_transactions": [],
  "http_status": 200
}
```

Errors add an `error` string; success/timeout responses have exactly the six
keys. The workflow does not commit transactions itself; the local API handles
ingestion/reconciliation and returns the terminal status. Ingestion receipts
never create a cash movement; they link to a transaction or remain in review.

## Privacy restrictions

* Synthetic data only in demo/tests; no real bank statements in the repository.
* Raw base64 content is sent only to the local API; n8n payload persistence is
  disabled (success/error execution data off; manual/progress off; redaction
  all); no external host nodes or cloud credentials exist in n8n.
* The API performs masking/OCR/vault handling; Qdrant receives masked text only;
  the cloud path is never called by this workflow. Workflow A cannot trigger the
  Financial Privacy Gateway.

**Caveats:** the shown screenshots are real local n8n editor captures; node
names/connections reflect the current export. The n8n instance is loopback-only
and the editor is never exposed. See [n8n Workflows](n8n-Workflows) and
[docs/n8n-workflows.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/n8n-workflows.md).
