"""PrivateVault CFO - local-first, privacy-preserving personal CFO.

The package is organised as a set of domain modules that mirror the logical
trust boundaries described in the technical specification:

* ``pvcfo.masking``   - deterministic PII detection / masking / extraction
* ``pvcfo.ingestion`` - statement/receipt/CSV parsing and reconciliation
* ``pvcfo.ledger``    - authoritative double-entry personal ledger
* ``pvcfo.engine``    - deterministic forecasts, scenarios and portfolio maths
* ``pvcfo.privacy``   - typed feature compiler, policy and consent
* ``pvcfo.gateway``   - isolated Financial Privacy Gateway and provider adapters
* ``pvcfo.rag``       - local embeddings, Qdrant index and retrieval
* ``pvcfo.advisor``   - typed intents, orchestration and proposal validation
* ``pvcfo.audit``     - hash-chained audit evidence
* ``pvcfo.market``    - public market/rate adapter (no private inputs)
* ``pvcfo.api``       - local FastAPI service and static UI hosting

Thin deployable entrypoints live in ``services/`` and the React UI in
``apps/web``.  See ``docs/architecture.md`` for the mapping.
"""

__version__ = "1.0.0rc1"
APP_NAME = "PrivateVault CFO"
