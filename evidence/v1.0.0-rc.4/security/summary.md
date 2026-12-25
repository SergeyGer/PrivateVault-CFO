# Security controls evidence — v1.0.0-rc.4

- Generated: `2026-12-24T17:46:24Z`
- Duration: 55.469 s
- Summary: PASS 16, FAIL 0, NOT_RUN 0, BLOCKED 0

| ID | Control | Status | Evidence |
|---|---|---|---|
| ST-01 | Malformed, oversized and scripted files | **PASS** | adversarial fixtures extracted safely; malicious/oversized/scripted/malformed inputs rejected |
| ST-02 | German formats and closing-balance mismatch | **PASS** | German date/amount parsed; mismatch stayed in review and approval was refused with no posting |
| ST-03 | Concurrent reimport / duplicate protection | **PASS** | four concurrent identical uploads and a sequential reimport produced one job/document |
| ST-04 | API authentication, CSRF and cross-scope access | **PASS** | unauthenticated and cross-workspace access rejected; CSRF enforced on cookie mutations; service token scoped to default workspace |
| ST-05 | Prompt injection in untrusted text | **PASS** | synthetic prompt-injection text remained evidence data; typed intent/DTO and parameter allowlist unchanged |
| ST-06 | Canary scan of hybrid capture, logs and DB | **PASS** | captures/logs/DB scanned for corpus canaries after valid and PII-denied hybrid executions; no hits |
| ST-07 | CSP and local-only UI assets | **PASS** | dist index uses local assets only; no telemetry domains; API response carries strict CSP/security headers |
| ST-08 | Secret scan and Compose least privilege | **PASS** | repository scan found no obvious real secrets; .env/.git-token are ignored, untracked and absent from history; Compose has no privileged/host-network/docker.sock settings |
| ST-09 | Per-container egress matrix | **PASS** | all live egress matrix checks passed |
| ST-10 | Actual outbound mock capture canary scan | **PASS** | mock outbound capture inspected: fixed provider body contains only canonical DTO, authorization redacted, no canaries or run/workspace metadata; denied run has no capture |
| ST-11 | Inference/linkability baseline and disclosure budget | **PASS** | strict-band reconstruction baseline computed and gateway distinct-DTO budget enforced (5 allowed, 6th denied, reuse recorded); no anonymity claim |
| ST-12 | Invalid proposal negative controls | **PASS** | typed validator rejected every invalid cloud-proposal control and all corpus invalid-proposal payloads (out of cloud proposal contract) |
| ST-13 | Provider timeout, 429, 503 and circuit breaker | **PASS** | timeout/429/503 degraded locally with one bounded retry; circuit opened after three failures and recovered after reset; fake clock slept no wall time |
| ST-14 | Missing and stale FX handling | **PASS** | missing FX raised FX_RATE_MISSING (no 1:1 fallback); stale rate was flagged and conversion returned the stale flag |
| ST-15 | Audit and policy tamper detection | **PASS** | ledger audit chain detected payload tampering; gateway denied policy digest mismatch and unknown policy; gateway audit chain verified |
| ST-16 | Demo restrictions, rate limits and session isolation | **PASS** | demo blocked uploads, market refresh and hybrid advice; wrong-workspace session rejected; demo request quota returned 429 |

Reproduce with `.venv/bin/python scripts/run_security_controls.py`.
PASS means the check was executed in-process in this run; NOT_RUN/BLOCKED are not passes.
