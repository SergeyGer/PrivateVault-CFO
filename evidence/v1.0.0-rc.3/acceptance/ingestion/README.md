# AC-01 ingestion and ledger reconciliation acceptance (v1.0.0-rc.3)

Executed by `scripts/run_acceptance_ingestion.py` on 2026-12-24, HEAD
`86a74f7e24218f10043d794e78651232190a018e` (worktree dirty because the
ingestion parser fix and the new acceptance scripts/evidence were uncommitted
at generation time).

## Reproduce

```bash
.venv/bin/python scripts/run_acceptance_ingestion.py --workers 1
.venv/bin/pytest tests/acceptance/test_acceptance_ingestion.py -q
```

The runner imports the frozen corpus through the real ingestion service
(`submit_import` → worker → review → ledger) into temporary SQLite databases
with seeded profile workspaces/accounts.  It uses no parser-only shortcut and
no network.  RAG indexing is out of scope and Qdrant was disabled.

## Scope

All applicable frozen statement-like documents from `corpus_v1`:

| Document kind | Count | Accepted | Reconciled |
| --- | ---: | ---: | ---: |
| Text statements | 816 | 816 | 816 |
| Scanned statements (OCR) | 23 | 23 | 23 |
| CSV exports (statement-equivalent) | 20 | 20 | 20 |
| **Total** | **859** | **859** | **859** |

`statements_total` in the compact metrics is 859 (text + scanned + CSV);
`statement_documents_total` is 839 (text + scanned).  Receipts are excluded
because they are not statements.

## Files

- `report.json` — full phase reports, per-statement results, ledger and OCR detail.
- `statements.jsonl` — one raw per-document result per line.
- `run.log` — execution log.
- `../metrics/ingestion_acceptance.json` — compact metrics for the matrix.

## Results

- `all_statements_accepted` = true; 859/859 accepted and reconciled.
- `reconciled_pct` = 100.0 in original currency; no FX conversion.
- Frozen golden ledger: 8,636/8,636 transactions matched exactly; 35/35
  statement accounts matched their golden closing balance; 35 opening-balance
  transactions; 0 duplicate fingerprints/postings.
- OCR path: 23/23 scanned statements used OCR, 100% OCR coverage; min
  confidence 0.9399, average 0.9444.
- Idempotency: re-importing all 859 documents created 0 new documents/postings;
  the explicit `Idempotency-Key` replay returned the same job.
- Overlap: the 23 scanned statements and 20 CSV exports are deliberate
  overlapping duplicates of their source statements.  All 43 were accepted via
  explicit `OVERLAPPING_STATEMENT` review with 0 rows posted and 666 rows
  skipped; the final ledger remained exactly the 8,636 golden transactions.
- Concurrency: 4 concurrent identical submissions produced 1 document/job; 2
  concurrent overlapping workers over one workspace produced one committed and
  one review-required job with 0 duplicate postings.  Mechanism: atomic job
  claim (`UPDATE ... WHERE status='received'`), unique
  `(workspace_id, account_id, fingerprint)` transaction constraint, unique
  `(workspace_id, sha256)` document constraint, and content-addressed
  idempotency.  `concurrent_workers` = 4.
- All required duplicate counters are 0: `duplicate_postings_total`,
  `reimport_duplicate_postings`, `overlap_duplicate_postings`,
  `concurrency_duplicate_postings`; `failures` is empty.

## Pipeline fix found during acceptance

Four OCR-scanned credit-card statements (P04/P05/P07/P09 2026-06) read a long
numeric reference with a spurious space inserted by Tesseract, e.g.
`ATL-CC-2026-0001 84` instead of `ATL-CC-2026-000184`.  The extra reference
created a new fingerprint and a false `CLOSING_BALANCE_MISMATCH` during the
overlap review.  A minimal fix was applied in `pvcfo/ingestion/parsers.py`:
for `method == "ocr"` row references, whitespace between digits is removed
before fingerprinting; text/CSV references are unchanged.  The fix was
verified on the failing P04 scan and the full rerun reconciled all 23 scans.
This is the only source change owned by this workstream and is currently
uncommitted.

## Metric keys consumed by the matrix

`all_statements_accepted`, `statements_total`, `statements_accepted`,
`statements_reconciled`, `reconciled_pct`, `scanned_statements_total`,
`scanned_statements_reconciled`, `original_currency_ok`,
`duplicate_postings_total`, `reimport_duplicate_postings`,
`overlap_duplicate_postings`, `concurrency_duplicate_postings`,
`concurrent_workers`, `failures`, `generated_at`, `corpus_manifest_sha256`,
`commit`, `commands`, `limitations`.

## Limitations

- The main import is serialized (`--workers 1`).  An exploratory parallel
  account-import run that combined many writers with concurrent review
  approvals hit SQLite `BUSY_SNAPSHOT` (`database is locked`); the dedicated
  concurrency suite still exercises concurrent identical submissions and
  concurrent overlapping import workers over the same workspace.  PostgreSQL
  uses the same unique constraints and atomic job-claim mechanism.
- Scanned statements are overlapping duplicates of source text statements, so
  they were accepted with the explicit `OVERLAPPING_STATEMENT` override rather
  than posting new rows.
- Acceptance runs on temporary SQLite (WAL, busy_timeout=30s), Qdrant disabled;
  RAG/outbox indexing is not part of the AC-01 ledger gate.
