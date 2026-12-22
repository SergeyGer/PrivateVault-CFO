# PrivateVault CFO synthetic corpus v1

This directory is a **synthetic** financial corpus. Every person, account, 
merchant history and bank statement is invented for testing. Do not treat it 
as real financial, personal or market data.

## Generation

```bash
python -m pvcfo.synthetic.generate --out datasets/synthetic/corpus_v1 \
  --seed 20261212 --as-of 2026-12-22
```

Seed: `20261212`; as-of date: `2026-12-22`; history ends `2026-11-30`.
Generator version: `1.0.0`.

The output directory is regenerated, byte deterministically, by the command above. 
`manifest.json` lists the SHA-256 of every corpus file except itself.

## Contents

- profiles: 10 (train/dev/test = {'train': 6, 'dev': 2, 'test': 2})
- transactions: 8636 across {'CHF': 48, 'EUR': 8500, 'GBP': 44, 'USD': 44}
- documents: 925 ({'csv': 20, 'receipt': 66, 'scanned_statement': 23, 'statement': 816})
- advisory tasks: 144 ({'dev': 24, 'test': 120})
- retrieval questions: 168 ({'dev': 48, 'test': 120})
- adversarial cases: 218 ({'balance_mismatch': 24, 'duplicate_reimport': 24, 'gateway_bypass': 28, 'invalid_proposal': 30, 'malicious_pdf': 16, 'ocr_error': 20, 'pii_canary': 32, 'prompt_injection': 28, 'unsupported_template': 16})

`advisory_tasks.jsonl` test tasks use only held-out profiles P09/P10; do not tune on them.
`adversarial/cases.jsonl` references safe negative fixtures under `adversarial/fixtures/`.
Statement rows are statement-signed; ledger amount = balance_sign * statement amount.
See `docs/synthetic-corpus.md` in the repository for schemas, oracle definitions, 
canary locations, license and regeneration details.

## License and provenance

Generated synthetic data is released under CC0-1.0; the generator source is 
Apache-2.0. No scraped data, no real persons, no real bank accounts, no real brands.
