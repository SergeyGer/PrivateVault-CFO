#!/usr/bin/env python3
"""Independent rc.4 public demo HTTP checks (no Playwright/browser).

Runs the anonymous/authenticated/CSRF/demo-guard checks against the local
isolated demo or its ephemeral public quick-tunnel URL and writes a JSON record.
It never uploads real data, enables live cloud, or mutates workspace data.

Usage:
  RC4_BASE_URL=https://<ephemeral>.trycloudflare.com \
    python3 tests/e2e/rc4_public_checks.py
"""
from __future__ import annotations

import datetime as dt
import http.cookiejar
import json
import os
import pathlib
import sys
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[2]
BASE = (os.environ.get("RC4_BASE_URL") or os.environ.get("RC3_BASE_URL") or "http://127.0.0.1:28000").rstrip("/")
MODE = os.environ.get("RC4_MODE") or os.environ.get("RC3_MODE") or "local"
OUT = pathlib.Path(
    os.environ.get("RC4_HTTP_CHECKS_OUT")
    or (ROOT / ("evidence/v1.0.0-rc.4/public-demo/http-checks.json" if MODE == "public" else "evidence/v1.0.0-rc.4/public-demo/http-checks-local.json"))
)
HEADERS_OUT = pathlib.Path(os.environ.get("RC4_HEADERS_OUT") or (OUT.parent / ("public-response-headers.txt" if MODE == "public" else "local-response-headers.txt")))
USERNAME = os.environ.get("RC4_USERNAME") or "demo"
PASSWORD = os.environ.get("RC4_PASSWORD") or "synthetic-demo-2026"
CHECKED_AT = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def request(method: str, path: str, body=None, headers=None, opener=None):
    url = BASE + path
    data = None
    req_headers = dict(headers or {})
    if body is not None and not isinstance(body, (bytes, bytearray)):
        data = json.dumps(body).encode()
        req_headers.setdefault("Content-Type", "application/json")
    elif isinstance(body, (bytes, bytearray)):
        data = bytes(body)
    req = urllib.request.Request(url, data=data, method=method, headers=req_headers)
    op = opener or urllib.request.build_opener()
    try:
        resp = op.open(req, timeout=60)
        raw = resp.read()
        return resp.status, dict(resp.headers), raw
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers), exc.read()


def json_body(raw: bytes):
    try:
        return json.loads(raw.decode())
    except Exception:
        return None


def add_check(checks, name, method, path, status, raw, extra=None):
    entry = {"method": method, "name": name, "path": path, "status": status}
    body = json_body(raw)
    if isinstance(body, dict) and body.get("error"):
        entry["error_code"] = body.get("error_code") or (body.get("error") or {}).get("code")
    if body is not None and name.startswith("health"):
        entry["body"] = {k: body.get(k) for k in ("service", "status", "version", "time", "demo_mode", "mode", "provider") if k in body}
    if extra:
        entry.update(extra)
    checks.append(entry)


def main() -> int:
    checks = []
    root_status, root_headers, root_raw = request("GET", "/")
    HEADERS_OUT.parent.mkdir(parents=True, exist_ok=True)
    add_check(checks, "root_ui_html", "GET", "/", root_status, root_raw)
    HEADERS_OUT.write_text("".join(f"{k}: {v}\n" for k, v in root_headers.items()), encoding="utf-8")

    for name, path in (("health_live", "/health/live"), ("health_ready", "/health/ready")):
        status, _, raw = request("GET", path)
        add_check(checks, name, "GET", path, status, raw)

    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    for name, path in (("anonymous_overview", "/v1/overview"), ("anonymous_privacy_decisions", "/v1/privacy/decisions")):
        status, _, raw = request("GET", path)
        add_check(checks, name, "GET", path, status, raw)
    status, _, raw = request("GET", "/v1/auth/session")
    session_body = json_body(raw) or {}
    add_check(checks, "anonymous_auth_session", "GET", "/v1/auth/session", status, raw,
              {"has_workspace": bool(session_body.get("workspace")), "authenticated": session_body.get("authenticated")})

    status, login_headers, raw = request("POST", "/v1/auth/login", {"username": USERNAME, "password": PASSWORD}, opener=opener)
    add_check(checks, "login_with_documented_demo_credential", "POST", "/v1/auth/login", status, raw)
    session_cookie = next((c for c in jar if c.name == "pvcfo_session"), None)
    csrf_cookie = next((c for c in jar if c.name == "pvcfo_csrf"), None)
    csrf = csrf_cookie.value if csrf_cookie else None
    cookie_flags = {
        "session_httponly": bool(session_cookie and session_cookie.has_nonstandard_attr("HttpOnly")),
        "csrf_httponly": bool(csrf_cookie and csrf_cookie.has_nonstandard_attr("HttpOnly")),
        "session_samesite": session_cookie.get_nonstandard_attr("SameSite") if session_cookie else None,
    }

    status, _, raw = request("GET", "/v1/demo/status", opener=opener)
    demo_status = json_body(raw) or {}
    add_check(checks, "demo_status", "GET", "/v1/demo/status", status, raw,
              {"demo_mode": demo_status.get("demo_mode"), "synthetic_data": demo_status.get("synthetic_data"),
               "provider": demo_status.get("provider_label") or demo_status.get("provider")})
    status, _, raw = request("GET", "/v1/overview", opener=opener)
    add_check(checks, "authenticated_overview", "GET", "/v1/overview", status, raw)

    auth_headers = {"X-CSRF-Token": csrf} if csrf else {}
    guards = [
        ("demo_guard_benchmark_run", "/v1/benchmarks/run", b"{}", "application/json", True),
        ("demo_guard_upload", "/v1/imports", b"--rc4\r\nContent-Disposition: form-data; name=\"file\"; filename=\"synthetic-demo-guard-test.pdf\"\r\nContent-Type: application/pdf\r\n\r\n%PDF-1.4\n%%EOF\n\r\n--rc4--\r\n", "multipart/form-data; boundary=rc4", True),
        ("demo_guard_hybrid_advice", "/v1/advice/preview", json.dumps({"intent": "goal_feasibility", "mode": "hybrid", "params": {}, "question": "Can I reach my goal?"}).encode(), "application/json", True),
        ("demo_guard_security_controls_run", "/v1/security/controls/run", None, "application/json", True),
        ("demo_guard_market_refresh", "/v1/market/refresh", b"{}", "application/json", True),
    ]
    for name, path, body, content_type, use_csrf in guards:
        headers = {"Content-Type": content_type}
        if use_csrf and auth_headers:
            headers.update(auth_headers)
        status, _, raw = request("POST", path, body, headers=headers, opener=opener)
        add_check(checks, name, "POST", path, status, raw)

    # Deliberately omit the CSRF header; a write must still be refused.
    status, _, raw = request("POST", "/v1/benchmarks/run", b"{}", headers={"Content-Type": "application/json"}, opener=opener)
    add_check(checks, "csrf_required_for_writes", "POST", "/v1/benchmarks/run", status, raw)

    # A second cookieless client must not inherit the first client's session.
    status, _, raw = request("GET", "/v1/overview")
    add_check(checks, "second_cookieless_client_still_denied", "GET", "/v1/overview", status, raw)

    health_ready_body = next((c.get("body") for c in checks if c["name"] == "health_ready"), None) or {}
    result = {
        "release_target": "v1.0.0-rc.4",
        "mode": MODE,
        "url": BASE,
        "checked_at": CHECKED_AT,
        "ephemeral": MODE == "public",
        "method": "python urllib (independent of the Playwright acceptance script; cookie/CSRF flow)",
        "note": "Cookie values, CSRF tokens, credentials and passwords are intentionally not recorded.",
        "api_version": (health_ready_body.get("version")),
        "demo_mode": health_ready_body.get("demo_mode"),
        "provider": health_ready_body.get("provider"),
        "checks": checks,
        "cookie_flags": cookie_flags,
        "limitations": [
            "The tunnel is an ephemeral Cloudflare quick tunnel and has no uptime guarantee." if MODE == "public" else "Local isolated demo check on 127.0.0.1:28000; no public exposure.",
            "The demo uses replay/mock evidence only and makes no live network-blocking claim.",
            "All browser contexts share the single synthetic workspace; there is no per-visitor reset.",
        ],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({"out": str(OUT), "checks": len(checks), "statuses": {c["name"]: c["status"] for c in checks}}, indent=2))
    expected = {
        "root_ui_html": 200, "health_live": 200, "health_ready": 200,
        "anonymous_overview": 401, "anonymous_privacy_decisions": 401, "anonymous_auth_session": 200,
        "login_with_documented_demo_credential": 200, "demo_status": 200, "authenticated_overview": 200,
        "demo_guard_benchmark_run": 403, "demo_guard_upload": 403, "demo_guard_hybrid_advice": 403,
        "demo_guard_security_controls_run": 403, "demo_guard_market_refresh": 403,
        "csrf_required_for_writes": 403, "second_cookieless_client_still_denied": 401,
    }
    failures = [name for name, want in expected.items() if next((c["status"] for c in checks if c["name"] == name), None) != want]
    if failures:
        print("FAILED:", failures, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
