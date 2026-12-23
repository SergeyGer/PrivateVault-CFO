#!/usr/bin/env python3
"""Validate the public ECB market adapter through an allowlisted proxy.

An isolated Docker lab runs the updated market adapter code (bind-mounted from
this checkout) as a sidecar with ``PVC_FO_MARKET_PROXY_URL`` pointing at a
temporary egress proxy.  The sidecar is attached only to an internal lab
network; the proxy is the only container with an egress network.  The adapter
fetches the ECB daily XML through the proxy, parses it and writes normalized
rates into a temporary SQLite database, which this script inspects.

The real API container is not modified.  A separate direct-ECB probe from the
real API container is expected to fail and is recorded by the egress runner.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import subprocess
import tempfile
import time
from datetime import UTC, date, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
PROXY_SCRIPT = REPO_ROOT / "infra" / "egress-proxy" / "proxy.py"
IMAGE = "pvcfo-api:local"
INTERNAL_NET = "pvcfo-marketlab-net"
EGRESS_NET = "pvcfo-marketlab-egress"
PROXY_NAME = "pvcfo-marketlab-proxy"
MARKET_NAME = "pvcfo-marketlab-market"


def _run(args: list[str], timeout: float = 120.0) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)


def _cleanup() -> None:
    for name in (MARKET_NAME, PROXY_NAME):
        _run(["docker", "rm", "-f", name], timeout=20.0)
    for name in (INTERNAL_NET, EGRESS_NET):
        _run(["docker", "network", "rm", name], timeout=20.0)


def _create_networks() -> None:
    for name, internal in ((INTERNAL_NET, True), (EGRESS_NET, False)):
        args = ["docker", "network", "create", "--driver", "bridge"]
        if internal:
            args.append("--internal")
        args.append(name)
        proc = _run(args)
        if proc.returncode != 0:
            raise RuntimeError(f"cannot create {name}: {proc.stderr.strip()[:200]}")


def _start_proxy() -> None:
    proc = _run(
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
            "PVC_FO_EGRESS_ALLOWLIST=api.deepseek.com,openrouter.ai,www.ecb.europa.eu",
            "-e",
            "PVC_FO_EGRESS_SOURCE_ALLOWLIST=pvcfo-marketlab-market",
            "-e",
            "PVC_FO_EGRESS_BIND=0.0.0.0",
            "-e",
            "PVC_FO_EGRESS_PORT=3128",
            "--entrypoint",
            "python",
            IMAGE,
            "/app/proxy.py",
        ]
    )
    if proc.returncode != 0:
        raise RuntimeError(f"cannot start market lab proxy: {proc.stderr.strip()[:300]}")
    connect = _run(
        ["docker", "network", "connect", "--alias", "egress-proxy", INTERNAL_NET, PROXY_NAME]
    )
    if connect.returncode != 0:
        raise RuntimeError(f"cannot attach market lab proxy: {connect.stderr.strip()[:300]}")
    for _ in range(30):
        logs = _run(["docker", "logs", PROXY_NAME], timeout=20.0)
        if "egress_proxy_listening" in (logs.stdout + logs.stderr):
            return
        time.sleep(0.2)
    raise RuntimeError("market lab proxy did not start listening")


def _run_market(db_dir: Path) -> tuple[int, str, str]:
    as_of = os.environ.get("PVC_FO_AS_OF_DATE") or date.today().isoformat()
    proc = _run(
        [
            "docker",
            "run",
            "--rm",
            "--name",
            MARKET_NAME,
            "--pull=never",
            "--network",
            INTERNAL_NET,
            "--read-only",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=64m",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges:true",
            "--user",
            "10001:10001",
            "-v",
            f"{REPO_ROOT / 'pvcfo'}:/app/pvcfo:ro",
            "-v",
            f"{REPO_ROOT / 'services'}:/app/services:ro",
            "-v",
            f"{db_dir}:/db:rw",
            "-e",
            "PVC_FO_PROFILE=hybrid",
            "-e",
            "PVC_FO_HYBRID_ENABLED=true",
            "-e",
            "PVC_FO_MARKET_PROVIDER=ecb",
            "-e",
            "PVC_FO_MARKET_PROXY_URL=http://egress-proxy:3128",
            "-e",
            "PVC_FO_DATABASE_URL=sqlite:////db/market.sqlite",
            "-e",
            "PVC_FO_DATA_DIR=/tmp/data",
            "-e",
            f"PVC_FO_AS_OF_DATE={as_of}",
            "--entrypoint",
            "python",
            IMAGE,
            "services/market-data/main.py",
            "refresh",
            "--provider",
            "ecb",
        ],
        timeout=120.0,
    )
    return proc.returncode, proc.stdout, proc.stderr


def _inspect_db(db_path: Path) -> dict:
    connection = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        rows = connection.execute(
            "SELECT quote_currency, rate_micros, as_of_date FROM fx_rates "
            "WHERE source = 'ecb' ORDER BY quote_currency"
        ).fetchall()
        snapshots = connection.execute(
            "SELECT provider, effective_date, source_url FROM market_snapshots"
        ).fetchall()
    finally:
        connection.close()
    normalized = [
        {
            "quote": quote,
            "rate": f"{micros / 1e8:.8f}",
            "as_of_date": as_of,
            "source": "ecb",
        }
        for quote, micros, as_of in rows
    ]
    return {"ecb_rate_count": len(rows), "sample_rates": normalized[:5], "snapshots": snapshots}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if not Path("/var/run/docker.sock").exists():
        print(json.dumps({"suite": "market-ecb-lab", "status": "NOT_RUN", "reason": "no docker"}))
        return 2
    checks: list[dict] = []
    started_at = datetime.now(UTC)
    db_dir = Path(tempfile.mkdtemp(prefix="pvcfo-marketlab-"))
    os.chmod(db_dir, 0o777)
    started = time.monotonic()
    try:
        _cleanup()
        _create_networks()
        _start_proxy()
        returncode, stdout, stderr = _run_market(db_dir)
        checks.append(
            {
                "id": "market.refresh_command",
                "status": "PASS" if returncode == 0 else "FAIL",
                "detail": (
                    f"market-data refresh --provider ecb rc={returncode}; "
                    f"stderr={stderr.strip()[:160] or '-'}"
                ),
            }
        )
        result: dict = {}
        try:
            result = json.loads(stdout)
        except json.JSONDecodeError:
            result = {}
        mkt_ok = (
            result.get("provider") == "ecb"
            and result.get("live") is True
            and int(result.get("rows_written") or 0) > 0
        )
        checks.append(
            {
                "id": "market.refresh_result",
                "status": "PASS" if mkt_ok else "FAIL",
                "detail": json.dumps(
                    {
                        "provider": result.get("provider"),
                        "rows_written": result.get("rows_written"),
                        "effective_date": result.get("effective_date"),
                        "live": result.get("live"),
                        "digest": result.get("digest"),
                    },
                    sort_keys=True,
                ),
            }
        )
        db_info = _inspect_db(db_dir / "market.sqlite")
        checks.append(
            {
                "id": "market.xml_parsed_normalized",
                "status": "PASS" if db_info["ecb_rate_count"] > 0 else "FAIL",
                "detail": json.dumps(
                    {
                        "ecb_rate_count": db_info["ecb_rate_count"],
                        "sample_rates": db_info["sample_rates"],
                    },
                    sort_keys=True,
                ),
            }
        )
        snap_ok = any(row[0] == "ecb" for row in db_info["snapshots"])
        checks.append(
            {
                "id": "market.snapshot_persisted",
                "status": "PASS" if snap_ok else "FAIL",
                "detail": f"market_snapshots providers={[row[0] for row in db_info['snapshots']]}",
            }
        )
        logs = _run(["docker", "logs", PROXY_NAME], timeout=20.0)
        log_text = (logs.stdout or "") + (logs.stderr or "")
        allow_seen = "egress_decision=ALLOW" in log_text and "www.ecb.europa.eu" in log_text
        checks.append(
            {
                "id": "market.proxy_allow_logged",
                "status": "PASS" if allow_seen else "FAIL",
                "detail": "proxy logged an ALLOW decision for www.ecb.europa.eu"
                if allow_seen
                else "proxy ALLOW decision not found in sanitized proxy logs",
            }
        )
    except Exception as exc:  # noqa: BLE001
        checks.append(
            {"id": "market.lab", "status": "FAIL", "detail": f"{type(exc).__name__}: {exc}"}
        )
    finally:
        _cleanup()
        for child in db_dir.glob("*"):
            child.unlink(missing_ok=True)
        db_dir.rmdir()
    finished_at = datetime.now(UTC)
    for check in checks:
        check.setdefault("checked_at", finished_at.isoformat())
    summary = {
        "pass": sum(item["status"] == "PASS" for item in checks),
        "fail": sum(item["status"] == "FAIL" for item in checks),
        "total": len(checks),
    }
    payload = {
        "suite": "market-ecb-lab",
        "started_at": started_at.isoformat(),
        "finished_at": finished_at.isoformat(),
        "duration_seconds": round(time.monotonic() - started, 3),
        "checks": checks,
        "summary": summary,
        "status": "failed" if summary["fail"] else "passed",
        "note": (
            "Sidecar used the updated checkout bind-mounted over pvcfo-api:local and "
            "PVC_FO_MARKET_PROXY_URL=http://egress-proxy:3128 on an isolated network."
        ),
    }
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        for check in checks:
            print(f"{check['status']:4} {check['id']} - {check['detail']}")
        print(f"summary: {summary}")
    return 1 if summary["fail"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
