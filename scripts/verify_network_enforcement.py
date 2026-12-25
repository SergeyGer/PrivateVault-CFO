#!/usr/bin/env python3
"""Verify deployment-specific network enforcement and write rc evidence.

Reads the running Compose stack and the isolated egress-lab results.  It does
not modify Docker networks, container configuration or host firewall rules.
Only selected non-secret environment fields are copied into evidence.

Outputs (under ``evidence/<release>/security`` by default):

* ``deployment_config.json`` — topology, allowlists, loopback boundaries and
  host-firewall observation.
* ``network_enforcement.json`` — aggregate verdict used by the acceptance
  matrix, including active egress, redirect lab and isolated nftables-netns
  results if their JSON files already exist.

Exit codes: 0 pass, 1 fail.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RELEASE = "v1.0.0-rc.4"
DEFAULT_OUTPUT_DIR = ROOT / "evidence" / RELEASE / "security"
DEFAULT_COMPOSE_FILES = ("docker-compose.yml", "docker-compose.hybrid.yml")
DEFAULT_PROJECT = "privatevault-cfo"

BACKEND_SERVICES = ("api", "masking-api", "privacy-gateway", "postgres", "qdrant", "n8n")
EXPECTED_PROXY_NETWORKS = {"egress-net", "pvcfo-net"}
EXPECTED_RELAY_NETWORKS = {"pvcfo-net", "pvcfo-edge"}
EXPECTED_BACKEND_NETWORKS = {"pvcfo-net"}
LOOPBACK_PORTS = (8000, 8001, 8002, 5678, 6333)
SELECTED_ENV: dict[str, tuple[str, ...]] = {
    "api": (
        "PVC_FO_CLOUD_PROVIDER",
        "PVC_FO_CLOUD_MODEL",
        "PVC_FO_LIVE_CLOUD_ENABLED",
        "PVC_FO_MARKET_PROVIDER",
        "PVC_FO_MARKET_PROXY_URL",
        "PVC_FO_HYBRID_ENABLED",
    ),
    "egress-proxy": (
        "PVC_FO_EGRESS_ALLOWLIST",
        "PVC_FO_EGRESS_ALLOWLIST_EXTRA",
        "PVC_FO_EGRESS_SOURCE_ALLOWLIST",
    ),
    "masking-api": (
        "PVC_FO_CLOUD_PROVIDER",
        "PVC_FO_CLOUD_MODEL",
        "PVC_FO_LIVE_CLOUD_ENABLED",
        "PVC_FO_MARKET_PROVIDER",
    ),
    "privacy-gateway": (
        "PVC_FO_CLOUD_PROVIDER",
        "PVC_FO_CLOUD_MODEL",
        "PVC_FO_LIVE_CLOUD_ENABLED",
        "PVC_FO_MARKET_PROVIDER",
        "PVC_FO_EGRESS_PROXY_URL",
        "PVC_FO_OPENROUTER_MODEL_ALLOWLIST",
        "PVC_FO_OPENROUTER_PROVIDER_ALLOWLIST",
        "PVC_FO_OPENROUTER_ZDR",
        "PVC_FO_OPENROUTER_DATA_COLLECTION",
        "PVC_FO_OPENROUTER_PROMPT_LOGGING",
        "PVC_FO_OPENROUTER_SAFETY_RETENTION",
        "PVC_FO_OPENROUTER_STRUCTURED_OUTPUTS",
    ),
}
DENIED_TARGETS = (
    "example.com:443",
    "1.1.1.1:443",
    "[2606:4700:4700::1111]:443",
    "127.0.0.1:443",
)
EXPECTED_SOURCE_ALLOWLIST = [
    "pvcfo-privacy-gateway",
    "pvcfo-api",
    "pvcfo-market-data",
]


def _run(args: list[str], *, timeout: float = 60.0) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)
    except FileNotFoundError as exc:
        return subprocess.CompletedProcess(args, 127, "", str(exc))


def _docker_json(args: list[str]) -> Any:
    proc = _run(["docker", *args])
    if proc.returncode != 0:
        raise RuntimeError(f"docker {' '.join(args[:2])} failed: {proc.stderr[:200]}")
    return json.loads(proc.stdout)


def _split(value: str | None) -> list[str]:
    return [item.strip() for item in str(value or "").split(",") if item.strip()]


def _short(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()[:300]


def _compose_config(compose_files: tuple[str, ...]) -> dict[str, Any]:
    args = ["docker", "compose"]
    for compose_file in compose_files:
        args.extend(["-f", compose_file])
    args.extend(["config", "--format", "json"])
    proc = _run(args)
    if proc.returncode != 0:
        raise RuntimeError(f"docker compose config failed: {proc.stderr[:200]}")
    return json.loads(proc.stdout)


def _project_containers(project: str) -> list[str]:
    proc = _run(
        [
            "docker",
            "ps",
            "--filter",
            f"label=com.docker.compose.project={project}",
            "--format",
            "{{.Names}}",
        ]
    )
    return sorted(name.strip() for name in proc.stdout.splitlines() if name.strip())


def _inspect_containers(names: list[str], compose: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for name in names:
        payload = _docker_json(["inspect", name])[0]
        labels = (payload.get("Config") or {}).get("Labels") or {}
        env_items = (payload.get("Config") or {}).get("Env") or []
        service = labels.get("com.docker.compose.service") or ""
        selected: dict[str, str] = {}
        wanted = SELECTED_ENV.get(service, ())
        for item in env_items:
            if "=" not in item:
                continue
            key, value = item.split("=", 1)
            if key in wanted:
                selected[key] = value
        networks = sorted(((payload.get("NetworkSettings") or {}).get("Networks") or {}).keys())
        result[name] = {
            "container": name,
            "compose_service": service,
            "compose_config_files": labels.get("com.docker.compose.project.config_files"),
            "image": (payload.get("Config") or {}).get("Image"),
            "networks": networks,
            "selected_env": selected,
            "privileged": bool((payload.get("HostConfig") or {}).get("Privileged")),
            "network_mode": (payload.get("HostConfig") or {}).get("NetworkMode"),
            "pid_mode": (payload.get("HostConfig") or {}).get("PidMode"),
            "published_ports": _published_ports(payload),
            "mounts": [
                {
                    "type": mount.get("Type"),
                    "destination": mount.get("Destination"),
                    "source": mount.get("Source"),
                }
                for mount in (payload.get("Mounts") or [])
            ],
        }
    return result


def _published_ports(payload: dict[str, Any]) -> list[dict[str, Any]]:
    bindings = (payload.get("HostConfig") or {}).get("PortBindings") or {}
    published: list[dict[str, Any]] = []
    for container_port, entries in bindings.items():
        for entry in entries or []:
            published.append(
                {
                    "container_port": container_port,
                    "host_ip": entry.get("HostIp"),
                    "host_port": entry.get("HostPort"),
                }
            )
    return published


def _network_evidence(project: str, compose_networks: list[str]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for network in compose_networks:
        name = f"{project}_{network}"
        payload = _docker_json(["network", "inspect", name])[0]
        result[name] = {
            "name": name,
            "internal": bool(payload.get("Internal")),
            "driver": payload.get("Driver"),
            "options": payload.get("Options") or {},
            "containers": sorted(
                (payload.get("Containers") or {}).values(),
                key=lambda item: str(item.get("Name")),
            ),
            "container_names": sorted(
                str(item.get("Name")) for item in (payload.get("Containers") or {}).values()
            ),
        }
    return result


def _loopback_observation(ports: tuple[int, ...] = LOOPBACK_PORTS) -> dict[str, Any]:
    proc = _run(["ss", "-ltn"])
    if proc.returncode != 0:
        return {"available": False, "all_loopback": None, "listeners": [], "error": proc.stderr[:200]}
    listeners: list[dict[str, Any]] = []
    for line in proc.stdout.splitlines():
        fields = line.split()
        if len(fields) < 4:
            continue
        local = fields[3]
        match = re.match(r"^\[?([^\]]*)\]?:(\d+)$", local)
        if not match:
            continue
        host, port = match.group(1), int(match.group(2))
        if port in ports:
            listeners.append({"address": host, "port": port, "loopback": host in {"127.0.0.1", "::1", "localhost"}})
    return {
        "available": True,
        "checked_ports": list(ports),
        "listeners": sorted(listeners, key=lambda item: (item["port"], item["address"])),
        "all_loopback": bool(listeners) and all(item["loopback"] for item in listeners),
    }


def _host_firewall() -> dict[str, Any]:
    proc = _run(["nft", "list", "table", "inet", "pvcfo_egress"])
    forward = _run(["sysctl", "-n", "net.ipv4.ip_forward"])
    applied = proc.returncode == 0
    return {
        "applied": applied,
        "table": "inet pvcfo_egress",
        "evidence": "nft list table inet pvcfo_egress returned 0 (table present)"
        if applied
        else "nft list table inet pvcfo_egress returned non-zero (table absent)",
        "net_ipv4_ip_forward": forward.stdout.strip() or None,
        "host_changes_performed": False,
        "owner_approval_required": True,
        "owner_approval_granted": False,
        "rollback_plan": "sudo ./infra/firewall/remove.sh; then verify nft list table inet pvcfo_egress is non-zero",
        "note": "Host firewall is optional and intentionally not applied on the shared VPS; Docker network isolation and the egress proxy allowlist/source restriction are the active controls.",
    }


def _egress_evidence(output_dir: Path) -> dict[str, Any]:
    evidence_dir = output_dir / "egress"
    result: dict[str, Any] = {}
    for name in ("active-verifier.json", "redirect-lab.json", "firewall-isolated.json"):
        path = evidence_dir / name
        if not path.is_file():
            result[name] = {"present": False}
            continue
        payload = json.loads(path.read_text(encoding="utf-8"))
        item: dict[str, Any] = {"present": True, "path": f"egress/{name}"}
        if name == "active-verifier.json":
            results = payload.get("results") or []
            item.update(
                {
                    "checks": len(results),
                    "failures": int(payload.get("failures") or 0),
                    "pass": sum(1 for row in results if row.get("status") == "PASS"),
                    "fail": sum(1 for row in results if row.get("status") == "FAIL"),
                }
            )
        else:
            summary = payload.get("summary") or {}
            item.update(
                {
                    "checks": int(summary.get("total") or 0),
                    "failures": int(summary.get("fail") or 0),
                    "pass": int(summary.get("pass") or 0),
                    "skip": int(summary.get("skip") or 0),
                }
            )
        result[name] = item
    return result


def _checks(
    compose: dict[str, Any],
    containers: dict[str, Any],
    networks: dict[str, Any],
    loopback: dict[str, Any],
    host_firewall: dict[str, Any],
    project: str,
) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []

    def short_network(name: str) -> str:
        return name.removeprefix(project + "_")

    def add(name: str, ok: bool, detail: str) -> None:
        checks.append({"check": name, "status": "PASS" if ok else "FAIL", "detail": detail})

    services = compose.get("services") or {}
    compose_networks = compose.get("networks") or {}
    add("compose.pvcfo-net internal", bool((compose_networks.get("pvcfo-net") or {}).get("internal")), "pvcfo-net internal flag")
    add("compose.egress-net non-internal", not bool((compose_networks.get("egress-net") or {}).get("internal")), "egress-net is not internal")
    edge = compose_networks.get("pvcfo-edge") or {}
    add(
        "compose.pvcfo-edge no masquerade",
        (edge.get("driver_opts") or {}).get("com.docker.network.bridge.enable_ip_masquerade") == "false",
        "pvcfo-edge masquerade disabled",
    )

    backend_names: list[str] = []
    for service in BACKEND_SERVICES:
        container = next(
            (name for name, item in containers.items() if item.get("compose_service") == service),
            None,
        )
        if container is None:
            add(f"compose.service.{service}", False, "service container missing")
            continue
        backend_names.append(container)
        actual = {short_network(name) for name in (containers[container].get("networks") or [])}
        add(f"container.{service}.internal_only", actual == EXPECTED_BACKEND_NETWORKS, f"networks={sorted(actual)}")
        compose_service_networks = set(((services.get(service) or {}).get("networks") or {}).keys())
        add(
            f"compose.service.{service}.networks",
            compose_service_networks == EXPECTED_BACKEND_NETWORKS,
            f"compose networks={sorted(compose_service_networks)}",
        )

    proxy = next((name for name, item in containers.items() if item.get("compose_service") == "egress-proxy"), None)
    relay = next((name for name, item in containers.items() if item.get("compose_service") == "port-relay"), None)
    if proxy is None:
        add("container.egress-proxy", False, "egress-proxy missing")
    else:
        proxy_actual = {short_network(name) for name in (containers[proxy].get("networks") or [])}
        add(
            "container.egress-proxy.networks",
            proxy_actual == EXPECTED_PROXY_NETWORKS,
            f"networks={sorted(proxy_actual)}",
        )
    if relay is None:
        add("container.port-relay", False, "port-relay missing")
    else:
        relay_actual = {short_network(name) for name in (containers[relay].get("networks") or [])}
        add(
            "container.port-relay.networks",
            relay_actual == EXPECTED_RELAY_NETWORKS,
            f"networks={sorted(relay_actual)}",
        )
        relay_ports = containers[relay].get("published_ports") or []
        add(
            "container.port-relay.loopback_ports",
            bool(relay_ports) and all(item.get("host_ip") == "127.0.0.1" for item in relay_ports),
            f"published={[(item.get('host_ip'), item.get('host_port')) for item in relay_ports]}",
        )

    other_publishers = {
        name: item.get("published_ports")
        for name, item in containers.items()
        if name != relay and item.get("published_ports")
    }
    add("ports.only_port_relay_publishes", not other_publishers, f"other_publishers={other_publishers}")
    add("ports.host_listeners_loopback", bool(loopback.get("all_loopback")), f"listeners={loopback.get('listeners')}")

    forbidden_privileged = [name for name, item in containers.items() if item.get("privileged")]
    forbidden_host_network = [
        name
        for name, item in containers.items()
        if item.get("network_mode") in {"host", "service", "container"} or str(item.get("network_mode", "")).startswith(("service:", "container:"))
    ]
    forbidden_host_pid = [name for name, item in containers.items() if item.get("pid_mode") == "host"]
    forbidden_docker_sock = [
        name
        for name, item in containers.items()
        if any("docker.sock" in str(mount.get("source") or "") for mount in item.get("mounts") or [])
    ]
    add("containers.no_privileged", not forbidden_privileged, f"privileged={forbidden_privileged}")
    add("containers.no_host_network", not forbidden_host_network, f"host_network={forbidden_host_network}")
    add("containers.no_host_pid", not forbidden_host_pid, f"host_pid={forbidden_host_pid}")
    add("containers.no_docker_sock", not forbidden_docker_sock, f"docker_sock={forbidden_docker_sock}")

    proxy_name = next((name for name, item in containers.items() if item.get("compose_service") == "egress-proxy"), None)
    proxy_env = (containers.get(proxy_name) or {}).get("selected_env") or {}
    allowlist = _split(proxy_env.get("PVC_FO_EGRESS_ALLOWLIST")) + _split(proxy_env.get("PVC_FO_EGRESS_ALLOWLIST_EXTRA"))
    allowed_targets = sorted(f"{host}:443" for host in allowlist)
    add("proxy.allowlisted_targets", allowed_targets == ["api.deepseek.com:443", "openrouter.ai:443", "www.ecb.europa.eu:443"], f"targets={allowed_targets}")
    sources = _split(proxy_env.get("PVC_FO_EGRESS_SOURCE_ALLOWLIST"))
    add("proxy.source_allowlist", sources == EXPECTED_SOURCE_ALLOWLIST, f"sources={sources}")

    gateway = next((name for name, item in containers.items() if item.get("compose_service") == "privacy-gateway"), None)
    gateway_env = (containers.get(gateway) or {}).get("selected_env") or {}
    add("gateway.model_allowlist", gateway_env.get("PVC_FO_OPENROUTER_MODEL_ALLOWLIST") == "openai/gpt-4.1-mini,openai/gpt-4.1-nano", f"value={gateway_env.get('PVC_FO_OPENROUTER_MODEL_ALLOWLIST')}")
    add("gateway.provider_allowlist", gateway_env.get("PVC_FO_OPENROUTER_PROVIDER_ALLOWLIST") == "azure", f"value={gateway_env.get('PVC_FO_OPENROUTER_PROVIDER_ALLOWLIST')}")
    add("gateway.zdr", gateway_env.get("PVC_FO_OPENROUTER_ZDR") == "true", f"value={gateway_env.get('PVC_FO_OPENROUTER_ZDR')}")
    add("gateway.data_collection", gateway_env.get("PVC_FO_OPENROUTER_DATA_COLLECTION") == "deny", f"value={gateway_env.get('PVC_FO_OPENROUTER_DATA_COLLECTION')}")
    add("gateway.safety_retention", gateway_env.get("PVC_FO_OPENROUTER_SAFETY_RETENTION") == "false", f"value={gateway_env.get('PVC_FO_OPENROUTER_SAFETY_RETENTION')}")
    add("gateway.prompt_logging", gateway_env.get("PVC_FO_OPENROUTER_PROMPT_LOGGING") == "false", f"value={gateway_env.get('PVC_FO_OPENROUTER_PROMPT_LOGGING')}")
    add("gateway.egress_proxy", gateway_env.get("PVC_FO_EGRESS_PROXY_URL") == "http://egress-proxy:3128", f"value={gateway_env.get('PVC_FO_EGRESS_PROXY_URL')}")

    egress_net = next((data for name, data in networks.items() if name.endswith("_egress-net")), {})
    edge_net = next((data for name, data in networks.items() if name.endswith("_pvcfo-edge")), {})
    add("network.egress_members", egress_net.get("container_names") == ["pvcfo-egress-proxy"], f"members={egress_net.get('container_names')}")
    add("network.edge_members", edge_net.get("container_names") == ["pvcfo-port-relay"], f"members={edge_net.get('container_names')}")
    add("host_firewall.not_applied", host_firewall.get("applied") is False, host_firewall.get("evidence"))
    return checks


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", default=RELEASE)
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR))
    parser.add_argument("--project", default=DEFAULT_PROJECT)
    parser.add_argument("--compose-file", action="append", default=None)
    args = parser.parse_args(argv)
    compose_files = tuple(args.compose_file or DEFAULT_COMPOSE_FILES)
    output_dir = Path(args.output_dir)
    compose = _compose_config(compose_files)
    container_names = _project_containers(args.project)
    containers = _inspect_containers(container_names, compose)
    compose_networks = sorted((compose.get("networks") or {}).keys())
    networks = _network_evidence(args.project, compose_networks)
    loopback = _loopback_observation()
    host_firewall = _host_firewall()
    egress = _egress_evidence(output_dir)
    checks = _checks(compose, containers, networks, loopback, host_firewall, args.project)
    failure_checks = [item for item in checks if item["status"] != "PASS"]
    egress_ok = all(
        item.get("present") and item.get("failures") == 0
        for item in egress.values()
    )
    status = "PASS" if not failure_checks and egress_ok else "FAIL"
    proxy = next((item for item in containers.values() if item.get("compose_service") == "egress-proxy"), {})
    proxy_env = proxy.get("selected_env") or {}
    allowlist = _split(proxy_env.get("PVC_FO_EGRESS_ALLOWLIST")) + _split(proxy_env.get("PVC_FO_EGRESS_ALLOWLIST_EXTRA"))
    gateway = next((item for item in containers.values() if item.get("compose_service") == "privacy-gateway"), {})
    gateway_env = gateway.get("selected_env") or {}
    generated_at = datetime.now(UTC).isoformat()
    deployment = {
        "schema_version": "1.0",
        "release": args.release,
        "generated_at": generated_at,
        "compose_files": list(compose_files),
        "compose_project": args.project,
        "containers": containers,
        "networks": networks,
        "loopback_boundaries": loopback,
        "host_firewall": host_firewall,
        "checks": {
            "allowlisted_targets": sorted(f"{host}:443" for host in allowlist),
            "denied_targets": list(DENIED_TARGETS),
            "source_allowlist_matches_expected": _split(proxy_env.get("PVC_FO_EGRESS_SOURCE_ALLOWLIST")) == EXPECTED_SOURCE_ALLOWLIST,
            "gateway_allowlists": gateway_env.get("PVC_FO_OPENROUTER_MODEL_ALLOWLIST"),
            "gateway_provider_allowlist": gateway_env.get("PVC_FO_OPENROUTER_PROVIDER_ALLOWLIST"),
            "gateway_request_zdr": gateway_env.get("PVC_FO_OPENROUTER_ZDR"),
            "gateway_data_collection": gateway_env.get("PVC_FO_OPENROUTER_DATA_COLLECTION"),
            "gateway_safety_retention": gateway_env.get("PVC_FO_OPENROUTER_SAFETY_RETENTION"),
            "gateway_prompt_logging": gateway_env.get("PVC_FO_OPENROUTER_PROMPT_LOGGING"),
        },
        "egress_evidence": egress,
        "verification_checks": checks,
    }
    _write_json(output_dir / "deployment_config.json", deployment)
    network = {
        "schema_version": "1.0",
        "release": args.release,
        "generated_at": generated_at,
        "status": status,
        "verdict": "pass" if status == "PASS" else "fail",
        "reason": (
            "Deployment-specific network enforcement verified: backend containers are internal-only, "
            "only egress-proxy reaches the non-internal egress network, port-relay exposes loopback-only "
            "ports through a non-masqueraded edge network, proxy destination/source allowlists and gateway "
            "OpenRouter restrictions match the release, and the active/isolated egress suites pass. "
            "The optional host firewall is intentionally not applied and no host firewall change was made."
            if status == "PASS"
            else "One or more deployment-specific network-enforcement checks failed; see deployment_config.json."
        ),
        "host_firewall": host_firewall,
        "compose_release_config": {
            "compose_files": list(compose_files),
            "compose_project": args.project,
            "internal_backend_network": "pvcfo-net",
            "egress_network": "egress-net",
            "edge_network": "pvcfo-edge",
            "loopback_boundaries": loopback,
            "allowlisted_targets": sorted(f"{host}:443" for host in allowlist),
            "denied_targets": list(DENIED_TARGETS),
            "source_allowlist": _split(proxy_env.get("PVC_FO_EGRESS_SOURCE_ALLOWLIST")),
            "gateway_allowlists": gateway_env.get("PVC_FO_OPENROUTER_MODEL_ALLOWLIST"),
            "gateway_provider_allowlist": gateway_env.get("PVC_FO_OPENROUTER_PROVIDER_ALLOWLIST"),
            "gateway_request_zdr": gateway_env.get("PVC_FO_OPENROUTER_ZDR"),
            "gateway_data_collection": gateway_env.get("PVC_FO_OPENROUTER_DATA_COLLECTION"),
            "gateway_safety_retention": gateway_env.get("PVC_FO_OPENROUTER_SAFETY_RETENTION"),
            "gateway_prompt_logging": gateway_env.get("PVC_FO_OPENROUTER_PROMPT_LOGGING"),
            "verification_checks": checks,
            "deployment_config": "deployment_config.json",
        },
        "active_egress": egress.get("active-verifier.json"),
        "egress": egress.get("active-verifier.json"),
        "isolated_netns": egress.get("firewall-isolated.json"),
        "firewall_isolated": egress.get("firewall-isolated.json"),
        "redirect_lab": egress.get("redirect-lab.json"),
        "owner_actions": [
            "No host/global firewall change is approved or applied in rc.4.",
            "Before applying infra/firewall on any host, obtain explicit owner approval, review ./infra/firewall/apply.sh --print, run --check, and record the tested rollback command sudo ./infra/firewall/remove.sh.",
            "Re-run this verifier and verify_egress_matrix.py --active after any network, proxy or firewall change.",
        ],
        "limitations": [
            "The host firewall is not applied on the shared VPS; container network isolation and the proxy allowlist/source restriction are the active controls.",
            "Proxy destination control is hostname allowlisting at connect time; DNS rebinding/pinning is not addressed and a compromised egress-proxy is a full egress bypass.",
            "Source restriction uses Docker reverse-DNS labels; allowed gateway and market API share one destination allowlist.",
            "Docker DNS and host-process channels are outside container-level controls; IPv6 container egress is blocked, not proxied.",
            "This verifier is read-only with respect to Docker and host firewall state; it records the observation rather than changing enforcement.",
        ],
    }
    _write_json(output_dir / "network_enforcement.json", network)
    print(
        json.dumps(
            {
                "status": status,
                "checks_failed": len(failure_checks),
                "egress_ok": egress_ok,
                "active_checks": (egress.get("active-verifier.json") or {}).get("checks"),
                "firewall_isolated_checks": (egress.get("firewall-isolated.json") or {}).get("checks"),
                "redirect_lab_checks": (egress.get("redirect-lab.json") or {}).get("checks"),
                "host_firewall_applied": host_firewall.get("applied"),
                "deployment_config": str(output_dir / "deployment_config.json"),
                "network_enforcement": str(output_dir / "network_enforcement.json"),
                "failed": failure_checks,
            },
            indent=2,
        )
    )
    return 0 if status == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
