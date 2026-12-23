# Live six-intent smoke — OpenRouter through the Financial Privacy Gateway

- **Status:** executed live; **6/6 intents** `RESPONSE_VALIDATED` / `completed`.
- **Release:** `v1.0.0-rc.2`; date 2026-12-23 (UTC).
- **Provider/model:** OpenRouter → `openai/gpt-4.1-mini`, provider allowlist `azure` (actual provider `Azure`), native structured outputs (`json_schema`), ZDR + `data_collection=deny`, `allow_fallbacks=false`, no model fallback.
- **Mode:** `strict_hybrid`; synthetic P10 workspace; no real PII.
- **Actual provider spend:** **$0.02168** (5 intents in run 1: $0.02133; `portfolio_scenario` rerun: $0.00035).
- **Secrets:** key injected only into `privacy-gateway`; never written to evidence/logs; capture Authorization redacted.

## Six-intent procedure and 5-DTO budget

The production `strict_hybrid` policy intentionally permits at most **5 distinct DTOs per workspace/purpose/24h**. The six required intents are six distinct DTOs, so a single unbroken pass cannot both exercise all six intents and keep the production budget at 5. We did not change the policy. Instead:

1. `scripts/live_smoke.py` ran `spending_summary`, `recurring_payments`, `liquidity_forecast`, `goal_feasibility`, `fx_exposure` through login → preview → consent → run → decision read. All five were `RESPONSE_VALIDATED`; the sixth attempt (`portfolio_scenario`) was correctly **DENIED** with `DISCLOSURE_BUDGET_EXCEEDED`. This denial itself re-confirms the 5-distinct budget at the live gateway.
2. The test gateway disclosure rows for `workspace=default`, `purpose=financial_advisory` were cleared (`gw_disclosure_uses`/`gw_disclosure_records`/`gw_disclosure_budgets` only; decisions/audit retained), and `portfolio_scenario` was rerun live. It completed `RESPONSE_VALIDATED`.
3. **Production policy remains 5 distinct DTOs/24h.** The budget control is independently verified by ST-11 (5 allowed, 6th denied, reuse recorded). This reset is a smoke-test procedure, not a production configuration.

The merged evidence is `smoke.json`; the two raw passes are `smoke_run1_five_intents.json` and `portfolio_scenario_rerun.json`.

## Audited fields per intent

Each intent record includes: `run_id`, `decision_id`, `decision_state`, `provider` (configured), `actual_provider`, `actual_model`, `model_config` (allowlists, provider routing flags, structured mode, prompt-logging/safety-retention flags), `usage` (prompt/completion/total tokens and reported cost), `cost` (source `usage.cost`), `latency_ms`, `model`, `request_body_sha256`, `response_digest`, `capture_digest`, `consent_id`, and the outcome. Captures remain in the gateway with a 24h TTL; the sample body is redacted.

## Reproduce

```bash
# with the hybrid stack up and PVC_FO_LIVE_CLOUD_ENABLED=true / provider=openrouter
set -a; source .env; set +a
.venv/bin/python scripts/live_smoke.py --api-url http://127.0.0.1:8000 \
  --gateway-url http://127.0.0.1:8002 --release v1.0.0-rc.2 \
  --expected-provider openrouter --max-calls 40 --max-cost-usd 1.0 \
  --evidence-out evidence/v1.0.0-rc.2/live-smoke/smoke.json
```

Expected: first five intents validated, sixth DENIED by budget; reset test gateway disclosure state and rerun the sixth with `--intent portfolio_scenario` (see procedure above). Never run this against a production workspace/database.

## Not claimed

- This is a **smoke** of the live path, not the A–F benchmark or an AC-09/AC-10 live result.
- OpenRouter account/guardrail must be set to **ZDR only** (Safety Retention excluded) for the request-level `zdr: true` flag to exclude Safety Retention endpoints; the application restricts providers to `azure` and fails closed on misconfiguration, but it cannot change account privacy settings. Confirm the account setting in the OpenRouter dashboard/guardrail before public use.
