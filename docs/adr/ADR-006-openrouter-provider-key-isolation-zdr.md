# ADR-006: OpenRouter provider, key isolation and ZDR routing

- **Status:** Accepted for `v1.0.0-rc.2` (remediation baseline; date 2026-12-23).
  rc.3 update: three live repeats pass AC-09, but OpenRouter account/ZDR
  verification is **FAIL/BLOCKED** (management key absent; observed flags not
  ZDR-only). **rc.4 update:** the app request config passes, but the target
  inference key's effective `zdr_required` is **false for all groups** (observed
  noncompliance); paid-model training is disabled. Effective ZDR-only is
  **BLOCKED (PV-1301)** pending the owner's dedicated project-key Guardrail
  Policy in the existing Default Workspace (not a workspace-wide default; global
  account privacy unchanged), key-exclusivity confirmation and sanitized
  attestation. No ZDR-only or account-wide claim is made. rc.4 completed the
  Arm E matrix at 3/3 repeats; see ADR-007. The project-key scope is recorded
  in ADR-011.
- **Decision owner:** Project maintainer
- **Related requirements:** `FR-12`, `FR-13`, `FR-19`, `FR-21`, `SEC-01`,
  `SEC-04`, `SEC-05`, `SEC-08`, `SEC-09`, `NFR-01`, `T05`, `T12`, `T13`,
  `AC-09`, `AC-10`

## Context

rc.1's only live adapter was DeepSeek direct, which was not exercised live. The
specification requires an auditable hybrid path with explicit typed disclosure,
fail-closed gateway checks and the ability to use a cloud provider without
giving the ledger/API process the provider key. OpenRouter offers an
OpenAI-compatible endpoint plus provider routing and privacy controls, but its
request-level `zdr` flag follows the account/guardrail privacy setting. The
account must therefore be configured ZDR-only with Safety Retention excluded; an
application cannot verify or change that account setting.

## Decision

1. **Provider-independent adapter with explicit defaults.** `MockProvider` stays
   the default and test provider. The hybrid profile defaults to `openrouter`
   (policy destination `openrouter`, endpoint `openrouter.ai/api/v1/...`);
   `deepseek` direct remains selectable. Live calls require both
   `live_cloud_enabled=true` and a provider key; otherwise the effective provider
   is the labelled mock/replay provider.
2. **Explicit allowlists and strict routing.** The gateway validates the runtime
   model allowlist, the provider allowlist and provider slugs; the reference
   configuration uses `openai/gpt-4.1-mini` / `openai/gpt-4.1-nano` and `azure`.
   Requests carry `provider: {only: [...], allow_fallbacks: false,
   require_parameters: true, zdr: true, data_collection: "deny"}`, with no
   `models` fallback list, no auto-routing and no tools. Unknown models,
   unknown providers and Safety Retention providers fail closed before egress.
3. **Native strict structured outputs.** Where supported, requests use
   `response_format` with a strict JSON-schema projection of the cloud-proposal
   contract; the response is still validated locally by `validate_proposal`
   against the full schema. DeepSeek keeps `json_object`.
4. **Key isolation.** `OPENROUTER_API_KEY` is injected only into
   `privacy-gateway`. The API/advisor process can select the destination and
   report provider labels but never receives the key. The gateway fails closed
   before egress when the key or configuration is missing/invalid.
5. **ZDR caveat and account guardrail.** The runtime cannot make a non-ZDR
   OpenRouter account ZDR. The operator must set the account/guardrail to
   **ZDR only** with Safety Retention excluded; `zdr=true` in the request
   follows that setting, and the runtime provider allowlist is the fail-closed
   backstop. Prompt logging defaults false; Safety Retention must remain false.
   **rc.4 scope note:** the owner chose a dedicated PrivateVault CFO project-key
   Guardrail Policy in the existing Default Workspace; global account privacy
   settings are unchanged. See ADR-011.
6. **Privacy-preserving audit.** Gateway decisions and hash-chained audit events
   record the actual provider/model (for example Azure / `openai/gpt-4.1-mini`),
   model configuration, usage, cost, latency and request/response digests.
   Headers are redacted in captures. No raw provider body is placed in logs.
7. **Benchmark isolation.** The live A–F benchmark is separate evidence. Arms
   A–C are intentionally benchmark-only and send synthetic contexts directly to
   the allowlisted endpoint; arm D uses the production compiler; arm E uses
   loopback Ollama; arm F is deterministic. Mock/replay results are never
   relabelled as live.

## Consequences

Positive:

* The production path needs no key in the API/ledger process and fails closed on
  misconfiguration.
* Provider/model routing, privacy flags and audit details are explicit and
  testable; DeepSeek direct is not lost.
* A live six-intent smoke and live 120-task benchmark now exist, with AC-09
  PASS and synthetic leakage accounting.

Negative / accepted:

* The OpenRouter account is an external trust dependency; ZDR/Safety Retention
  is an operator-enforced account setting that the application cannot
  independently verify.
* The live benchmark's arms A–C bypass the production gateway by design; their
  leakage figures are benchmark-only and are not a production-privacy claim.
* Arm E (real local LLM) was blocked at rc.2; AC-10 was then open. rc.4 completed
  Arm E at 3/3 repeats (see ADR-007). DeepSeek direct was not called live.
* Provider pricing/terms and a pre-release key rotation remain operator tasks.
* The host firewall is not applied; active egress passes but AC-05 is still
  partial.
* rc.4: the target inference key's effective `zdr_required` is false for all
  groups; effective ZDR-only remains BLOCKED (PV-1301) pending the dedicated
  project-key guardrail and owner attestation.

## Alternatives considered

| Alternative | Why not chosen |
| --- | --- |
| Put the provider key in the API process | Would let the ledger/API side reach the provider directly and weaken the gateway boundary; key isolation is a release requirement. |
| Default to live cloud when a key exists | Contradicts local-first, explicit opt-in and fail-closed defaults. |
| Rely only on OpenRouter account ZDR settings | Account settings can drift; the gateway still enforces allowlists/flags and fails closed. |
| Allow model/provider fallback | A fallback could route around the allowed provider/ZDR configuration; no fallback is sent. |
| Replace DeepSeek direct | DeepSeek remains a selectable, separately configurable destination. |
| Treat benchmark arms A–C as production policies | They are intentionally non-production and leak synthetic canaries; only D uses the production compiler. |

## Implementation files

- `pvcfo/gateway/provider.py`, `pvcfo/gateway/service.py`,
  `pvcfo/gateway/validation.py`, `pvcfo/config.py`
- `docker-compose.hybrid.yml`, `.env.example`
- `policies/strict_hybrid.yaml`, `policies/controlled_hybrid.yaml`
- `tests/unit/test_gateway_openrouter.py`, `tests/unit/test_gateway.py`,
  `tests/unit/test_gateway_provider.py`
- `scripts/live_smoke.py`, `scripts/run_live_benchmark.py`,
  `pvcfo/benchmark/live.py`

## Verification

- `evidence/v1.0.0-rc.2/live-smoke/`: 6/6 intents `RESPONSE_VALIDATED`,
  provider cost $0.02168; production 5-distinct-DTO/24h budget unchanged.
- `evidence/v1.0.0-rc.2/benchmark-live/`: A–D/F 120/120, E 0/120 blocked;
  AC-09 PASS (D 1.0 vs A 0.9896, ratio 1.0105); AC-10 BLOCKED; spend $1.400420
  of $5.00.
- ST-09 active egress 107/107; host firewall not applied.
- See [../benchmark-live.md](../benchmark-live.md),
  [../privacy-gateway.md](../privacy-gateway.md) and
  [../known-limitations.md](../known-limitations.md).
