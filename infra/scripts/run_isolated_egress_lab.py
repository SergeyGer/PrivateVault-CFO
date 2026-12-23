#!/usr/bin/env python3
"""Run an isolated Docker lab for redirect and private-upstream enforcement.

The lab uses its own networks (``pvcfo-egresslab-net`` internal and
``pvcfo-egresslab-egress``), a controlled redirector, the updated egress proxy
and a temporary probe container.  It does not touch the main Compose stack.

Checks:
  * a CONNECT to an allowlisted local redirector is tunnelled;
  * the redirector's 302 to https://example.com is observed inside the tunnel;
  * following that redirect requires a second CONNECT, which is denied;
  * the lab proxy can still reach real allowlisted hosts (if the host has
    outbound internet).

The lab deliberately enables private upstreams for the local redirector; that
test-only setting is never enabled in Compose.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
PROXY_SCRIPT = REPO_ROOT / "infra" / "egress-proxy" / "proxy.py"
PROBE_SCRIPT = REPO_ROOT / "infra" / "egress-proxy" / "probe.py"
REDIRECT_SCRIPT = REPO_ROOT / "infra" / "egress-proxy" / "redirect_fixture.py"
PROBE_IMAGE = "pvcfo-api:local"
INTERNAL_NET = "pvcfo-egresslab-net"
EGRESS_NET = "pvcfo-egresslab-egress"
PROXY_NAME = "pvcfo-egresslab-proxy"
REDIRECT_NAME = "pvcfo-egresslab-redirector"
PROBE_NAME = "pvcfo-egresslab-probe"


def _run(args: list[str], timeout: float = 60.0) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)


def _cleanup() -> None:
    for name in (PROBE_NAME, REDIRECT_NAME, PROXY_NAME):
        _run(["docker", "rm", "-f", name], timeout=20.0)
    for name in (INTERNAL_NET, EGRESS_NET):
        _run(["docker", "network", "rm", name], timeout=20.0)


def _create_networks() -> None:
    internal = _run(["docker", "network", "create", "--internal", "--driver", "bridge", INTERNAL_NET])
    if internal.returncode != 0:
        raise RuntimeError(f"cannot create lab internal network: {internal.stderr.strip()[:200]}")
    egress = _run(["docker", "network", "create", "--driver", "bridge", EGRESS_NET])
    if egress.returncode != 0:
        _run(["docker", "network", "rm", INTERNAL_NET])
        raise RuntimeError(f"cannot create lab egress network: {egress.stderr.strip()[:200]}")


def _start_proxy() -> str:
    proxy = _run(
        [
            "docker",
            "run",
            "-d",
            "--rm",
            "--name",
            PROXY_NAME,
            "--pull=never",
            "--network",
            EGRESS_NET,
            "--read-only",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=16m",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges:true",
            "--user",
            "10001:10001",
            "-v",
            f"{PROXY_SCRIPT}:/app/proxy.py:ro",
            "-e",
            "PVC_FO_EGRESS_ALLOWLIST=api.deepseek.com,openrouter.ai,www.ecb.europa.eu,redirector.test",
            "-e",
            "PVC_FO_EGRESS_ALLOW_PRIVATE_UPSTREAMS=true",
            "-e",
            "PVC_FO_EGRESS_BIND=0.0.0.0",
            "-e",
            "PVC_FO_EGRESS_PORT=3128",
            "--entrypoint",
            "python",
            PROBE_IMAGE,
            "/app/proxy.py",
        ]
    )
    if proxy.returncode != 0:
        raise RuntimeError(f"cannot start lab proxy: {proxy.stderr.strip()[:300]}")
    connect = _run(["docker", "network", "connect", INTERNAL_NET, PROXY_NAME])
    if connect.returncode != 0:
        raise RuntimeError(f"cannot attach lab proxy to internal network: {connect.stderr.strip()[:300]}")
    return proxy.stdout.strip()


def _start_redirector() -> str:
    redirect = _run(
        [
            "docker",
            "run",
            "-d",
            "--rm",
            "--name",
            REDIRECT_NAME,
            "--pull=never",
            "--network",
            INTERNAL_NET,
            "--network-alias",
            "redirector.test",
            "--entrypoint",
            "python",
            "-v",
            f"{REDIRECT_SCRIPT}:/redirect_fixture.py:ro",
            "-e",
            "REDIRECT_LOCATION=https://example.com/",
            PROBE_IMAGE,
            "/redirect_fixture.py",
        ]
    )
    if redirect.returncode != 0:
        raise RuntimeError(f"cannot start lab redirector: {redirect.stderr.strip()[:300]}")
    return redirect.stdout.strip()


def _run_probe(mode: str, extra: list[str], timeout: float = 120.0) -> tuple[int, str, str]:
    args = [
        "docker",
        "run",
        "--rm",
        "--name",
        PROBE_NAME,
        "--pull=never",
        "--network",
        INTERNAL_NET,
        "--entrypoint",
        "python",
        "-v",
        f"{PROBE_SCRIPT}:/probe.py:ro",
        PROBE_IMAGE,
        "/probe.py",
        "--mode",
        mode,
        *extra,
    ]
    proc = _run(args, timeout=timeout)
    return proc.returncode, proc.stdout, proc.stderr


def _container_logs(name: str, tail: int = 80) -> list[str]:
    proc = _run(["docker", "logs", "--tail", str(tail), name], timeout=20.0)
    text = (proc.stdout or "") + (proc.stderr or "")
    return [line for line in text.splitlines() if line.strip()]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if not Path("/var/run/docker.sock").exists():
        print(json.dumps({"status": "NOT_RUN", "reason": "docker socket not available"}))
        return 2
    checks: list[dict] = []
    logs: dict[str, list[str]] = {}
    started_at = datetime.now(UTC)
    started = time.monotonic()
    try:
        _cleanup()
        _create_networks()
        _start_proxy()
        _start_redirector()
        time.sleep(1.5)
        code = 1
        stdout = ""
        stderr = ""
        for _attempt in range(5):
            code, stdout, stderr = _run_probe(
                "redirect",
                [
                    "--proxy-host",
                    PROXY_NAME,
                    "--proxy-port",
                    "3128",
                    "--redirect-url",
                    "http://redirector.test:8080/",
                ],
            )
            try:
                payload = json.loads(stdout or "{}")
            except json.JSONDecodeError:
                time.sleep(1.0)
                continue
            if payload.get("checks"):
                checks = payload["checks"]
                break
            time.sleep(1.0)
        if not checks:
            checks = [
                {
                    "id": "redirect.lab",
                    "status": "FAIL",
                    "detail": f"lab probe failed (rc={code}): {stderr.strip()[:200]}",
                }
            ]
        # Also verify the lab proxy's own allow/deny matrix from the isolated
        # internal network (it has no direct route; only CONNECT via the proxy).
        matrix_code, matrix_stdout, matrix_stderr = _run_probe(
            "matrix",
            [
                "--proxy-host",
                PROXY_NAME,
                "--proxy-port",
                "3128",
                "--proxy-allow",
                "api.deepseek.com:443",
                "--proxy-allow",
                "openrouter.ai:443",
                "--proxy-allow",
                "www.ecb.europa.eu:443",
            ],
        )
        try:
            matrix = json.loads(matrix_stdout or "{}")
        except json.JSONDecodeError:
            matrix = {}
        if matrix.get("checks"):
            for check in matrix["checks"]:
                check["id"] = f"lab.{check['id']}"
                checks.append(check)
        else:
            checks.append(
                {
                    "id": "lab.matrix",
                    "status": "FAIL",
                    "detail": (
                        f"lab matrix failed (rc={matrix_code}): {matrix_stderr.strip()[:200]}"
                    ),
                }
            )
        logs["proxy"] = _container_logs(PROXY_NAME)
        logs["redirector"] = _container_logs(REDIRECT_NAME)
    except Exception as exc:  # noqa: BLE001 - report lab setup failures explicitly
        checks.append(
            {"id": "lab.setup", "status": "FAIL", "detail": f"{type(exc).__name__}: {exc}"}
        )
    finally:
        _cleanup()
    finished = time.monotonic()
    finished_at = datetime.now(UTC)
    for check in checks:
        check.setdefault("checked_at", finished_at.isoformat())
    summary = {
        "pass": sum(item["status"] == "PASS" for item in checks),
        "skip": sum(item["status"] == "SKIP" for item in checks),
        "fail": sum(item["status"] == "FAIL" for item in checks),
        "total": len(checks),
    }
    payload = {
        "suite": "egress-isolated-lab",
        "started_at": started_at.isoformat(),
        "finished_at": finished_at.isoformat(),
        "duration_seconds": round(finished - started, 3),
        "checks": checks,
        "summary": summary,
        "sanitized_container_logs": logs,
        "status": "failed" if summary["fail"] else "passed",
    }
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        for check in checks:
            print(f"{check['status']:4} {check['id']} - {check.get('detail', '')}")
        print(f"summary: {summary}")
    return 1 if summary["fail"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
