# Privacy, data protection and disclosure governance

Status: engineering description and lightweight DPIA-style template for
`v1.0.0-rc.1` (snapshot 2026-12-22). It describes the data the software
processes and the controls that exist in code. It is not legal advice, a
certified DPIA, a GDPR compliance statement or an anonymity claim. The system
is a single-user local demonstrator with synthetic data; real deployment,
controller identity and provider contracts must be established by the operator.

Related: [threat-model.md](threat-model.md), [data-model.md](data-model.md),
[architecture.md](architecture.md), [privacy-gateway.md](privacy-gateway.md)
and the policy files in `policies/`.

## 1. Processing summary

| Item | Description |
| --- | --- |
| Processing | Import and reconcile personal bank statements, receipts and CSV exports; maintain a local double-entry ledger; produce deterministic forecasts, scenarios and evidence-backed advisory answers; optionally send a typed feature DTO to a cloud provider after explicit consent. |
| Data subjects | The single local user (and, in synthetic fixtures, fictitious profiles only). |
| Controller | The local user/operator, in a self-hosted single-user deployment. No service provider relationship is created by the software itself. |
| Processor(s) | Only if hybrid mode is enabled with live provider credentials: the configured external model provider (policy destination `deepseek`). Mock provider runs locally and makes no network call. |
| Locations | Local host volumes for PostgreSQL/SQLite, Qdrant, uploads, token vault, captures and audit checkpoints. A provider location only when live hybrid is enabled. |
| Purposes | Local financial record keeping, reconciliation, forecasting/scenario analysis, advisory explanation, privacy–utility evaluation on synthetic data. No advertising, analytics, profiling for automated decisions, payment initiation or trading. |
| Legal basis | Not determined by the software. A local operator must establish their own basis for personal data; this document does not do so. |
| Special-category data | The platform is not designed to ingest it. Free-text merchant descriptions could incidentally reveal health, religion or similar information; raw merchant text is never included in an outbound DTO. |

## 2. Data-flow inventory

```mermaid
flowchart LR
    subgraph LOCAL["Local data plane (private)"]
        docs["Source documents\nuploads/<workspace>/<sha256>"]
        db["Ledger database\npostgres / SQLite"]
        vault["Token vault\nmasking_data/token_vault.db\nFernet + TTL"]
        qd["Qdrant\nmasked chunks + vectors"]
        audit["Audit chain\nids, digests, decisions"]
        capture["Gateway captures\n24h TTL, mode 0600"]
        n8n["n8n\nworkflows + credentials\npayload persistence off"]
    end
    subgraph GATE["Gateway boundary"]
        gwdb["Gateway DB\nconsents, decisions,\ndisclosures, policy events"]
    end
    provider["External provider\nonly if hybrid live"]

    docs --> db
    db --> qd
    docs --> vault
    db --> audit
    db --> gwdb
    gwdb --> capture
    gwdb --> provider
    n8n --> db
    provider -.-> gwdb
```

| Data category | Examples | Local storage | Recipient(s) | Default retention / implementation status |
| --- | --- | --- | --- | --- |
| Source documents | PDF statements, scanned PDFs, receipt PNG/JPEG, CSV | `data/uploads/<workspace>/<sha256>`; metadata in `documents` | Local only | Retained until manual deletion. No in-product delete/export endpoint. Not application-encrypted. |
| Extracted text, staging rows, evidence | Page text, snippets, bbox/spans, OCR confidence, corrections | `documents.extracted_text`, `staging_transactions`, `evidence`, `corrections` | Local only | Same as source records; no automatic purge of extraction material (the specification's 24 h *transient* extraction file target is not implemented as a purge job). |
| Identifiers | IBAN/account references, holder names, canaries | One-way keyed HMAC (`identifier_hash`, `account_ref_hash`), masked display, optional reversible ciphertext; raw values in uploaded docs | Local only; never in a DTO, token map or provider request | Raw source retention as above; reversible values encrypted with the configured key; matching hashes persist. |
| Token maps | Masking tokens → raw values | Separate `token_vault.db`, Fernet-encrypted; `token_map_ttl_minutes=15` | Local only; not reachable by the gateway | **Implemented:** resolution and explicit purge honor TTL; expired rows can remain until `purge_expired` runs but are not returned. |
| Ledger records | Accounts, transactions, postings, balances, snapshots, goals, holdings, FX | PostgreSQL or SQLite | Local only | Retained until manual deletion; append-only balance checkpoints. |
| RAG data | Masked transaction/document chunks, embeddings | Qdrant + `document_chunks` + local embedding computation | Local only | Derived and rebuildable; deletion requires removing both relational chunks and Qdrant points. Default hashing embeddings are local. |
| Advice runs | Intent, params, optional local question, answer, evidence, proposal validation, consent id, digests | `advice_runs` | Local only; typed DTO may reach gateway/provider if hybrid | Retained in the local DB; no purge job. Captures separate. |
| Consents and consent tokens | Preview id, policy, purpose, destination, DTO/snapshot digest, expiry, status | Local `consents`; gateway `gw_consents`; token held by browser/client | Gateway receives the signed token at execution | Consent token TTL 600 s; records are not automatically deleted after expiry. |
| Gateway decisions | State, reason codes, policy/consent ids, provider/model, digests, disclosure summary | `gw_decisions` (separate DB) | Local inspection; typed metadata persists | No automatic purge. Captures expire after 24 h; decision/audit metadata persists. |
| Provider request captures | Exact serialized request body, fixed headers (authorization redacted), digests | `gateway_data/captures/<run_id>.json` | Gateway host only, authorized local view | **Implemented:** default 24 h TTL, cleanup on access; mode `0600`; authorization/cookie headers redacted. **Gap:** not encrypted by the application. |
| Audit events | Event type, ids, counts, digests, decisions, actor | `audit_events` + optional `data/audit_checkpoints/`; gateway `gw_policy_events` | Local only | Specification target: 90 days for audit metadata; **no automated purge**. Hash-chained, not immutable against host administrator. |
| Logs | Process/container logs, n8n metadata | Container stdout / n8n data | Local operator | Access log disabled; app logs avoid raw PII. Specification target: redacted operational logs 30 days; **no retention job configured**. n8n execution payload persistence disabled and prune configured. |
| Backups | Host/volume/database snapshots | Operator chosen | Local operator | Specification target: 30 days, encrypted; **not automated or encrypted by this repository**. If taken, backups copy all of the above. |
| Public demo data | Synthetic corpus P10 and dev-mock fixtures | Demo project volumes; screenshots | Public visitors if deployed | Synthetic only, no uploads; demo mode prevents hybrid/live cloud. Screenshots in `docs/screenshots/` come from the dev mock. |

## 3. GDPR-principle mapping

This table maps technical controls to principles commonly associated with
GDPR Article 5. It is design evidence, not a legal compliance assessment.

| Principle | Technical mapping | Gaps / caveats |
| --- | --- | --- |
| Lawfulness, fairness, transparency | Local-first default; explicit preview of exact features, destination, purpose, policy digest, budget; consent token per preview; provider label (`mock/replay` vs live); UI "synthetic data" badge; no hidden telemetry. | Legal basis, privacy notice, provider contract and controller identity are operator responsibilities. No transparency report for provider metadata. |
| Purpose limitation | Gateway accepts only `purpose: financial_advisory`; DTOs per typed intent; no free-text, tools, arbitrary provider URLs; separate `benefit`-free product scope. | Local data may be reused for any local purpose by the user; no technical purpose tags on local tables. |
| Data minimisation | Typed features only; enums/bands instead of exact amounts; no names, account ids, merchants, token maps or embeddings in DTOs; rare allocation buckets merged; optional feature families in Strict vs Controlled; fail to local-only when required data is unknown. | Repeated queries and band combinations can still reveal information (T11). No formal minimisation proof. |
| Accuracy | Deterministic ledger, statement reconciliation, review queue, confidence gates, append-only corrections, source evidence, no model-generated amounts, FX staleness disclosure. | OCR/locale errors can pass if arithmetic reconciles. User remains responsible for review. |
| Storage limitation | Token TTL, capture TTL, consent/request TTL; local retention until deletion; documented targets for logs/audit/backups. | No automated purge for source records, extracted text, advice runs, consents/decisions, logs, audit metadata or backups. No user-facing deletion/export endpoint. |
| Integrity and confidentiality | Localhost-only publication, session/CSRF auth, CSP/no third-party assets, workspace-scoped queries, gateway isolation, fail-closed schema/policy/budget, encrypted token vault, restricted container capabilities, read-only images. | Database/uploads/captures not encrypted by application; shared PostgreSQL user for ledger and gateway DBs; images tag-pinned but not digest-pinned; ST-09 read-only egress checks passed but active probes and host firewall are pending; host admin trusted. |
| Accountability | Versioned policy + schema digests pinned per run, hash-chained local/gateway audit, consent records, decision records, threat model and traceability. | No external signed checkpoints; no DPO/processor records; no certification; evidence artifacts absent. |

## 4. DPIA-style template (local deployment)

This is a lightweight template with the local `v1.0.0-rc.1` deployment filled
in. It is not a formal Article 35 DPIA and does not conclude that processing is
lawful. Complete and sign it again for any real-data or multi-user deployment.

| Section | Local deployment assessment |
| --- | --- |
| **1. Description of processing** | Import of the owner's statements/receipts (PDF, images, CSV), local extraction/OCR and reconciliation, local ledger and analytics, local RAG over masked chunks, optional typed hybrid advisory. Single user, one workspace. Synthetic data is the only committed demo corpus. |
| **2. Nature, scope, context** | Up to 20 MB / 100 pages per file; personal financial history, identifiers present in source files; no banking credentials, payments, trading or third-party login. Host is controlled by the user; provider only on explicit hybrid run. Default configuration has no egress route. |
| **3. Purposes** | Personal financial record-keeping, forecasting, scenario analysis, privacy–utility evaluation. No advertising, credit scoring, legal-effect automated decisions or sale of data. Advisory output is not regulated advice. |
| **4. Necessity and proportionality** | Local processing avoids disclosure by default; hybrid requires per-preview consent and only sends coarse features; capture and consent are short-lived; data minimisation and budgets are implemented. However, raw source data is retained indefinitely until manual action, and audit/log/backup retention is not automated. |
| **5. Risks to rights and freedoms** | (a) local host compromise or unauthorized local access; (b) repeated disclosures allowing inference; (c) provider collection of account/IP metadata; (d) stale/misclassified OCR affecting decisions; (e) backup/log copies outliving intended retention; (f) demo abuse if hybrid/live is misconfigured. |
| **6. Measures** | Session/CSRF/auth; CSP; digest-bound consent; typed DTOs; separate gateway DB; deny-by-default egress proxy when hybrid; budget and suppression; TTLs for tokens/captures; reconciliation and review; fail-closed compile; no tools/action paths; audit chains; documentation of residual risks. |
| **7. Residual risk** | Threat model rates T09 (gateway bypass/SSRF) as Medium: rc.3 active ST-09 egress passed 107/107 (redirect 16/16, netns 8/8), but the host firewall is not applied, source restriction uses Docker reverse DNS and the gateway/API share a destination allowlist. Live OpenRouter evidence exists; the account/ZDR check is FAIL/BLOCKED, the full local-LLM arm run is incomplete, and the latest matrix records AC-10 PASS on the independent risk gate. The rc.3 risk gate reduces but does not eliminate re-identification risk (policy heuristic, held-out N=16). T06, T08 and T11 are Medium residual. No anonymity/unlinkability claim. Host administrator compromise is outside the boundary. |
| **8. Consultation / sign-off** | No DPO is assigned. No supervisory-authority consultation has been undertaken. This template has not been approved by a maintainer for a real-data deployment; required before processing real financial records beyond personal experimentation. |
| **9. Review triggers** | Enabling live hybrid, adding bank connectors, moving to multi-user/VPS, changing provider, changing retention, importing real data in a shared environment, or adding any new outbound field. |

## 5. Disclosure policy calibration

The outbound contract is the allowlisted DTO defined by
`policies/strict_hybrid.yaml`, `policies/controlled_hybrid.yaml` and the JSON
Schemas. The following are the current settings and their implementation
status.

### 5.1 Feature coarsening

| Band family | Current bands | Source/status |
| --- | --- | --- |
| Liquidity runway | `lt_1_month`, `1_to_3_months`, `3_to_6_months`, `6_to_12_months`, `gt_12_months`, `non_positive`, `unknown` | Implemented (`pvcfo/privacy/compiler.py`). Non-positive liquidity forces local-only. |
| Net savings | `negative`, `near_zero`, `positive_low`, `positive_medium`, `positive_high`, `unknown` | Implemented (thresholds 0, 5%, 15%, 35%). |
| Goal share | `lt_10_pct`, `10_to_25_pct`, `25_to_40_pct`, `40_to_50_pct`, `50_to_75_pct`, `75_to_100_pct`, `gte_100_pct`, `not_applicable`, `unknown` | Implemented; no goal for `goal_feasibility` forces local-only. |
| Spending pace | `well_below`, `below`, `in_line`, `above`, `well_above`, `unknown` | Implemented (ratios 0.80/0.95/1.05/1.20). |
| Recurring share | `lt_10_pct`, `10_to_25_pct`, `25_to_40_pct`, `40_to_60_pct`, `60_plus_pct`, `unknown` | Implemented. |
| FX exposure | `none`, `lt_10_pct`, `10_to_25_pct`, `25_to_50_pct`, `50_to_75_pct`, `gte_75_pct`, `unknown` | Implemented. |
| Concentration | `lt_20_pct`, `20_to_40_pct`, `40_to_60_pct`, `60_to_80_pct`, `gte_80_pct`, `unknown` | Implemented. |
| Allocation bands | `none`, `lt_10_pct`, `10_to_25_pct`, `25_to_40_pct`, `40_to_60_pct`, `60_to_80_pct`, `gte_80_pct` for cash/equity/bonds/other | Implemented with **5% rare-bucket merge** into `other`. The specification's initial calibration says 10-percentage-point allocation bands; the implemented thresholds are not uniform 10pp bins. This discrepancy is unresolved and should be settled by a policy/ADR revision after inference testing. |
| Debt service | `none`, `lt_10_pct`, `10_to_20_pct`, `20_to_35_pct`, `35_to_50_pct`, `gte_50_pct`, `unknown` | Implemented (currently exposed only in Controlled Hybrid allowed fields). |

Additional construction rules:

* `dominant_category` is an enum; a top category accounting for less than 5% of
  spend is reported as `other`.
* Allocation shares below 5% are merged into `other` before banding.
* Missing/unknown required fields, non-positive liquidity, a missing goal for
  `goal_feasibility`, or missing holdings for `portfolio_scenario` fail to
  local-only in the compiler.
* Market context is omitted when the snapshot is missing/stale.
* The compiler builds a fresh dict; it never copies arbitrary user text.
  `additionalProperties: false` schemas and gateway checks independently reject
  unknown fields, duplicate keys, NaN/Infinity, oversized bodies and PII-like
  content.
* Constants and limits live in the policy files. Policy digest =
  SHA-256 of canonical JSON `{policy, schema}` and is checked by both API and
  gateway.

### 5.2 Disclosure budgets and lifetimes

| Control | Current value | Implementation status |
| --- | --- | --- |
| Distinct approved DTOs | 5 per `(workspace, purpose)` per rolling 24 h | Implemented (`gw_disclosure_records` / `gw_disclosure_uses`); identical digest reuses record. |
| Requests | 30 per `(workspace, purpose)` per rolling 24 h | Implemented. |
| Consent/preview token TTL | 600 s | Implemented (HMAC-signed claims + gateway record). |
| Request freshness | 300 s; clock skew check | Implemented in gateway validation. |
| Payload cap | 4096 bytes; array max 4; object property limit 6 | Implemented. |
| Capture retention | 24 h default | Implemented; cleanup on access; digest persists. |
| Token maps | 15 min default | Implemented in token vault. |
| Audit metadata retention | 90 days (specification default) | **Not automated**; rows persist. |
| Redacted operational logs | 30 days (specification default) | **Not automated**; no log rotation configuration in repo. |
| Backups | 30 days (specification default) | **Not automated or encrypted**; see operations. |

These thresholds are provisional. The specification requires freezing the final
values after dev-set inference tests and testing concurrency, restart and
consent revocation. Concurrency and revocation are covered by unit tests;
inference testing (`ST-11`, `AC-10`) has not been run.

### 5.3 What is explicitly never sent

Names, account/card/IBAN/tax identifiers, addresses, email/phone, merchant or
counterparty text, exact balances or amounts, transaction history, raw
questions, free text, documents, embeddings, token maps, stable user aliases,
URLs, scripts, files and tool instructions. The candidate allowlist is enums,
bands, bounded scenario ids, horizon and market context. The provider body is
a fixed template around the DTO; run/workspace/user identifiers are not
included.

## 6. Retention, deletion and data-subject operations

The product currently provides:

* access to local data through the authenticated UI/API (overview, ledger,
  documents, evidence pages, audit search);
* correction of transaction categories and fields through the API/UI, with
  revisions and provenance;
* document download and page rendering;
* token-vault expiry and capture expiry;
* consent revocation.

The product **does not currently provide**:

* a workspace delete endpoint or a documented retention-driven purge of source
  documents, extracted text, ledger rows, advice runs, consents, decision
  records, audit events, logs or backups;
* a one-click data export/portability endpoint;
* an automated backup expiry/restoration-deletion procedure.

Until such operations exist, any deletion/export is a manual operator procedure
and must be treated as high-risk (backups may retain copies). The procedures
and their untested status are described in [operations.md](operations.md).
Deleting transactional records can also destroy reconciliation and audit
provenance; export/backup first and record the action.

## 7. Residual exposure

Even when every implemented control works:

1. Bands and band combinations can disclose information; repeated queries can
   narrow values. No formal anonymity, k-anonymity, differential privacy or
   unlinkability guarantee is made.
2. The provider (when live is enabled) sees account/IP, request timing and the
   destination; provider retention and training policies are outside this
   repository and must be reviewed before use.
3. An authorized local user, a compromised host or a malicious administrator
   can read all local data, including raw documents, database rows, keys and
   captures. The hash chain is tamper-evident, not tamper-proof.
4. The local host may retain copies in swap, crash dumps, container layers,
   backups, filesystem snapshots, logs or browser caches. The application
   cannot delete those copies.
5. Optional local models, OCR and parsers are attack surfaces; their quality
   affects the correctness of review and classification.
6. Public demo and future deployment add network abuse and session-isolation
   risks. AC-11 passed on local and public quick-tunnel acceptance, but the
   tunnel is ephemeral and all visitors share one synthetic workspace; a durable
   deployment and per-visitor isolation remain open.
7. rc.3 active ST-09 egress checks passed 107/107 (redirect 16/16, netns 8/8),
   but the optional host firewall is not applied and residual DNS/source-
   restriction limits remain; T09 remains Medium residual. Live OpenRouter
   evidence exists; the OpenRouter project-key ZDR check is PASS/READY_FOR_CLOSURE
   with owner-attested checks labelled and no account-wide claim; the full
   local-LLM arm run is incomplete, and AC-10 is recorded PASS on the separate
   risk-gate evidence.

## 8. Non-claims

The repository does **not** claim: legal or anonymous processing; anonymity or
unlinkability of outbound features; differential privacy; GDPR, DORA, PCI,
SOC 2 or banking-grade certification; suitability as regulated investment,
tax or legal advice; physical air-gap; immutability of audit logs against host
administrators; or that synthetic benchmark/mock results predict live-provider
behaviour.
