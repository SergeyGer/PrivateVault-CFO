# ADR-002: Separate compiler and gateway, local-only default, explicit hybrid consent

- **Status:** Accepted for `v1.0.0-rc.1` (implementation baseline; date 2026-12-22)
- **Decision owner:** Project maintainer
- **Related requirements:** `SEC-01`–`SEC-05`, `SEC-09`, `FR-12`, `NFR-01`,
  `POL-01`–`POL-06`, `T09`, `T10`, `T15`

## Context

The product needs cloud reasoning without granting a model or a general HTTP
client access to private financial records. The specification explicitly
rejects a regex sanitizer inside n8n, free-text RAG summaries to cloud,
token replacement as the primary guarantee, and LLM-driven actions. It
requires a typed feature compiler and an independently testable gateway with
fail-closed validation, consent, destination and disclosure-budget checks.

## Decision

1. **Local only is the default.** `PVC_FO_MODE=local_only` and
   `PVC_FO_HYBRID_ENABLED=false` mean no DTO, no consent token and no provider
   call. Hybrid mode requires explicit configuration; within hybrid, Strict
   Hybrid is the default and Controlled Hybrid is opt-in per request.
2. **The compiler lives with the API.** `pvcfo.privacy.compiler` reads the
   local snapshot, computes allowlisted bands and constructs a fresh DTO. It
   never forwards a user question, document, merchant text, identifier or
   exact amount. Previews show the exact features, destination, purpose, policy
   digest and budget before consent.
3. **The gateway is a separate service.** `privacy-gateway` has a separate
   FastAPI app, a separate database metadata/engine (`gw_*` tables) and an
   image without OCR/PDF/vector tooling or ledger credentials. The API calls
   it over the internal Docker network with a service token plus a signed,
   short-lived consent token. The gateway revalidates schema, policy version
   and digest, purpose, consent, destination, request freshness, payload size
   and the disclosure budget before a provider call.
4. **Only the gateway has an egress path.** In the hybrid/test Compose
   overrides, the gateway reaches the allowlist-only `egress-proxy`; other
   backend containers remain on the internal network. The host nftables layer
   is optional operator hardening, not the primary control.
5. **The mock provider is the default.** A configured `deepseek` destination
   is effective only when `cloud_provider=deepseek`, `live_cloud_enabled=true`
   and an API key is present; otherwise the effective provider is the
   deterministic mock and the UI/audit label is `mock/replay`. Provider calls
   are fixed-template chat completions with no tools, no redirects, no
   user-controlled URLs or headers, and bounded retry/circuit behaviour.
6. **Denials never widen policy.** Schema, policy, consent, budget and
   destination failures stop before the provider call. Denied/degraded results
   fall back to local deterministic answers.

## Consequences

Positive:

* Private data and outbound features are processed in different trust
  domains; a compiler bug alone cannot make the gateway accept an undisclosed
  field, and a gateway compromise does not reveal the ledger database directly.
* Policy and schema files are versioned and digest-pinned; a changed policy
  fails closed rather than silently widening disclosure.
* Local-only deployments remain fully functional for ledger, forecasts,
  scenarios and advisory answers.

Negative / accepted:

* More moving parts: gateway DB, service token, consent secret, proxy and
  separate health checks.
* Users must preview and consent; the hybrid flow is intentionally more
  friction than a chat box.
* Feature-engineered answers are narrower than a general cloud assistant; this
  is the privacy/utility trade-off measured by the benchmark specification.
* In Compose, ledger and gateway databases share the PostgreSQL instance and
  user (separate databases only). The optional host firewall is not applied
  automatically; the operator must verify the network matrix (see the threat
  model, T09).
* No formal anonymity is provided; typed bands remain disclosive under
  repeated query (T11).

## Alternatives considered

| Alternative | Why not chosen |
| --- | --- |
| Sanitize raw prompts with regex in n8n | Spec-excluded; cannot guarantee construction of the exact allowed fields. |
| In-process gateway library | Easier to bypass accidentally; the spec requires an independently testable service with separate credentials. |
| Generic cloud agent with tools | Grants action capability and arbitrary egress; contradicts "AI proposes, code verifies". |
| Always-on hybrid | Violates local-first default; upgrades must be explicit. |
| Token replacement for outbound text | Does not bound inference or payload content; spec requires typed proposals, not text substitution. |

## Implementation files

- `pvcfo/privacy/compiler.py`, `pvcfo/privacy/policy.py`,
  `pvcfo/privacy/consent.py`, `pvcfo/privacy/gateway_client.py`
- `pvcfo/gateway/app.py`, `service.py`, `validation.py`, `provider.py`,
  `capture.py`, `store.py`
- `policies/strict_hybrid.yaml`, `policies/controlled_hybrid.yaml`,
  `policies/registry.yaml`, `schemas/*.json`
- `pvcfo/advisor/service.py` (preview/run orchestration)
- `pvcfo/config.py`
- `docker-compose.yml`, `docker-compose.hybrid.yml`, `docker-compose.test.yml`
- `infra/egress-proxy/proxy.py`, `infra/firewall/`

## Verification

Unit coverage exists for DTO construction, schema/policy/PII rejection,
consent, destination checks, budget concurrency, retries/circuit and provider
body construction: `tests/unit/test_privacy_compiler.py`, `test_gateway.py`,
`test_gateway_provider.py`, `test_policy.py`, `test_advisor_validator.py`.
The read-only ST-09 egress verifier passed against the live stack; active
direct-egress probes and host firewall were **not executed**. Live DeepSeek was
**not run**; provider tests are mock/unit only. See the residual register in
[../threat-model.md](../threat-model.md) and [../traceability.md](../traceability.md).
