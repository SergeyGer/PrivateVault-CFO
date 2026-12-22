# ADR-001: Single-user, externally read-only scope

- **Status:** Accepted for `v1.0.0-rc.1` (implementation baseline; date 2026-12-22)
- **Decision owner:** Project maintainer
- **Related requirements:** specification product scope (P0/P1/P2 and
  explicitly excluded scope), `FR-14`, `FR-20`, `FR-21`, `SEC-02`, `SEC-04`,
  `T04`

## Context

The product is a personal CFO demonstrator. The specification targets a
single authenticated owner, excludes payment initiation, automatic trading,
private keys/seed phrases, custody, full corporate accounting, regulated
investment advice and a multi-tenant production service. It defers read-only
live banking, broker and wallet connectors to P2.

The implementation therefore has one default workspace, one local UI login and
one automation bearer token. It can create, correct and reconcile local records
and run deterministic analytics; it has no path that initiates a payment,
places a trade or changes an external account. "Read-only" describes the
relationship to external financial systems, not the local ledger.

## Decision

1. One local owner and one workspace (`PVC_FO_WORKSPACE_ID`, default
   `default`). All rows carry `workspace_id` and queries filter by it.
2. Browser authentication is the local password session with CSRF protection;
   automation uses a static bearer service token that is restricted to the
   default workspace (`docs/api-contract.md`).
3. No live banking, broker or wallet connectors, no credential storage for
   third parties, no payment initiation, no trading, no custody and no
   outbound financial actions.
4. The product may mutate its own local records (imports, corrections,
   scenarios, goals, consents and advice runs). Those mutations are local and
   reversible through provenance where the data model allows it.
5. The public demo, if deployed, is synthetic data only and is not a user
   account service (`FR-21`).

## Consequences

Positive:

* Small authentication and authorization surface; no third-party OAuth or
  credential custody; easier local deployment and privacy review.
* No provider/model output can trigger a financial action (`FR-14`).
* Workspace-scoped data model is already in place for a later, separately
  reviewed multi-user design.

Negative / accepted:

* No sharing, household roles or delegated access.
* One workspace means a compromised local credential exposes the entire ledger;
  no TLS termination or remote access design is included.
* Automated tests for multi-tenant isolation and full authenticated API flows
  are not part of this scope; the in-process ST-04 control exercises
  unauthenticated, CSRF, service-token and cross-workspace rejection.
* Users need manual import from their bank; convenience connectors remain P2.

## Alternatives considered

| Alternative | Why not chosen for v1.0 |
| --- | --- |
| Multi-tenant SaaS | Out of scope, expands legal, auth, isolation and operational risk; no tenancy tests. |
| Live read-only bank connectors | P2; requires credential handling, provider agreements and new threat analysis. |
| Telegram upload/command bot | Explicitly excluded; moves sensitive uploads and replies through an external service. |
| Split "viewer" and "admin" roles per workspace | Not needed for one owner; can be added with multi-user support. |

## Implementation files

- `pvcfo/config.py` (`workspace_id`, single-user settings)
- `pvcfo/db/models.py`, `pvcfo/db/session.py`
- `pvcfo/api/auth.py`, `pvcfo/api/deps.py`, `pvcfo/api/helpers.py`
- `pvcfo/api/routes/` (workspace-scoped route handlers)
- `pvcfo/advisor/validator.py` (no execution path)
- `docker-compose.yml`, `docker-compose.demo.yml`
- `docs/api-contract.md`, `docs/engineering-contracts.md`

## Verification

Covered by workspace-scoping checks in
`tests/unit/test_ledger_service.py::test_balance_queries_reject_wrong_workspace`
and source review of the routes. Dedicated authenticated-API/cross-scope
security tests (`ST-04`) and public-demo isolation tests (`ST-16`) are not
present; see [../traceability.md](../traceability.md).
