#!/usr/bin/env python3
"""Exercise the egress nftables template in isolated network namespaces.

Nothing is applied to the host firewall.  The script creates temporary
namespaces, a bridge named ``br-pvcfo-fw`` (so the ``iifname "br-*"`` rules are
exercised) and two simulated container sources:

  * client         10.250.0.2/24  (not in @EGRESS_SUBNET@) -> must be dropped
  * egress-client  10.251.0.2/24  (the simulated egress proxy)  -> must pass

Both try to reach a non-private destination (203.0.113.2) through the
namespace's forwarding path.  A baseline ping runs before the rules are loaded.

Run as root (CAP_NET_ADMIN):  python infra/firewall/test_isolated.py --json
The script prints NOT_RUN and exits 2 when namespaces/nftables are unavailable.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import tempfile
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = REPO_ROOT / "infra" / "firewall" / "nftables.conf"
EGRESS_SUBNET = "10.251.0.0/24"
UPSTREAM = "203.0.113.2"
BRIDGE = "br-pvcfo-fw"


def _run(args: list[str], timeout: float = 30.0) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)


def _exec(ns: str, args: list[str], timeout: float = 30.0) -> subprocess.CompletedProcess[str]:
    return _run(["ip", "netns", "exec", ns, *args], timeout=timeout)


def _check(ns: str, args: list[str]) -> str:
    proc = _exec(ns, args)
    if proc.returncode != 0:
        raise RuntimeError(
            f"{ns}: {' '.join(args)} failed (rc={proc.returncode}): {(proc.stderr or proc.stdout).strip()[:300]}"
        )
    return proc.stdout


def _ping(ns: str) -> bool:
    proc = _exec(ns, ["ping", "-c", "1", "-W", "2", "-q", UPSTREAM])
    return proc.returncode == 0


def _host_firewall_state() -> str:
    proc = _run(["nft", "list", "table", "inet", "pvcfo_egress"], timeout=10.0)
    return "present" if proc.returncode == 0 else "absent"


def _setup(prefix: str) -> list[str]:
    namespaces = [f"{prefix}-host", f"{prefix}-client", f"{prefix}-egress", f"{prefix}-internet"]
    for ns in namespaces:
        proc = _run(["ip", "netns", "add", ns])
        if proc.returncode != 0:
            raise PermissionError(proc.stderr.strip()[:300] or "ip netns add failed")
    host, client, egress, internet = namespaces
    for ns in namespaces:
        _check(ns, ["ip", "link", "set", "lo", "up"])
    # The simulated Docker bridge and its gateway addresses.
    _check(host, ["ip", "link", "add", BRIDGE, "type", "bridge"])
    _check(host, ["ip", "link", "set", BRIDGE, "up"])
    _check(host, ["ip", "addr", "add", "10.250.0.1/24", "dev", BRIDGE])
    _check(host, ["ip", "addr", "add", "10.251.0.1/24", "dev", BRIDGE])
    # Client pair: host side attached to the bridge, peer inside the client ns.
    _check(host, ["ip", "link", "add", "vc", "type", "veth", "peer", "name", "vch"])
    _check(host, ["ip", "link", "set", "vch", "netns", client])
    _check(host, ["ip", "link", "set", "vc", "master", BRIDGE])
    _check(host, ["ip", "link", "set", "vc", "up"])
    _check(client, ["ip", "addr", "add", "10.250.0.2/24", "dev", "vch"])
    _check(client, ["ip", "link", "set", "vch", "up"])
    _check(client, ["ip", "route", "add", "default", "via", "10.250.0.1"])
    # Egress-proxy source pair.
    _check(host, ["ip", "link", "add", "ve", "type", "veth", "peer", "name", "veh"])
    _check(host, ["ip", "link", "set", "veh", "netns", egress])
    _check(host, ["ip", "link", "set", "ve", "master", BRIDGE])
    _check(host, ["ip", "link", "set", "ve", "up"])
    _check(egress, ["ip", "addr", "add", "10.251.0.2/24", "dev", "veh"])
    _check(egress, ["ip", "link", "set", "veh", "up"])
    _check(egress, ["ip", "route", "add", "default", "via", "10.251.0.1"])
    # Simulated internet namespace and return routes.
    _check(host, ["ip", "link", "add", "vu", "type", "veth", "peer", "name", "vuh"])
    _check(host, ["ip", "link", "set", "vuh", "netns", internet])
    _check(host, ["ip", "addr", "add", "203.0.113.1/24", "dev", "vu"])
    _check(host, ["ip", "link", "set", "vu", "up"])
    _check(internet, ["ip", "addr", "add", "203.0.113.2/24", "dev", "vuh"])
    _check(internet, ["ip", "link", "set", "vuh", "up"])
    _check(internet, ["ip", "route", "add", "10.250.0.0/24", "via", "203.0.113.1"])
    _check(internet, ["ip", "route", "add", "10.251.0.0/24", "via", "203.0.113.1"])
    # Enable forwarding only inside this temporary namespace.
    forward = _exec(host, ["sysctl", "-w", "net.ipv4.ip_forward=1"])
    if forward.returncode != 0:
        _check(host, ["sh", "-c", "echo 1 > /proc/sys/net/ipv4/ip_forward"])
    return namespaces


def _render_template() -> tuple[str, str]:
    rendered = TEMPLATE.read_text(encoding="utf-8").replace("@EGRESS_SUBNET@", EGRESS_SUBNET)
    return rendered, hashlib.sha256(rendered.encode("utf-8")).hexdigest()


def _cleanup(namespaces: list[str]) -> None:
    for ns in namespaces:
        _run(["ip", "netns", "del", ns], timeout=20.0)


def _result(check_id: str, passed: bool, detail: str) -> dict:
    return {"id": check_id, "status": "PASS" if passed else "FAIL", "detail": detail}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if os.geteuid() != 0:
        print(json.dumps({"suite": "firewall-isolated", "status": "NOT_RUN", "reason": "requires root"}))
        return 2
    if _run(["ip", "netns", "list"]).returncode != 0 or _run(["nft", "--version"]).returncode != 0:
        print(
            json.dumps(
                {
                    "suite": "firewall-isolated",
                    "status": "NOT_RUN",
                    "reason": "ip netns or nft is unavailable",
                }
            )
        )
        return 2
    started_at = datetime.now(UTC)
    host_table_before = _host_firewall_state()
    host_forward_before = _run(["sysctl", "-n", "net.ipv4.ip_forward"]).stdout.strip()
    namespaces: list[str] = []
    checks: list[dict] = []
    rendered_sha = ""
    try:
        prefix = f"pvcfo-fw-{os.getpid()}"
        try:
            namespaces = _setup(prefix)
        except PermissionError as exc:
            print(
                json.dumps(
                    {
                        "suite": "firewall-isolated",
                        "status": "NOT_RUN",
                        "reason": f"network namespaces unavailable: {exc}",
                    }
                )
            )
            return 2
        host, client, egress, _internet = namespaces
        checks.append(
            _result(
                "baseline.client",
                _ping(client),
                f"pre-rules ping from 10.250.0.2 to {UPSTREAM}",
            )
        )
        checks.append(
            _result(
                "baseline.egress_client",
                _ping(egress),
                f"pre-rules ping from 10.251.0.2 to {UPSTREAM}",
            )
        )
        rendered, rendered_sha = _render_template()
        with tempfile.NamedTemporaryFile("w", suffix=".nft", delete=False, encoding="utf-8") as handle:
            handle.write(rendered)
            rendered_path = handle.name
        try:
            applied = _exec(host, ["nft", "-f", rendered_path])
        finally:
            Path(rendered_path).unlink(missing_ok=True)
        checks.append(
            _result(
                "rules.apply",
                applied.returncode == 0,
                f"nft -f rendered template inside isolated host namespace (rc={applied.returncode})",
            )
        )
        checks.append(
            _result(
                "rules.table_present",
                _exec(host, ["nft", "list", "table", "inet", "pvcfo_egress"]).returncode == 0,
                "table inet pvcfo_egress exists only in the isolated namespace",
            )
        )
        checks.append(
            _result(
                "rules.drop_unlisted_source",
                not _ping(client),
                f"ping from non-allowlisted 10.250.0.2 to {UPSTREAM} must be dropped",
            )
        )
        checks.append(
            _result(
                "rules.allow_egress_subnet",
                _ping(egress),
                f"ping from allowlisted {EGRESS_SUBNET} to {UPSTREAM} must pass",
            )
        )
    except Exception as exc:  # noqa: BLE001 - report setup/test failures
        checks.append(
            {"id": "firewall.test", "status": "FAIL", "detail": f"{type(exc).__name__}: {exc}"}
        )
    finally:
        _cleanup(namespaces)
    host_table_after = _host_firewall_state()
    host_forward_after = _run(["sysctl", "-n", "net.ipv4.ip_forward"]).stdout.strip()
    checks.append(
        _result(
            "isolation.host_table_unchanged",
            host_table_before == host_table_after,
            f"host table {host_table_before} -> {host_table_after}",
        )
    )
    checks.append(
        _result(
            "isolation.host_forwarding_unchanged",
            host_forward_before == host_forward_after,
            f"host net.ipv4.ip_forward {host_forward_before or '-'} -> {host_forward_after or '-'}",
        )
    )
    finished_at = datetime.now(UTC)
    for check in checks:
        check.setdefault("checked_at", finished_at.isoformat())
    summary = {
        "pass": sum(item["status"] == "PASS" for item in checks),
        "fail": sum(item["status"] == "FAIL" for item in checks),
        "total": len(checks),
    }
    payload = {
        "suite": "firewall-isolated",
        "started_at": started_at.isoformat(),
        "finished_at": finished_at.isoformat(),
        "egress_subnet": EGRESS_SUBNET,
        "rendered_template_sha256": rendered_sha,
        "checks": checks,
        "summary": summary,
        "status": "failed" if summary["fail"] else "passed",
        "note": "Applied only inside temporary network namespaces; host firewall untouched.",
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
