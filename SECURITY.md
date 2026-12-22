# Security policy

PrivateVault CFO is a pre-release single-user reference implementation. It is
not a certified banking system, regulated adviser or anonymity tool. The
threat model, explicit assumptions and residual risks are in
[docs/threat-model.md](docs/threat-model.md); control-to-evidence status is in
[docs/traceability.md](docs/traceability.md).

## Supported versions

| Version | Status |
| --- | --- |
| `v1.0.0-rc.1` (`1.0.0rc1`) | Current release candidate; best-effort fixes only |
| Older / unreleased snapshots | Not supported |

There is no production release, no long-term-support branch and no committed
security SLA. No supported version should be exposed to untrusted networks as a
multi-user service.

## Reporting a vulnerability

Do **not** open a public issue containing exploit details, real financial
records, credentials or personal data. Use a private channel:

* once the repository is published, use GitHub private vulnerability reporting
  / a security advisory on the project repository; or
* until a public repository/security contact is established, contact the
  maintainer through the private channel by which you received this build.

A dedicated security contact and repository URL have not yet been confirmed in
this snapshot. Configure one before publishing the repository. Never paste
`.env`, API keys, account identifiers or real statements into a report.

Please include: affected version/commit, component or file, configuration
profile (local/hybrid/demo/test), reproduction steps using **synthetic** data,
observed impact, and any suggested fix. If you discovered a leaked secret,
revoke/rotate it immediately; do not wait for a report response.

Reports are handled on a best-effort basis. No response-time commitment is
offered for the release candidate. Do not test against the future public demo
in ways that degrade service, access other visitors' sessions or introduce
real personal data.

## Security-relevant design

* Local-only default: no provider path exists in the default Compose profile.
* Hybrid mode requires explicit opt-in and per-preview consent; the
  privacy gateway is a separate service/database with no ledger or token-vault
  access.
* Outbound payloads are constructed from allowlisted typed features, validated
  against versioned JSON Schemas and a policy digest, and checked for consent,
  destination, request freshness and disclosure budget. Denials never fall back
  to a wider policy.
* Deterministic local calculation and validation; no model output can trigger a
  payment, trade, account change or tool call.
* Session + CSRF authentication, localhost-only port publication, CSP with
  local assets only, no external analytics.
* Encrypted token vault with TTL; capture files TTL-limited and header-redacted.
* Hash-chained local and gateway audit trails (tamper-evident, not immutable
  against a host administrator).

## Secure deployment checklist

1. Copy `.env.example` to `.env` (never commit it) and replace every
   `change_me_*` value with a unique secret. `Settings.default_secrets_in_use()`
   lists unchanged development secrets.
2. Keep the default local profile unless you need hybrid mode. Hybrid requires
   separate configuration, explicit consent and review of provider terms.
3. Bind only to localhost. Do not expose the port-relay ports to a LAN or the
   internet without a reviewed reverse proxy, TLS, authentication hardening and
   a new threat assessment. Qdrant, n8n, masking-api and privacy-gateway are
   also published on localhost by the relay.
4. Apply host disk/volume encryption and encrypted backups outside the
   application; back up/restore was not tested here.
5. For hybrid deployments, review the egress-proxy allowlist, run
   `infra/scripts/verify_egress_matrix.py --active`, and apply the optional
   `infra/firewall/` rules only after review. Container networking is the
   primary control; the host firewall is not applied by the project.
6. Keep live cloud disabled unless you have reviewed the provider terms and
   run the explicit synthetic consent/budget test. The default provider is the
   deterministic mock labelled `mock/replay`.
7. Digest-pin and scan container images (n8n and Qdrant are tag-pinned but not
   digest-pinned).
   Use synthetic data only in tests, demos and CI.
8. Read [docs/known-limitations.md](docs/known-limitations.md) before treating
   this build as suitable for real financial records.

## Current evidence gaps

At the snapshot used for this policy:

* Unit and integration tests exist, and the ST-01–ST-16 control laboratory
  recorded **16 PASS, 0 FAIL, 0 NOT_RUN, 0 BLOCKED**. ST-09 used the read-only
  Docker/proxy verifier against the live stack (topology and allow/deny
  decisions); active direct-egress probes and host firewall rules were not
  applied. See `evidence/v1.0.0-rc.1/security/`.
* The frozen benchmark ran with the deterministic **mock/replay** provider
  (live status BLOCKED; transaction retrieval ran against Qdrant, document
  retrieval NOT_RUN); it is not evidence of live provider behaviour. See
  `benchmarks/results/latest.json`.
* Live DeepSeek, a real local Ollama model, active direct-egress probes and
  host-firewall application, performance measurements, public demo deployment,
  backup restore and the 60-second video/social artwork have not been executed
  or produced. Playwright
  specs now exist, but E2E acceptance is NOT RUN (latest attempt failed) and
  there is no passing evidence.
* No formal penetration test, SBOM, dependency/image scan or external audit has
  been completed. Static schema/policy/secret/workflow checks exist and run in
  CI, but they are not a full supply-chain scan.

These gaps are part of the security posture, not exceptions to it.

## Out of scope / trusted premises

Host OS and Docker daemon compromise, malicious administrators, physical access,
compromised browsers/extensions, and vulnerabilities in third-party services
(DeepSeek, n8n, Qdrant, PostgreSQL, base images) are handled by their own
processes. The local user is trusted; multi-tenant isolation is not a goal.
Container isolation is not host security. No claim of anonymity, differential
privacy, GDPR certification, physical air-gap or bank-grade security is made.

## Disclosure policy

We prefer coordinated disclosure: report privately, allow time for a fix and a
release note, and do not publish real personal data. This project does not
operate a bug-bounty program. When a fix is issued, affected versions and any
workaround will be noted in [CHANGELOG.md](CHANGELOG.md).
