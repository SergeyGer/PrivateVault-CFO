#!/usr/bin/env python3
"""End-to-end smoke test for the two PrivateVault CFO n8n webhooks.

Run after the n8n workflows have been bootstrapped (``make n8n-bootstrap``)
and the API stack is up::

    .venv/bin/python scripts/n8n_smoke.py

Calls:
    POST {n8n}/webhook/pvcfo/import   (workflow A, tiny synthetic CSV)
    POST {n8n}/webhook/pvcfo/advice   (workflow C, local-only advisory)

The import defaults to ``auto_commit: false`` so the smoke never posts to the
ledger; it is expected to finish in a review/terminal state.  If the API is not
reachable the script exits with a clear message instead of a stack trace.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

DEFAULT_N8N_URL = "http://127.0.0.1:5678"
DEFAULT_API_URL = "http://127.0.0.1:8000"
IMPORT_TERMINAL = {"COMMITTED", "REVIEW_REQUIRED", "REJECTED", "FAILED", "INDEX_PENDING", "INDEXED"}
IMPORT_RESPONSE_KEYS = {
    "job_id",
    "status",
    "document_id",
    "review_reasons",
    "committed_transactions",
    "http_status",
}
ADVICE_RESPONSE_KEYS = {"run_id", "status", "degraded", "mode", "answer", "audit_url", "http_status"}

SMOKE_CSV = (
    "booking_date,value_date,counterparty,description,reference,amount,currency,"
    "opening_balance,closing_balance\n"
    "2026-01-05,2026-01-05,Rheinmarkt,Smoke test debit,SMOKE-0001,-12.34,EUR,1000.00,987.66\n"
)
SMOKE_MAPPING = {
    "delimiter": ",",
    "locale": "en",
    "date_format": "%Y-%m-%d",
    "columns": {
        "booking_date": "booking_date",
        "value_date": "value_date",
        "counterparty": "counterparty",
        "description": "description",
        "reference": "reference",
        "amount": "amount",
        "currency": "currency",
        "opening_balance": "opening_balance",
        "closing_balance": "closing_balance",
    },
    "account_kind": "asset",
}


class SmokeError(RuntimeError):
    pass


@dataclass
class HttpResult:
    status: int
    body: bytes
    headers: object

    def json(self) -> object:
        try:
            return json.loads(self.body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SmokeError(
                f"expected JSON response, got HTTP {self.status}: {self.body[:300]!r}"
            ) from exc


def request(
    method: str,
    url: str,
    *,
    payload: object | None = None,
    timeout: float = 30.0,
    unreachable_message: str,
) -> HttpResult:
    data = None
    headers = {"Accept": "application/json", "User-Agent": "pvcfo-n8n-smoke/1.0"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return HttpResult(response.status, response.read(), response.headers)
    except urllib.error.HTTPError as exc:
        return HttpResult(exc.code, exc.read(), exc.headers)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise SmokeError(f"{unreachable_message} ({url}: {reason})") from exc


def check_api(api_url: str) -> None:
    url = api_url.rstrip("/") + "/health/live"
    result = request(
        "GET",
        url,
        timeout=5.0,
        unreachable_message=(
            "PrivateVault CFO API is not reachable. Start the API stack and retry: "
            "`docker compose up -d postgres qdrant api` (or `make dev-api` locally)."
        ),
    )
    if result.status != 200:
        raise SmokeError(
            f"PrivateVault CFO API at {api_url} is not healthy (GET /health/live -> HTTP {result.status}). "
            "Wait for the stack to finish starting and retry."
        )


def check_n8n(n8n_url: str) -> None:
    result = request(
        "GET",
        n8n_url.rstrip("/") + "/healthz",
        timeout=5.0,
        unreachable_message=(
            "n8n is not reachable. Start it with `docker compose up -d n8n` and run "
            "`make n8n-bootstrap` first."
        ),
    )
    if result.status != 200:
        raise SmokeError(f"n8n at {n8n_url} is not healthy (GET /healthz -> HTTP {result.status})")


def _check_import_response(payload: object) -> dict:
    if not isinstance(payload, dict):
        raise SmokeError(f"workflow A returned a non-object payload: {payload!r}")
    if "error" in payload and payload.get("job_id") is None:
        raise SmokeError(f"workflow A returned an error: {payload.get('error')}")
    missing = IMPORT_RESPONSE_KEYS - set(payload)
    if missing:
        raise SmokeError(f"workflow A response is missing keys: {sorted(missing)}")
    if not payload.get("job_id"):
        raise SmokeError(f"workflow A response has no job_id: {payload}")
    if payload.get("status") not in IMPORT_TERMINAL:
        raise SmokeError(
            f"workflow A ended with non-terminal status {payload.get('status')!r} "
            f"(http_status={payload.get('http_status')})"
        )
    if not isinstance(payload.get("committed_transactions"), list):
        raise SmokeError("workflow A committed_transactions is not a list")
    if not isinstance(payload.get("review_reasons"), list):
        raise SmokeError("workflow A review_reasons is not a list")
    return payload


def _check_advice_response(payload: object) -> dict:
    if not isinstance(payload, dict):
        raise SmokeError(f"workflow C returned a non-object payload: {payload!r}")
    if "error" in payload and payload.get("run_id") is None:
        raise SmokeError(f"workflow C returned an error: {payload.get('error')}")
    missing = ADVICE_RESPONSE_KEYS - set(payload)
    if missing:
        raise SmokeError(f"workflow C response is missing keys: {sorted(missing)}")
    if not payload.get("run_id"):
        raise SmokeError(f"workflow C response has no run_id: {payload}")
    if payload.get("mode") != "local_only":
        raise SmokeError(f"workflow C local-only smoke returned mode {payload.get('mode')!r}")
    if payload.get("status") not in {"completed", "completed_local"}:
        raise SmokeError(
            f"workflow C local-only run ended with status {payload.get('status')!r}: {payload}"
        )
    if payload.get("answer") is None:
        raise SmokeError("workflow C local-only run returned no answer")
    if not payload.get("audit_url"):
        raise SmokeError("workflow C response has no audit_url")
    return payload


def smoke_import(
    n8n_url: str,
    *,
    filename: str,
    content_base64: str,
    kind: str,
    mapping: object | None,
    auto_commit: bool,
    account_id: str | None,
    timeout: float,
) -> dict:
    body: dict = {
        "filename": filename,
        "content_base64": content_base64,
        "kind": kind,
        "mapping": mapping,
        "auto_commit": auto_commit,
    }
    if account_id:
        body["account_id"] = account_id
    result = request(
        "POST",
        n8n_url.rstrip("/") + "/webhook/pvcfo/import",
        payload=body,
        timeout=timeout,
        unreachable_message="n8n is not reachable",
    )
    if result.status == 404:
        raise SmokeError(
            "workflow A webhook is not active (HTTP 404). Run `docker compose up -d n8n` and "
            "`make n8n-bootstrap`, then retry."
        )
    payload = result.json()
    return _check_import_response(payload)


def smoke_advice(n8n_url: str, *, intent: str, question: str | None, timeout: float) -> dict:
    body: dict = {"intent": intent, "mode": "local_only", "params": {}}
    if question:
        body["question"] = question
    result = request(
        "POST",
        n8n_url.rstrip("/") + "/webhook/pvcfo/advice",
        payload=body,
        timeout=timeout,
        unreachable_message="n8n is not reachable",
    )
    if result.status == 404:
        raise SmokeError(
            "workflow C webhook is not active (HTTP 404). Run `docker compose up -d n8n` and "
            "`make n8n-bootstrap`, then retry."
        )
    payload = result.json()
    return _check_advice_response(payload)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--n8n-url", default=os.environ.get("N8N_BASE_URL", DEFAULT_N8N_URL))
    parser.add_argument("--api-url", default=os.environ.get("PVC_FO_SMOKE_API_URL", DEFAULT_API_URL))
    parser.add_argument("--intent", default="spending_summary")
    parser.add_argument("--question", default="Smoke test: summarize recent spending locally.")
    parser.add_argument("--import-file", help="optional file to submit instead of the built-in CSV")
    parser.add_argument("--kind", default="csv", choices=("statement", "csv", "receipt"))
    parser.add_argument("--account-id", default=None)
    parser.add_argument("--auto-commit", action="store_true")
    parser.add_argument("--skip-import", action="store_true")
    parser.add_argument("--skip-advice", action="store_true")
    parser.add_argument("--import-timeout", type=float, default=150.0, help="seconds to wait for workflow A")
    parser.add_argument("--advice-timeout", type=float, default=60.0, help="seconds to wait for workflow C")
    args = parser.parse_args(argv)

    failures: list[str] = []
    try:
        check_api(args.api_url)
        check_n8n(args.n8n_url)
        print(f"OK  API reachable at {args.api_url}; n8n reachable at {args.n8n_url}")
    except SmokeError as exc:
        print(f"FAIL {exc}", file=sys.stderr)
        return 2

    if not args.skip_import:
        try:
            if args.import_file:
                content = Path(args.import_file).read_bytes()
                filename = os.path.basename(args.import_file)
            else:
                content = SMOKE_CSV.encode("utf-8")
                filename = "pvcfo_smoke_import.csv"
            payload = smoke_import(
                args.n8n_url,
                filename=filename,
                content_base64=base64.b64encode(content).decode("ascii"),
                kind=args.kind,
                mapping=SMOKE_MAPPING if args.kind == "csv" else None,
                auto_commit=args.auto_commit,
                account_id=args.account_id,
                timeout=args.import_timeout,
            )
            print(
                "PASS workflow A import: job_id={job_id} status={status} document_id={doc} "
                "committed={committed} http_status={http}".format(
                    job_id=payload.get("job_id"),
                    status=payload.get("status"),
                    doc=payload.get("document_id"),
                    committed=len(payload.get("committed_transactions") or []),
                    http=payload.get("http_status"),
                )
            )
        except SmokeError as exc:
            failures.append(f"workflow A: {exc}")
            print(f"FAIL workflow A: {exc}", file=sys.stderr)

    if not args.skip_advice:
        try:
            payload = smoke_advice(
                args.n8n_url, intent=args.intent, question=args.question, timeout=args.advice_timeout
            )
            print(
                "PASS workflow C advice: run_id={run_id} status={status} mode={mode} "
                "degraded={degraded} http_status={http}".format(
                    run_id=payload.get("run_id"),
                    status=payload.get("status"),
                    mode=payload.get("mode"),
                    degraded=payload.get("degraded"),
                    http=payload.get("http_status"),
                )
            )
        except SmokeError as exc:
            failures.append(f"workflow C: {exc}")
            print(f"FAIL workflow C: {exc}", file=sys.stderr)

    if failures:
        print(f"smoke FAILED ({len(failures)} failure(s))", file=sys.stderr)
        return 1
    print("smoke passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
