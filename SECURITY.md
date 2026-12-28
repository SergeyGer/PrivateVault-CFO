# Security policy

PrivateVault CFO is a **local-first, synthetic-data reference implementation**
and control demonstrator. It is not a certified banking system, regulated
adviser, anonymity tool or independently audited service. The threat model,
explicit assumptions and residual risks are in
[docs/threat-model.md](docs/threat-model.md); current control evidence is in
[docs/traceability.md](docs/traceability.md) and
[docs/security-triage-v1.0.1.md](docs/security-triage-v1.0.1.md).

## Supported versions

| Version | Status |
| --- | --- |
| `v1.0.1` | Corrective release candidate (2026-12-28); tagged/published only after owner GO. Best-effort security fixes. |
| `v1.0.0` | Stable reference release (2026-12-25); preserved baseline evidence and tag. |
| `v1.0.0-rc.*` / older snapshots | Historical; not supported, tags preserved. |

There is no production SLA or long-term-support branch. No supported version
should be exposed to untrusted networks as a multi-user service. Local-only is
the default; live cloud is opt-in, synthetic-only in this repository, and
key-scoped.

## Reporting a vulnerability

**Use GitHub private vulnerability reporting** — verified enabled for this
repository: [Report a vulnerability privately](https://github.com/SergeyGer/PrivateVault-CFO/security/advisories/new).
Do **not** open a public issue containing exploit details, real financial
records, credentials or personal data. (If the private form is unavailable to
you, open a minimal public issue asking the maintainer for a private channel;
do not include the sensitive details.)

Please include: affected version/commit, component or file, configuration
profile (`local`/`hybrid`/`demo`/`test`), reproduction steps using **synthetic**
data, observed impact and any suggested fix. Never paste `.env`, API keys,
account/workspace identifiers or real statements. If you discover a leaked
secret, revoke/rotate it immediately; do not wait for a report response.

Reports are handled on a best-effort basis; no response-time commitment is
offered. Do not test against public demos in ways that degrade service, access
other visitors' sessions or introduce real personal data. There is no
bug-bounty program.

## Security-relevant design

* **Local-first:** the default Compose profile has no provider path; the public
  demo is forced `local_only`, `mock/replay`, demo-mode, with no OpenRouter key.
* **Hybrid requires explicit consent:** a signed, short-lived consent token is
  required for **every** hybrid request, whether via n8n or a direct API caller.
  The separate Financial Privacy Gateway validates consent, policy, DTO schema,
  destination, disclosure budget and risk independently of n8n.
* **Pre-egress denial vs post-egress fallback:** a denial before egress makes no
  provider call, sends no DTO and reserves no disclosure. Once approved, the
  gateway reserves budget before the call; the approved DTO may already be sent.
  A provider failure/invalid proposal (`DEGRADED_LOCAL` / `REJECTED_RESPONSE`)
  then falls back or rejects locally, with disclosure already counted and not
  undone. Local fallback is not a no-disclosure guarantee.
* **Untrusted model output:** deterministic local code computes balances,
  forecasts and scenarios; provider proposals are schema-checked and
  validated/recalculated locally. No model output can trigger a payment, trade,
  account change or tool call.
* **Least data:** the Privacy Compiler emits typed, coarse-grained, allowlisted
  features; raw statements, identifiers, merchant text and exact balances stay
  local. Qdrant stores masked chunks; the ledger database is authoritative.
* **Credentials and egress:** the OpenRouter key is injected only into the
  gateway; egress is restricted by an allowlist proxy. `n8n` holds no cloud
  credentials. `.env` and private keys are ignored and never committed.
* **Verification:** deterministic tests, negative controls, tamper-evident
  hash-chained API + gateway audit, redacted capture TTLs, and release evidence.
  Current open CodeQL/Dependabot/secret-scanning alerts: see
  [security triage](docs/security-triage-v1.0.1.md) (0/0/0 after the v1.0.1
  triage; historical tags/evidence retain their original state).

## OpenRouter scope (verified + owner-attested)

OpenRouter is disabled by default; when enabled it uses a dedicated project key,
approved Azure routes, a two-model allowlist and no fallbacks. Request-level
`zdr`, `data_collection=deny`, training-disabled, allowlist/key-match controls
are **API/gateway-verified**. Guardrail scope, Safety Retention/logging,
inheritance and key exclusivity are **owner-attested** (no Management Key was
used). The guarantee is **key-scoped only** — no account-wide ZDR, independent
audit or absolute-confidentiality claim is made. Historical evidence is dated
(rc.2/rc.3 live work; rc.4 local baseline); no live-provider calls were made for
v1.0.0 or the v1.0.1 candidate. A documented small usage residual remains
unresolved in the historical evidence.

## Secure deployment checklist

1. Clone a tagged/reviewed commit; `cp .env.example .env`; replace every
   `change_me_*` value for any non-demo use and keep `.env` out of Git.
2. For the isolated synthetic demo use the documented `make demo-up` →
   `make demo-seed` flow and the intentionally public demo login in
   [docs/demo.md](docs/demo.md); never reuse demo credentials. Never use real
   statements in the demo.
3. Keep local/hybrid ports bound to loopback. Do not expose the port-relay, n8n
   editor, Qdrant, masking-api or gateway to a LAN/internet without a reviewed
   reverse proxy, TLS, auth hardening and a new threat assessment.
4. Host disk/volume encryption and backups are outside the application. The
   owner-private v1.0.1 backup includes logical database dumps, the n8n volume,
   `.env` and media sources; restore verification is recorded in the owner
   report. Do not store real financial records in this demonstrator.
5. For hybrid deployments, review the egress-proxy allowlist and provider terms;
   run `infra/scripts/verify_egress_matrix.py --active` only under an approved
   test plan. The optional nftables template is **not applied**; pre-existing
   UFW allows SSH only. Container networking/egress allowlist is the primary
   control. Host firewall changes require explicit owner approval and rollback.
6. Keep live cloud disabled unless explicitly needed. The default provider is
   deterministic `mock/replay`; the gateway fails closed on misconfiguration.
7. Pin/scan container images and dependencies; n8n/Qdrant are tag-pinned (not
   digest-pinned) in the reference Compose. CI runs the seven required checks;
   CodeQL default setup, Dependabot alerts and secret scanning (with push
   protection) are enabled; no scanner is disabled and no path is excluded.
8. Read [docs/known-limitations.md](docs/known-limitations.md) before treating
   this build as suitable for real financial records.

## Current evidence and gaps

* **v1.0.1 triage (2026-12-28):** CodeQL open **8 → 0** (non-running rc.3 helper
  retired from current branch, original preserved in `v1.0.0-rc.3`; synthetic
  corpus writers #9–12 dismissed individually as false positives with data-flow
  justification); Dependabot **0**; secret scanning **0**, push protection
  enabled; private vulnerability reporting enabled. No real secret was found.
  See [security triage](docs/security-triage-v1.0.1.md).
* **v1.0.0 baseline controls:** ST-01–ST-16 16/16; active egress 107/107;
  redirect lab 16/16; isolated netns 8/8; secret scan 190 findings / 0 real or
  suspected; 12/12 AC and 5/5 mandatory gates (historical v1.0.0 evidence).
* **Performance/coverage:** NFR-02 latency targets are **NOT RUN** (no current
  measurement); NFR-03 branch coverage is **partial/not verified at ≥85%**.
  No old-release metrics are carried forward. See [testing](docs/testing.md) and
  the v1.0.1 owner report.
* **Not performed:** formal penetration test, independent audit, SBOM/full
  supply-chain scan, encrypted OS keychain replacement for `.env`/bootstrap
  secrets, host firewall application, account-wide ZDR verification, durable
  public demo hosting. n8n external task runner and OpenRouter evidence v2 hash
  commitments remain open roadmap decisions (Issue #18 / Roadmap).
* **Historical residuals:** git history and old tags/branches retain historical
  evidence with developer-local path strings, dead ephemeral tunnel URLs, one
  VPS hostname and the non-running rc.3 helper. Current `main` retires the helper
  and does not rely on ephemeral tunnels; history rewriting/old-release changes
  require a separate owner decision (see owner report). No real customer data,
  bank credentials, public IPs or secrets were found in the audit.
* **Video/YouTube:** link/title verified; YouTube playback/caption inspection was
  blocked by YouTube's bot check in this environment; downloadable SRT/WebVTT
  are verified and archived. The owner confirmed publication and retains the
  YouTube Studio caption check; it is not a release blocker and no caption PASS
  is claimed.

These gaps are part of the security posture, not exceptions to it. No claim of
anonymity, differential privacy, GDPR certification, air-gap, bank-grade
security or account-wide ZDR is made.

## Out of scope / trusted premises

Host OS and Docker daemon compromise, malicious administrators, physical access,
compromised browsers/extensions, and vulnerabilities in third-party services
(OpenRouter/Azure, n8n, Qdrant, PostgreSQL, base images) are handled by their own
processes. The local user/operator is trusted; multi-tenant isolation is not a
goal. Container isolation is not host security. Local administrators can read
local data, logs, audit metadata and backups; token/capture TTLs reduce but do
not eliminate local retention obligations.

## Disclosure policy

We prefer coordinated disclosure: report privately, allow time for a fix and a
release note, and do not publish real personal data. When a fix is issued,
affected versions and any workaround are noted in
[CHANGELOG.md](CHANGELOG.md) and the release notes.
