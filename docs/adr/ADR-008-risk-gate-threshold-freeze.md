# ADR-008: High-risk disclosure gate with a frozen DEV-calibrated threshold file

- **Status:** Accepted for `v1.0.0-rc.3` (date 2026-12-24); rc.4 retains this
  evidence for AC-10 and reports it separately from the now-complete Arm E
  matrix.
- **Decision owner:** Project maintainer
- **Related requirements:** `SEC-06`, `FR-12`, `AC-10`, `ST-11`

## Context

The compiler already coarsened bands and the gateway enforced a disclosure
budget, but there was no frozen, reproducible gate that denied high-risk
combinations (known-anchor reconstruction, narrow-band pairs, differencing and
cross-request linkability) before budget reservation and provider egress. AC-10
required a reconstruction/linkability report, thresholds frozen on a DEV split,
and 100% denial of flagged held-out combinations, without claiming anonymity or
differential privacy. The rc.2 Arm E local-LLM performance work was incomplete,
so the release needed an AC-10 assessment that was independent of Arm E while
still reporting the Arm E gap honestly.

## Decision

1. **Add a local risk assessor** in `pvcfo/privacy/risk.py` that computes
   known-anchor error, narrow-band/anchor combinations, differencing interval
   narrowing and linkability fingerprint scores against a frozen attacker
   baseline.
2. **Freeze thresholds before held-out evaluation.** `pv-risk-v1` was calibrated
   on the synthetic DEV split (256 combinations, 64 feasible) and frozen with
   config SHA-256
   `ce397c059fa4f7e04273512a26c6d0245672d19ffb709105d5b64a28047e430c`
   at 2026-12-24T12:46:10Z. The selected values are `max_error_pp=2.0`,
   `max_width_ratio=0.25`, `min_reduction_ratio=0.1`, `score_threshold=2.0`.
   Held-out fixtures were not used for tuning.
3. **Enforce fail-closed in the production path.** The compiler attaches the
   signed local risk assessment to the compile result; the gateway denies
   high-risk requests before budget reservation and provider calls, and records
   the decision in the audit chain. The policy is unchanged for ordinary
   requests.
4. **Report both the gate and the performance evidence.** AC-10 is assessed on
   the risk-gate/re-identification evidence; the Arm E local-LLM performance
   run remains a separate benchmark item. No anonymity, unlinkability or
   differential-privacy claim is made.
5. **Keep threshold changes explicit.** Any change to the frozen file requires a
   new calibration run, a recorded hash/timestamp, and a superseding ADR.

## Consequences

Positive:

* High-risk combinations are denied consistently before any disclosure budget is
  spent or any provider call is made.
* The decision is reproducible and auditable (threshold file hash, DEV/held-out
  split hashes, per-request/per-field evidence).
* Risk evidence is produced without live provider calls and does not depend on
  Arm E.

Negative / accepted:

* The threshold set is a calibrated policy heuristic, not a proof. The held-out
  suite is synthetic and small (16 high-risk combinations in four classes, 17
  ordinary requests); unknown attacks, provider metadata and host compromise
  remain residual.
* The gate can produce false denials for unusual but compliant configurations.
* A direct gateway caller that omits the signed compiler risk context is still
  checked structurally and via history, but not against undisclosed local
  anchors.
* Risk history is workspace-scoped (and `profile_key`-filtered when supplied)
  within the frozen 24 h window; cross-purpose accumulation is out of scope for
  this policy.

## Alternatives considered

* Treat the existing ST-11 baseline as sufficient: rejected, because it did not
  freeze thresholds or enforce held-out denial before egress.
* Tune thresholds after seeing held-out results: rejected; it would invalidate
  the acceptance interpretation.
* Add a strong anonymity/DP mechanism: out of scope for rc.3 and would require a
  different threat model, data model and review.

## Implementation and verification

* Implementation: `pvcfo/privacy/risk.py`, `pvcfo/privacy/risk_thresholds.json`,
  compiler hook in `pvcfo/privacy/compiler.py`, gateway check in
  `pvcfo/gateway/service.py`, audit records in `pvcfo/gateway/store.py`.
* Evidence: `evidence/v1.0.0-rc.3/risk/`,
  `evidence/v1.0.0-rc.3/metrics/reidentification.json`,
  [docs/risk-evaluation.md](../risk-evaluation.md).
* Result: 16/16 held-out high-risk combinations denied (4/4 per class), 17/17
  ordinary requests allowed, 0 false denials, `policy_relaxed=false`, audit
  chain valid; known-anchor approved mean error 3.0087 pp vs ST-11 baseline
  3.7589 pp; linkability top-1 0.3333 after gate (0.4348 baseline, 0.5217
  before); concurrency 10 → 5 allowed/5 denied, overspend 0; restart preserved
  budget; mock arm D utility 1.0 before/after. The latest generated acceptance
  matrix records AC-10 PASS on this evidence.
