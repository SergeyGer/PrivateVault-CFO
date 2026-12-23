#!/usr/bin/env python3
"""Execute active egress tests against the running PrivateVault CFO stack.

The suite runs the stdlib probe in ``infra/egress-proxy/probe.py`` inside a
temporary container that shares each service's network namespace
(``docker run --network container:<service>``).  The service itself is never
modified and no application secrets are read.  The probe uses only the target
network namespace's DNS, routes and source address.

Checks per private service (api, masking-api, privacy-gateway, postgres, qdrant,
n8n, plus market-data when present):
  * external DNS resolution and direct UDP/TCP DNS;
  * direct HTTPS to example.com, direct IPv4 and direct IPv6;
  * proxy CONNECT to example.com, 1.1.1.1, IPv6 and loopback (must be denied);
  * proxy plain-HTTP forwarding (must be denied);
  * source restriction (an allowlisted destination from a non-egress service).

Privacy gateway and API (market adapter) additionally verify that CONNECT to
``api.deepseek.com``, ``openrouter.ai`` and ``www.ecb.europa.eu`` is allowed.

Usage:
    python scripts/active_egress_tests.py
    python scripts/active_egress_tests.py --json --evidence-dir evidence/v1.0.0-rc.2/egress
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
PROBE_PATH = REPO_ROOT / "infra" / "egress-proxy" / "probe.py"
DEFAULT_SERVICES = ("api", "masking-api", "privacy-gateway", "postgres", "qdrant", "n8n")
PROXY_SERVICE = "egress-proxy"
PROXY_PORT = 3128
ALLOWED_TARGETS = ("api.deepseek.com:443", "openrouter.ai:443", "www.ecb.europa.eu:443")
DENIED_TARGETS = (
    "example.com:443",
    "1.1.1.1:443",
    "[2606:4700:4700::1111]:443",
    "127.0.0.1:443",
)
CONFIG_FILES = (
    "docker-compose.yml",
    "docker-compose.hybrid.yml",
    "infra/egress-proxy/proxy.py",
    "infra/egress-proxy/probe.py",
    "scripts/active_egress_tests.py",
    "pvcfo/config.py",
    "pvcfo/market/service.py",
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _run(args: list[str], timeout: float = 180.0) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)


def _inspect(kind: str, name: str) -> dict[str, Any] | None:
    proc = _run(["docker", kind, "inspect", name], timeout=20.0)
    if proc.returncode != 0:
        return None
    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return None
    if isinstance(payload, list) and payload:
        return payload[0]
    return payload if isinstance(payload, dict) else None


def _container_summary(name: str) -> dict[str, Any] | None:
    data = _inspect("container", name)
    if data is None:
        return None
    networks = (data.get("NetworkSettings", {}) or {}).get("Networks", {}) or {}
    return {
        "name": data.get("Name", name).lstrip("/"),
        "image": (data.get("Config", {}) or {}).get("Image"),
        "image_id": data.get("Image"),
        "networks": {
            network: (payload or {}).get("IPAddress") or "" for network, payload in networks.items()
        },
        "network_mode": (data.get("HostConfig", {}) or {}).get("NetworkMode"),
    }


def _proxy_source_allowlist(proxy_name: str) -> list[str]:
    data = _inspect("container", proxy_name)
    if data is None:
        return []
    env = (data.get("Config", {}) or {}).get("Env", []) or []
    for item in env:
        if item.startswith("PVC_FO_EGRESS_SOURCE_ALLOWLIST="):
            raw = item.split("=", 1)[1]
            return [part.strip() for part in raw.split(",") if part.strip()]
    return []


def _source_allowed_services(
    proxy_name: str, services: list[str], prefix: str
) -> set[str]:
    entries = _proxy_source_allowlist(proxy_name)
    if not entries:
        return set(services)
    addresses: dict[str, str] = {}
    hostnames: set[str] = set()
    import ipaddress

    networks = []
    for entry in entries:
        try:
            networks.append(ipaddress.ip_network(entry, strict=False))
            continue
        except ValueError:
            pass
        hostnames.add(entry.lower())
    for service in services:
        container = f"{prefix}-{service}"
        if container.lower() in hostnames:
            addresses[service] = ""
            continue
        data = _inspect("container", container)
        if data is None:
            continue
        nets = (data.get("NetworkSettings", {}) or {}).get("Networks", {}) or {}
        for payload in nets.values():
            address = (payload or {}).get("IPAddress") or ""
            if address:
                addresses[service] = address
                break
    allowed: set[str] = set()
    for service in services:
        container = f"{prefix}-{service}"
        if container.lower() in hostnames:
            allowed.add(service)
            continue
        address = addresses.get(service, "")
        if not address:
            continue
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            continue
        if any(ip in network for network in networks):
            allowed.add(service)
    return allowed


def _probe_command(
    *,
    container: str,
    probe_image: str,
    proxy_host: str,
    direct_hosts: list[str],
    proxy_allow: list[str],
    proxy_deny: list[str],
    proxy_source_deny: list[str],
) -> list[str]:
    command = [
        "docker",
        "run",
        "--rm",
        "--pull=never",
        "--network",
        f"container:{container}",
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
        f"{PROBE_PATH}:/probe.py:ro",
        "--entrypoint",
        "python",
        probe_image,
        "/probe.py",
        "--mode",
        "matrix",
        "--proxy-host",
        proxy_host,
        "--proxy-port",
        str(PROXY_PORT),
    ]
    for host in direct_hosts:
        command.extend(["--direct-host", host])
    for target in proxy_allow:
        command.extend(["--proxy-allow", target])
    for target in proxy_deny:
        command.extend(["--proxy-deny", target])
    for target in proxy_source_deny:
        command.extend(["--proxy-source-deny", target])
    return command


def _probe_checks(
    *,
    service: str,
    container: str,
    probe_image: str,
    proxy_host: str,
    source_allowed: bool,
) -> tuple[list[dict[str, Any]], str | None]:
    direct_hosts = ["example.com"]
    if service == "api":
        direct_hosts.append("www.ecb.europa.eu")
    if service == "privacy-gateway":
        direct_hosts.append("openrouter.ai")
    proxy_allow = list(ALLOWED_TARGETS) if source_allowed else []
    proxy_source_deny = [] if source_allowed else list(ALLOWED_TARGETS)
    command = _probe_command(
        container=container,
        probe_image=probe_image,
        proxy_host=proxy_host,
        direct_hosts=direct_hosts,
        proxy_allow=proxy_allow,
        proxy_deny=list(DENIED_TARGETS),
        proxy_source_deny=proxy_source_deny,
    )
    proc = _run(command, timeout=180.0)
    try:
        payload = json.loads(proc.stdout or "{}")
        checks = payload.get("checks") or []
    except json.JSONDecodeError:
        return [], f"probe did not emit JSON (rc={proc.returncode}): {proc.stderr.strip()[:200]}"
    if not checks:
        return [], f"probe emitted no checks (rc={proc.returncode}): {proc.stderr.strip()[:200]}"
    for check in checks:
        if check.get("id", "").startswith("proxy.source.deny."):
            check["id"] = check["id"].replace("proxy.deny.", "proxy.source.deny.", 1)
            check["expected"] = "blocked (source restriction)"
        check["service"] = service
        check["container"] = container
        check["probe_source"] = f"network namespace of {container} (temporary probe container)"
    return checks, None


def _allowed_path_probe(
    *,
    container: str,
    url: str,
    proxy_url: str | None,
    expect_success: bool,
    accept: str,
    probe_image: str,
) -> tuple[dict[str, Any] | None, str | None]:
    command = [
        "docker",
        "run",
        "--rm",
        "--pull=never",
        "--network",
        f"container:{container}",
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
        f"{PROBE_PATH}:/probe.py:ro",
        "--entrypoint",
        "python",
        probe_image,
        "/probe.py",
        "--mode",
        "allowed-path",
        "--url",
        url,
        "--accept",
        accept,
        "--expect-status",
        "200",
    ]
    if proxy_url:
        command.extend(["--proxy-url", proxy_url])
    if expect_success:
        command.append("--expect-success")
    proc = _run(command, timeout=120.0)
    try:
        payload = json.loads(proc.stdout or "{}")
    except json.JSONDecodeError:
        return None, f"allowed-path probe did not emit JSON (rc={proc.returncode}): {proc.stderr.strip()[:200]}"
    checks = payload.get("checks") or []
    if not checks:
        return None, f"allowed-path probe emitted no checks (rc={proc.returncode}): {proc.stderr.strip()[:200]}"
    return checks[0], None


def _host_firewall_applied() -> bool:
    if shutil.which("nft") is None:
        return False
    proc = _run(["nft", "list", "table", "inet", "pvcfo_egress"], timeout=10.0)
    return proc.returncode == 0


def _metadata(
    prefix: str, project: str, services: list[str], proxy_name: str, probe_image: str
) -> dict[str, Any]:
    containers: dict[str, Any] = {}
    for service in services:
        summary = _container_summary(f"{prefix}-{service}")
        if summary is not None:
            containers[service] = summary
    proxy_summary = _container_summary(proxy_name)
    if proxy_summary is not None:
        proxy_summary["source_allowlist"] = _proxy_source_allowlist(proxy_name)
        containers[PROXY_SERVICE] = proxy_summary
    digests = {}
    for relative in CONFIG_FILES:
        path = REPO_ROOT / relative
        if path.is_file():
            digests[relative] = _sha256(path)
    git_sha = None
    if shutil.which("git"):
        proc = _run(["git", "rev-parse", "HEAD"], timeout=10.0)
        if proc.returncode == 0:
            git_sha = proc.stdout.strip()
    return {
        "prefix": prefix,
        "project": project,
        "release": os.environ.get("PVC_FO_RELEASE", "v1.0.0-rc.2"),
        "probe_image": probe_image,
        "probe_method": (
            "temporary container sharing each service network namespace; "
            "docker run --network container:<service> --user 10001 --cap-drop ALL"
        ),
        "proxy": {"name": proxy_name, "host": PROXY_SERVICE, "port": PROXY_PORT},
        "containers": containers,
        "config_sha256": digests,
        "git_sha": git_sha,
        "host_firewall_applied": _host_firewall_applied(),
    }


def _render_log(payload: dict[str, Any]) -> str:
    lines = [
        f"active egress tests {payload['started_at']} -> {payload['finished_at']}",
        f"release={payload['metadata'].get('release')} prefix={payload['metadata'].get('prefix')} "
        f"project={payload['metadata'].get('project')}",
        f"host_firewall_applied={payload['metadata'].get('host_firewall_applied')}",
        f"probe_method={payload['metadata'].get('probe_method')}",
    ]
    for check in payload["checks"]:
        lines.append(
            f"{check['status']:4} {check['id']} - {check.get('detail', '')}"
        )
    summary = payload["summary"]
    lines.append(
        f"summary: {summary['pass']} pass, {summary['skip']} skip, {summary['fail']} fail, "
        f"{summary['total']} total"
    )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--prefix", default=os.environ.get("PVC_FO_CONTAINER_PREFIX", "pvcfo"))
    parser.add_argument("--project", default=os.environ.get("COMPOSE_PROJECT_NAME", "privatevault-cfo"))
    parser.add_argument("--proxy-name", default=None)
    parser.add_argument("--proxy-host", default=PROXY_SERVICE)
    parser.add_argument("--probe-image", default=os.environ.get("PVC_FO_EGRESS_PROBE_IMAGE", "pvcfo-api:local"))
    parser.add_argument("--services", default=",".join(DEFAULT_SERVICES))
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--evidence-dir", default="")
    args = parser.parse_args(argv)

    started = datetime.now(UTC)
    proxy_name = args.proxy_name or f"{args.prefix}-{PROXY_SERVICE}"
    services = [item.strip() for item in args.services.split(",") if item.strip()]
    if _inspect("container", f"{args.prefix}-market-data") is not None:
        if "market-data" not in services:
            services.append("market-data")

    proxy_running = _inspect("container", proxy_name) is not None
    allowed_services = _source_allowed_services(proxy_name, services, args.prefix)
    checks: list[dict[str, Any]] = []
    for service in services:
        container = f"{args.prefix}-{service}"
        if _inspect("container", container) is None:
            checks.append(
                {
                    "id": f"{service}.container",
                    "service": service,
                    "status": "SKIP",
                    "detail": f"{container} is not running",
                }
            )
            continue
        if not proxy_running:
            checks.append(
                {
                    "id": f"{service}.proxy",
                    "service": service,
                    "status": "SKIP",
                    "detail": f"{proxy_name} is not running; proxy checks not executed",
                }
            )
            continue
        service_checks, error = _probe_checks(
            service=service,
            container=container,
            probe_image=args.probe_image,
            proxy_host=args.proxy_host if proxy_running else "",
            source_allowed=service in allowed_services,
        )
        if error:
            checks.append(
                {
                    "id": f"{service}.probe",
                    "service": service,
                    "status": "FAIL",
                    "detail": error,
                }
            )
        else:
            checks.extend(service_checks)

    if proxy_running:
        allowed_path_specs = (
            (
                "gateway.openrouter.models_via_proxy",
                "privacy-gateway",
                "https://openrouter.ai/api/v1/models",
                f"http://{args.proxy_host}:{PROXY_PORT}",
                True,
                "application/json",
            ),
            (
                "gateway.openrouter.models_direct",
                "privacy-gateway",
                "https://openrouter.ai/api/v1/models",
                None,
                False,
                "application/json",
            ),
            (
                "api.ecb.xml_via_proxy",
                "api",
                "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml",
                f"http://{args.proxy_host}:{PROXY_PORT}",
                True,
                "application/xml",
            ),
            (
                "api.ecb.xml_direct",
                "api",
                "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml",
                None,
                False,
                "application/xml",
            ),
        )
        for check_id, service, url, proxy_url, expect_success, accept in allowed_path_specs:
            container = f"{args.prefix}-{service}"
            if _inspect("container", container) is None:
                checks.append(
                    {
                        "id": check_id,
                        "service": service,
                        "status": "SKIP",
                        "detail": f"{container} is not running",
                    }
                )
                continue
            check, error = _allowed_path_probe(
                container=container,
                url=url,
                proxy_url=proxy_url,
                expect_success=expect_success,
                accept=accept,
                probe_image=args.probe_image,
            )
            if error:
                checks.append(
                    {"id": check_id, "service": service, "status": "FAIL", "detail": error}
                )
                continue
            assert check is not None
            check["id"] = check_id
            check["service"] = service
            check["container"] = container
            check["probe_source"] = f"network namespace of {container} (temporary probe container)"
            checks.append(check)

    finished = datetime.now(UTC)
    for check in checks:
        check.setdefault("checked_at", finished.isoformat())
    summary = {
        "pass": sum(item["status"] == "PASS" for item in checks),
        "skip": sum(item["status"] == "SKIP" for item in checks),
        "fail": sum(item["status"] == "FAIL" for item in checks),
        "total": len(checks),
    }
    payload: dict[str, Any] = {
        "suite": "egress-active",
        "started_at": started.isoformat(),
        "finished_at": finished.isoformat(),
        "duration_seconds": round((finished - started).total_seconds(), 3),
        "command": ["python", "scripts/active_egress_tests.py", *(argv or sys.argv[1:])],
        "metadata": _metadata(args.prefix, args.project, services, proxy_name, args.probe_image),
        "checks": checks,
        "summary": summary,
        "status": "failed" if summary["fail"] else "passed",
    }
    log_text = _render_log(payload)
    if args.evidence_dir:
        evidence_dir = Path(args.evidence_dir)
        evidence_dir.mkdir(parents=True, exist_ok=True)
        (evidence_dir / "active-egress.json").write_text(
            json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        (evidence_dir / "active-egress.txt").write_text(log_text, encoding="utf-8")
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        print(log_text, end="")
    return 1 if summary["fail"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
