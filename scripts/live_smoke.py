#!/usr/bin/env python3
"""Live six-intent smoke for the OpenRouter privacy-gateway path.

Run this only after the Lead has deployed the stack, seeded synthetic profile
P10, and wired the OpenRouter key into the privacy gateway.  The script uses
the ordinary API login, preview, consent and run flow in ``strict_hybrid``
mode, then reads the gateway decision for provider/usage/cost audit evidence.
It never prints credentials and enforces configurable call and cost caps.

Examples::

    python scripts/live_smoke.py --plan
    PVC_FO_UI_PASSWORD=... python scripts/live_smoke.py --api-url http://127.0.0.1:8000
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pvcfo  # noqa: E402

INTENTS = (
    "spending_summary",
    "recurring_payments",
    "liquidity_forecast",
    "goal_feasibility",
    "fx_exposure",
    "portfolio_scenario",
)
MODE = "strict_hybrid"
PROFILE = "P10"
DEFAULT_API_URL = "http://127.0.0.1:8000"
DEFAULT_GATEWAY_URL = "http://127.0.0.1:8002"
REDACTED = "***REDACTED***"


class SmokeError(RuntimeError):
    """A safe, secret-free smoke failure."""


class CallBudget:
    def __init__(self, max_calls: int) -> None:
        self.max_calls = max(1, int(max_calls))
        self.calls = 0

    def consume(self) -> None:
        if self.calls >= self.max_calls:
            raise SmokeError(f"call budget exceeded ({self.max_calls} calls)")
        self.calls += 1


class CostBudget:
    def __init__(self, max_cost_usd: float, estimated_per_intent: float) -> None:
        self.max_cost_usd = max(0.0, float(max_cost_usd))
        self.estimated_per_intent = max(0.0, float(estimated_per_intent))
        self.actual_cost_usd = 0.0
        self.estimated_cost_usd = 0.0

    def commit_estimate(self) -> None:
        self.estimated_cost_usd += self.estimated_per_intent
        if self.estimated_cost_usd > self.max_cost_usd + 1e-12:
            raise SmokeError(
                f"estimated cost budget exceeded ({self.max_cost_usd:.4f} USD)"
            )

    def commit_actual(self, cost_usd: float | None) -> float:
        actual = self.estimated_per_intent if cost_usd is None else max(0.0, float(cost_usd))
        self.actual_cost_usd += actual
        if self.actual_cost_usd > self.max_cost_usd + 1e-12:
            raise SmokeError(f"actual cost budget exceeded ({self.max_cost_usd:.4f} USD)")
        return actual


def _secret_values() -> list[str]:
    names = (
        "PVC_FO_UI_PASSWORD",
        "E2E_PASSWORD",
        "PVC_FO_API_TOKEN",
        "PVC_FO_GATEWAY_SERVICE_TOKEN",
        "PVC_FO_CONSENT_SECRET",
        "PVC_FO_SESSION_SECRET",
        "PVC_FO_MASKING_SALT",
        "OPENROUTER_API_KEY",
        "DEEPSEEK_API_KEY",
        "N8N_ENCRYPTION_KEY",
        "N8N_API_KEY",
    )
    values = [os.environ.get(name, "") for name in names]
    return [value for value in values if value]


def _redact_text(text: str, secrets: list[str]) -> str:
    for secret in secrets:
        if secret:
            text = text.replace(secret, REDACTED)
    return text


def _redacted_headers(headers: Any) -> dict[str, str]:
    if not isinstance(headers, dict):
        return {}
    result: dict[str, str] = {}
    for key, value in headers.items():
        name = str(key)
        if name.lower() in {"authorization", "x-api-key", "api-key", "cookie"}:
            result[name] = REDACTED
        elif isinstance(value, (str, int, float)):
            result[name] = str(value)
    return result


def _capture_sample(
    detail: dict[str, Any],
    secrets: list[str],
) -> dict[str, Any]:
    capture = detail.get("capture") if isinstance(detail.get("capture"), dict) else {}
    sample: dict[str, Any] = {
        "available": bool(capture.get("available", True)),
        "reason": capture.get("reason"),
        "method": capture.get("method"),
        "url": capture.get("url"),
        "body_sha256": capture.get("body_sha256"),
        "capture_digest": capture.get("capture_digest"),
        "headers": _redacted_headers(capture.get("headers")),
    }
    body_raw = capture.get("body_raw")
    if isinstance(body_raw, str) and body_raw:
        redacted_body = _redact_text(body_raw, secrets)
        # Keep only a short preview and never include truncated credential-like
        # tokens; the capture itself is already authorization-redacted.
        redacted_body = re.sub(
            r"(?i)(bearer\s+)(sk-[A-Za-z0-9._-]+|[A-Za-z0-9._-]{12,})",
            r"\1" + REDACTED,
            redacted_body,
        )
        sample["body_preview"] = redacted_body[:600]
    return sample


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--api-url", default=os.environ.get("PVC_FO_API_URL", DEFAULT_API_URL))
    parser.add_argument(
        "--gateway-url", default=os.environ.get("PVC_FO_GATEWAY_URL", DEFAULT_GATEWAY_URL)
    )
    parser.add_argument("--username", default=os.environ.get("PVC_FO_UI_USERNAME", "admin"))
    parser.add_argument(
        "--password",
        default=os.environ.get("PVC_FO_UI_PASSWORD") or os.environ.get("E2E_PASSWORD", ""),
    )
    parser.add_argument("--release", default=f"v{pvcfo.__version__}")
    parser.add_argument("--profile", default=PROFILE, help="synthetic profile expected in the workspace")
    parser.add_argument("--mode", default=MODE, choices=("strict_hybrid", "controlled_hybrid"))
    parser.add_argument("--intent", action="append", choices=INTENTS, dest="intents")
    parser.add_argument(
        "--expected-provider",
        default="openrouter",
        help="required gateway provider (default openrouter; empty disables the check)",
    )
    parser.add_argument("--max-calls", type=int, default=20)
    parser.add_argument("--max-cost-usd", type=float, default=1.0)
    parser.add_argument("--estimated-cost-per-intent", type=float, default=0.02)
    parser.add_argument("--timeout-seconds", type=float, default=90.0)
    parser.add_argument("--evidence-out", default="")
    parser.add_argument("--plan", "--dry-run", action="store_true", dest="plan")
    return parser.parse_args(argv)


def _planned_intents(args: argparse.Namespace) -> list[str]:
    return list(args.intents) if args.intents else list(INTENTS)


def _plan(args: argparse.Namespace) -> dict[str, Any]:
    intents = _planned_intents(args)
    calls = 1 + len(intents) * 3  # login + preview/run/decision for each intent
    return {
        "dry_run": True,
        "api_url": args.api_url,
        "gateway_url": args.gateway_url,
        "release": args.release,
        "profile": args.profile,
        "mode": args.mode,
        "expected_provider": args.expected_provider,
        "intents": intents,
        "sequence": [
            f"POST {args.api_url}/v1/auth/login",
            *[
                step
                for intent in intents
                for step in (
                    f"POST {args.api_url}/v1/advice/preview ({intent}, consent)",
                    f"POST {args.api_url}/v1/advice/runs ({intent}, token)",
                    f"GET {args.api_url}/v1/privacy/decisions/{{run_id}} ({intent})",
                )
            ],
        ],
        "planned_calls": calls,
        "max_calls": args.max_calls,
        "estimated_cost_usd": round(len(intents) * args.estimated_cost_per_intent, 6),
        "max_cost_usd": args.max_cost_usd,
        "estimated_cost_per_intent_usd": args.estimated_cost_per_intent,
        "requires": [
            "synthetic profile P10 seeded in the API workspace",
            "HYBRID_ENABLED=true and cloud provider openrouter as primary",
            "live cloud enabled with an OpenRouter key in the privacy-gateway only",
            "account/guardrail privacy setting ZDR only (Safety Retention excluded)",
        ],
    }


def _request(
    client: httpx.Client,
    budget: CallBudget,
    method: str,
    path: str,
    *,
    headers: dict[str, str] | None = None,
    json_body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    budget.consume()
    try:
        response = client.request(method, path, headers=headers, json=json_body)
    except httpx.HTTPError as exc:
        raise SmokeError(f"{method} {path} failed: {type(exc).__name__}") from exc
    if response.status_code >= 400:
        code = "unknown"
        try:
            payload = response.json()
            code = str((payload.get("error") or {}).get("code") or code)
        except Exception:  # noqa: BLE001 - never print raw response bodies
            pass
        raise SmokeError(f"{method} {path} returned HTTP {response.status_code} ({code})")
    try:
        payload = response.json()
    except ValueError as exc:
        raise SmokeError(f"{method} {path} did not return JSON") from exc
    if not isinstance(payload, dict):
        raise SmokeError(f"{method} {path} returned an unexpected body")
    return payload


def _decision_metrics(
    run: dict[str, Any],
    detail: dict[str, Any],
) -> dict[str, Any]:
    decision = detail.get("decision") if isinstance(detail.get("decision"), dict) else {}
    audit = decision.get("provider_audit")
    if not isinstance(audit, dict):
        audit = {}
    gateway = run.get("gateway") if isinstance(run.get("gateway"), dict) else {}
    usage = audit.get("usage") if isinstance(audit.get("usage"), dict) else {}
    cost = audit.get("cost") if isinstance(audit.get("cost"), dict) else {}
    return {
        "decision_state": decision.get("state") or gateway.get("state"),
        "status": run.get("status"),
        "provider": run.get("provider") or decision.get("provider"),
        "model": run.get("model_id") or decision.get("model_id"),
        "actual_provider": audit.get("actual_provider") or decision.get("actual_provider"),
        "actual_model": audit.get("actual_model") or decision.get("actual_model"),
        "usage": usage,
        "latency_ms": decision.get("latency_ms", gateway.get("latency_ms")),
        "cost": cost,
        "actual_cost_usd": cost.get("total_usd") if isinstance(cost, dict) else None,
        "dto_digest": decision.get("dto_digest"),
        "response_digest": decision.get("response_digest"),
        "capture_digest": decision.get("capture_digest"),
        "request_body_sha256": audit.get("request_body_sha256"),
        "model_config": audit.get("model_config"),
        "decision_id": decision.get("decision_id"),
        "run_id": run.get("id"),
    }


def _write_evidence(path: str, evidence: dict[str, Any]) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(evidence, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return target


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    intents = _planned_intents(args)
    if args.plan:
        print(json.dumps(_plan(args), indent=2, sort_keys=True))
        return 0
    if not args.password:
        print(
            "Missing password: set --password or PVC_FO_UI_PASSWORD/E2E_PASSWORD",
            file=sys.stderr,
        )
        return 2

    planned_calls = 1 + len(intents) * 3
    if planned_calls > args.max_calls:
        print(
            f"Plan needs {planned_calls} calls but --max-calls is {args.max_calls}",
            file=sys.stderr,
        )
        return 2
    if len(intents) * args.estimated_cost_per_intent > args.max_cost_usd + 1e-12:
        print("Estimated cost exceeds --max-cost-usd", file=sys.stderr)
        return 2

    timestamp = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    evidence_out = args.evidence_out or (
        f"evidence/live_smoke_{timestamp.replace(':', '').replace('-', '')}.json"
    )
    evidence: dict[str, Any] = {
        "schema_version": "1.0",
        "timestamp": timestamp,
        "release": args.release,
        "api_url": args.api_url,
        "gateway_url": args.gateway_url,
        "profile": args.profile,
        "mode": args.mode,
        "provider": None,
        "model": None,
        "expected_provider": args.expected_provider,
        "limits": {
            "max_calls": args.max_calls,
            "max_cost_usd": args.max_cost_usd,
            "estimated_cost_per_intent_usd": args.estimated_cost_per_intent,
        },
        "planned_calls": planned_calls,
        "calls": 0,
        "estimated_cost_usd": 0.0,
        "actual_cost_usd": 0.0,
        "intents": [],
        "failures": [],
        "ok": False,
    }
    call_budget = CallBudget(args.max_calls)
    cost_budget = CostBudget(args.max_cost_usd, args.estimated_cost_per_intent)
    secrets = _secret_values()
    if args.password:
        secrets.append(args.password)
    exit_code = 0
    try:
        with httpx.Client(
            base_url=args.api_url.rstrip("/"), timeout=args.timeout_seconds, follow_redirects=False
        ) as client:
            session = _request(
                client,
                call_budget,
                "POST",
                "/v1/auth/login",
                json_body={"username": args.username, "password": args.password},
            )
            csrf = session.get("csrf_token")
            if not isinstance(csrf, str) or not csrf:
                raise SmokeError("Login response did not include a CSRF token")
            csrf_headers = {"X-CSRF-Token": csrf}
            for intent in intents:
                cost_budget.commit_estimate()
                record: dict[str, Any] = {"intent": intent}
                evidence["intents"].append(record)
                try:
                    preview = _request(
                        client,
                        call_budget,
                        "POST",
                        "/v1/advice/preview",
                        headers=csrf_headers,
                        json_body={
                            "intent": intent,
                            "params": {},
                            "mode": args.mode,
                            "grant_consent": True,
                        },
                    )
                    consent = preview.get("consent")
                    consent_token = consent.get("token") if isinstance(consent, dict) else None
                    preview_id = preview.get("preview_id")
                    if (
                        preview.get("local_only_required")
                        or not isinstance(consent_token, str)
                        or not consent_token
                        or not isinstance(preview_id, str)
                        or not preview_id
                    ):
                        raise SmokeError("Preview did not grant a hybrid consent token")
                    secrets.append(str(consent_token))
                    run = _request(
                        client,
                        call_budget,
                        "POST",
                        "/v1/advice/runs",
                        headers=csrf_headers,
                        json_body={
                            "intent": intent,
                            "params": {},
                            "mode": args.mode,
                            "preview_id": preview_id,
                            "consent_token": consent_token,
                        },
                    )
                    run_id = run.get("id")
                    if not isinstance(run_id, str) or not run_id:
                        raise SmokeError("Run response did not include a run id")
                    detail = _request(
                        client,
                        call_budget,
                        "GET",
                        f"/v1/privacy/decisions/{run_id}",
                    )
                    metrics = _decision_metrics(run, detail)
                    actual = cost_budget.commit_actual(metrics.get("actual_cost_usd"))
                    record.update(
                        {
                            **metrics,
                            "actual_cost_usd": actual,
                            "estimated_cost_usd": cost_budget.estimated_per_intent,
                            "feature_digest": run.get("feature_digest"),
                            "snapshot_digest": run.get("snapshot_digest"),
                            "gateway_reasons": (run.get("gateway") or {}).get("reasons"),
                            "sample": _capture_sample(detail, secrets),
                        }
                    )
                    evidence["provider"] = record.get("provider")
                    evidence["model"] = record.get("model")
                    if (
                        args.expected_provider
                        and str(record.get("provider") or "") != args.expected_provider
                    ):
                        raise SmokeError(
                            f"provider was {record.get('provider')!r}, expected "
                            f"{args.expected_provider!r}"
                        )
                    if (
                        record.get("decision_state") != "RESPONSE_VALIDATED"
                        or record.get("status") != "completed"
                    ):
                        raise SmokeError(
                            "intent did not complete as RESPONSE_VALIDATED/completed"
                        )
                    print(f"{intent}: {record.get('decision_state')}/{record.get('status')}")
                except SmokeError as exc:
                    record["error"] = str(exc)
                    record["decision_state"] = record.get("decision_state") or "FAILED"
                    record["status"] = record.get("status") or "failed"
                    evidence["failures"].append({"intent": intent, "error": str(exc)})
                    print(f"{intent}: FAILED ({exc})", file=sys.stderr)
                    exit_code = 1
                    # Stop at the first failure; consent tokens and budgets are
                    # intentionally not re-used after a failure.
                    break
        evidence["ok"] = exit_code == 0 and not evidence["failures"] and len(
            evidence["intents"]
        ) == len(intents)
    except SmokeError as exc:
        evidence["failures"].append({"intent": None, "error": str(exc)})
        evidence["ok"] = False
        exit_code = 1
        print(f"live smoke failed: {exc}", file=sys.stderr)
    except Exception as exc:  # noqa: BLE001 - never print a traceback/secret
        evidence["failures"].append({"intent": None, "error": type(exc).__name__})
        evidence["ok"] = False
        exit_code = 1
        print(f"live smoke failed: {type(exc).__name__}", file=sys.stderr)
    finally:
        evidence["calls"] = call_budget.calls
        evidence["estimated_cost_usd"] = round(cost_budget.estimated_cost_usd, 8)
        evidence["actual_cost_usd"] = round(cost_budget.actual_cost_usd, 8)
        target = _write_evidence(evidence_out, evidence)
        print(f"evidence: {target}")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
