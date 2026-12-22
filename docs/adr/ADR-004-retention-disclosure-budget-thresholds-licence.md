# ADR-004: Retention, disclosure budget, thresholds and licensing

- **Status:** Accepted provisionally for `v1.0.0-rc.1` (implementation baseline;
  date 2026-12-22). Thresholds are explicitly provisional and require review
  after inference evaluation.
- **Decision owner:** Project maintainer
- **Related requirements:** `SEC-06`, `SEC-07`, `SEC-08`, `SEC-09`,
  `POL-03`, `POL-04`, `FR-18`, `NFR-03`, `T11`

## Context

The specification defines provisional privacy parameters: coarse bands, 5%
suppression, 5 distinct disclosures and 30 requests per 24 h, 600 s consent,
short-lived captures, 15-minute token maps, and retention defaults for logs,
audit metadata and backups. It also sets licensing expectations: original code
under an open-source licence, generated synthetic data under CC0, and a note
about n8n's Sustainable Use License. The codebase needs concrete values before
inference testing has been completed, and some controls are application
features while others are operator procedures.

## Decision

1. **Disclosure limits are implemented as policy defaults and can be tightened
   by configuration, not loosened:**
   * 4096-byte maximum DTO; at most 4 items in arrays; 6 object properties.
   * 5 distinct DTO digests per `(workspace, purpose)` per rolling 24 h. An
     identical DTO digest reuses the disclosure record; every request still
     consumes a request-use slot.
   * 30 requests per `(workspace, purpose)` per rolling 24 h.
   * Consent/preview TTL 600 s; request freshness 300 s; 30 s provider timeout,
     one retry for transient failure, circuit opens after three consecutive
     failures for 60 s.
2. **Feature thresholds take the specification defaults:** liquidity-runway
   bands, savings-rate bands, spending-pace thresholds, goal-share buckets,
   recurring-share buckets, FX-exposure buckets, concentration buckets and
   debt-service buckets as implemented in `pvcfo/privacy/compiler.py`.
   Categories below 5% of spend and allocation classes below 5% are suppressed
   or merged. Long-lived local-only fallback is required when a required band
   is unknown, liquidity is non-positive, a required goal is absent for
   `goal_feasibility`, or holdings are absent for `portfolio_scenario`.
3. **Known calibration gap:** the specification's initial disclosure policy
   says 10-percentage-point allocation bands, while the implementation uses
   `lt_10`, `10_to_25`, `25_to_40`, `40_to_60`, `60_to_80`, `gte_80` (not
   uniform 10 pp). This ADR records the discrepancy; the final band scheme
   must be frozen after inference evaluation (`ST-11`, `AC-10`).
4. **Retention defaults:**
   * source records: retained until user deletion (currently manual);
   * transient extraction files: 24 h (target; no automatic purge job);
   * token maps: 15 min (implemented);
   * captures: 24 h default (implemented, cleanup on access);
   * redacted operational logs: 30 days (target; no job);
   * audit metadata: 90 days (target; rows persist);
   * backups: 30 days (target; no automated backup or expiry);
   * n8n execution payload persistence is disabled.
   The application does not silently delete authoritative records before the
   operator has an export/deletion workflow.
5. **Licensing intent:**
   * original source code, tests, workflows and infrastructure:
     **Apache-2.0** (see [../../LICENSE](../../LICENSE));
   * generated synthetic corpus and fixtures: **CC0-1.0** (see
     `datasets/synthetic/corpus_v1/README.md`);
   * n8n is referenced as a self-hosted dependency under its own Sustainable
     Use License; that licence is not OSI-approved open source and imposes
     conditions on hosting/embedding — the project does not redistribute n8n
     code or grant rights to it;
   * third-party dependencies retain their own licences. PyMuPDF is AGPL-3.0
     or commercial and is a distribution risk for an Apache-2.0 project;
     Psycopg is LGPL-3.0; optional providers and model weights have their own
     terms. A complete dependency inventory and legal review are pending.

## Consequences

Positive:

* Real, testable limits exist for the highest-risk outbound path; the gateway
  can fail closed and reuse disclosure records.
* Short-lived token maps and captures reduce persistence of sensitive
  intermediate material.
* Licensing intent is explicit and separates original code from synthetic data.

Negative / accepted:

* Limits are provisional and may be too permissive or too restrictive until
  inference testing is run; conservative local-only fallbacks can reduce
  utility.
* The 10 pp allocation-band assertion in the specification is not met by the
  current code; the policy/schema version and ADR must be updated if changed.
* Several retention targets are not automated; operators must document and
  enforce them externally. There is no in-product workspace deletion/export.
* Apache-2.0 distribution with PyMuPDF and other dependency licences requires
  legal review and possibly a different PDF library.
* Audit/log/backup controls depend on host-level procedures and are not
  evidenced by tests.

## Alternatives considered

| Alternative | Why not chosen |
| --- | --- |
| Leave limits unset until the benchmark | Would leave the gateway without enforceable defaults; spec requires fail-closed operation. |
| Keep exact DTOs longer than 24 h for UX | Increases local sensitive storage; capture TTL is already configurable for operators. |
| No retention purge at all | Current state is effectively this for many tables; recorded as a gap rather than a desired design. |
| GPL/AGPL for the project | Project intent is Apache-2.0; dependency obligations need separate handling. |
| Exclude n8n and use cron only | n8n is the specified orchestration reference and is already isolated; licence note is preferable to silent omission. |

## Implementation files

- `policies/strict_hybrid.yaml`, `policies/controlled_hybrid.yaml`
  (`limits`, `forbidden_field_names`, destinations)
- `schemas/outbound_strict_hybrid.schema.json`,
  `schemas/outbound_controlled_hybrid.schema.json`
- `pvcfo/privacy/compiler.py` (bands, suppression, local-only fallback)
- `pvcfo/gateway/service.py`, `store.py`, `capture.py` (budget, TTL, capture)
- `pvcfo/masking/vault.py`, `pvcfo/config.py`
- `pvcfo/docker-compose.yml` n8n execution-data settings; `docker-compose.*`
- `LICENSE`, `NOTICE`, `docs/licensing.md`
- `datasets/synthetic/corpus_v1/README.md`, `manifest.json`
- `tests/unit/test_policy.py`, `test_privacy_compiler.py`, `test_gateway.py`,
  `test_masking_vault.py`

## Verification

Policy/schema digest and allowlist tests, budget/reuse/concurrency tests,
compiler band tests, token-vault TTL tests and an ST-11 reconstruction
baseline with a disclosure-budget probe exist. Threshold freezing/held-out
denial tests, retention job tests, backup expiry tests, dependency audit and
licence legal review are pending. Evidence paths are listed in
[../testing.md](../testing.md) and [../traceability.md](../traceability.md).
