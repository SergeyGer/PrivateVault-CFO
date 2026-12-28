# Contributing to PrivateVault CFO

Thank you for helping improve this local-first reference implementation. The
project is a synthetic-data-only demonstrator; contributions that make the
security, privacy or accounting controls more verifiable are especially
valuable.

## Ground rules

* **No real financial data or secrets.** Never commit real statements,
  account/card numbers, identities, `.env`, keys, cookies, transcripts of real
  sessions or provider credentials. Use the synthetic corpus and canaries in
  tests.
* **Local-first invariants are not optional.** Do not add a path that sends raw
  documents, identifiers, free text, embeddings or token maps to a provider, or
  that lets model output execute a financial action. New outbound fields need
  a policy/schema change, an ADR and security tests.
* **Privacy by construction.** Extend the typed compiler and gateway
  allowlists; do not add regex redaction of arbitrary prompts. Denials must
  fail closed. Never relax a policy on fallback.
* **No false claims.** Mark tests/evidence as executed only when there is an
  artifact. Mock or replay results are labelled mock/replay. Do not label live,
  verified, audited, anonymous or air-gapped without evidence.
* **Licence.** Contributions are accepted under the project's Apache-2.0
  licence. Do not add dependencies with incompatible terms without a
  documented licensing review (see [docs/licensing.md](docs/licensing.md)).

## Development setup

Prerequisites: Python 3.12, Node 22/npm, Docker + Compose v2 for the reference
stack, and Tesseract for local OCR tests if not using the containers.

```bash
make setup            # creates .venv, installs Python/web/e2e deps, copies .env.example
make lint
make test-unit
make web-build
```

`make setup` copies `.env.example` to `.env` only if it does not exist. Replace
all placeholder secrets locally; never commit `.env`. The default configuration
is `local_only` with the mock provider.

Useful targets (see `make help`):

| Target | Purpose |
| --- | --- |
| `make test-unit` | pytest unit suite |
| `make test-integration` | integration tests; needs local Qdrant (skipped if absent) |
| `make test-security` | security tests (tests/security) |
| `make test-e2e` | Playwright E2E against a running stack (`E2E_BASE_URL`) |
| `make benchmark` | benchmark-marked tests |
| `make benchmark-run` | POST `/v1/benchmarks/run` on a running API (quick) |
| `make evidence` / `make verify-release` | write/verify `evidence/<release>/<suite>/` |
| `make up` / `make hybrid-up` / `make demo-up` / `make test-up` | Compose profiles |
| `make seed-demo` / `make demo-seed` | seed synthetic demo data (local DB or the isolated demo stack) |
| `make demo-down` | stop the isolated demo project (volumes preserved) |

For the isolated synthetic demo from a clean checkout:

```bash
git clone https://github.com/SergeyGer/PrivateVault-CFO.git
cd PrivateVault-CFO
cp .env.example .env     # replace change_me_* for any private/hybrid use; demo creds are public
make demo-up
make demo-seed
# http://127.0.0.1:28000 — login demo / synthetic-demo-2026 (docs/demo.md)
make demo-down
```

If you regenerate the synthetic corpus in place, use the safe path documented in
`docs/synthetic-corpus.md` (`--force` verifies manifest/composition/checksums and
stages before atomic replacement). Never delete the frozen corpus or bypass it
manually.

CI (`.github/workflows/ci.yml`) runs lint/compile, unit tests, frontend
typecheck/build, static schema/policy/secret/workflow checks, and integration
tests with a Qdrant service; a manual/nightly job runs integration and security
suites. CI does not replace local verification of live providers, host
firewall/egress from containers, browser E2E or performance.

## Making a change

1. Open an issue or record the requirement IDs (`FR-*`, `SEC-*`, `NFR-*`,
   `AC-*`, `T*`, `ST-*`) the change addresses.
2. Add or update tests first where practical. Privacy/masking changes need
   edge-case coverage (IBAN, SWIFT, multi-currency amounts, dates, invoice-like
   references, known names). Monetary logic needs integer-minor-unit tests.
   Gateway/policy changes need negative controls (schema, consent, budget,
   destination, tamper).
3. Keep schema/policy changes versioned. Policies and JSON Schemas are checked
   for digest consistency and must be generated/synchronised from the contract
   source as documented in `docs/engineering-contracts.md` and
   `scripts/build_contracts.py`. Never edit generated expectations to make a
   test pass without updating the contract and ADR.
4. Update the relevant documentation and, for architecture/scope/privacy/
   licensing decisions, add an ADR under `docs/adr/`.
5. If you add a setting, update `.env.example` and any profile overrides, with
   safe local defaults and no secret. Sensitive settings must stay out of logs.
6. Keep changes focused. Do not reformat unrelated code or regenerate the
   synthetic corpus, benchmark results or screenshots unless the change
   requires it. Generated artifacts need their manifest updated.

## Tests and evidence

* Unit tests live in `tests/unit`; integration tests requiring local services
  live in `tests/integration`; the ST-01–ST-16 control lab is
  `pvcfo/benchmark/security_lab.py` (mostly in-process; ST-09 runs the
  read-only Docker/proxy verifier and needs the local stack); Playwright tests
  are in `tests/e2e`; benchmark tests use the `benchmark` marker.
* A passing unit test is not a release gate. Do not mark an acceptance
  criterion PASS from code reading or screenshots. Use the evidence policy in
  `docs/testing.md` and `docs/traceability.md`.
* Evidence bundles include manifests, JUnit XML, sanitized logs, metrics and
  checksums. Never include real data, secrets, raw prompts or captured
  personal content. Do not use screenshots as evidence of network behaviour.
* Live-provider/local-model checks must run in a dedicated environment with
  synthetic data, explicit consent and a budget. Mark them NOT RUN when they
  were not executed.

## Code conventions

* Python 3.12; Pydantic v2, FastAPI, SQLAlchemy 2; ruff and mypy settings live
  in `pyproject.toml`.
* Money is integer minor units via `pvcfo.core.money`; never use floats for
  posted money. FX uses integer micros and must never fall back to 1:1.
* All private rows are workspace-scoped; every query must filter by
  `workspace_id`.
* Stable error codes use `pvcfo.core.errors`; never leak tracebacks or raw
  payloads in API errors/logs.
* IDs/digests use canonical JSON and the helpers in `pvcfo.core`; do not invent
  ad-hoc hashing formats for persisted data.
* Frontend: React + TypeScript, local assets only, no external analytics/fonts/
  CDNs, no `dangerouslySetInnerHTML`, accessible controls and keyboard
  navigation, and no raw PII in browser logs.

## Security reports

Do not open a public issue for a vulnerability. Follow
[SECURITY.md](SECURITY.md). Use synthetic fixtures and avoid touching real or
other users' data.

## License

By contributing, you agree that your contributions are licensed under the
Apache License 2.0 (see [LICENSE](LICENSE)). The synthetic corpus is CC0-1.0;
third-party dependencies and n8n remain under their own licences (see
[docs/licensing.md](docs/licensing.md) and [NOTICE](NOTICE)).
