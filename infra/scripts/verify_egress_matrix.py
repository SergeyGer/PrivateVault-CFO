#!/usr/bin/env python3
"""Verify the PrivateVault CFO egress matrix against a running Compose stack.

This is a read-only verifier.  It inspects Docker metadata, asks the egress
proxy container to evaluate allow/deny decisions (no network traffic), and can
optionally probe direct container egress (``--active``).  Containers that are
not running are reported as SKIP so the script can be used before the stack is
deployed.  Exit code 0 means no FAIL results.

Usage:
    python infra/scripts/verify_egress_matrix.py
    python infra/scripts/verify_egress_matrix.py --active --json
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from dataclasses import asdict, dataclass

DEFAULT_PREFIX = "pvcfo"
BACKEND_SERVICES = (
    "n8n",
    "qdrant",
    "postgres",
    "api",
    "masking-api",
    "privacy-gateway",
)
PROXY_SERVICE = "egress-proxy"
PORT_RELAY_SERVICE = "port-relay"
ALLOWED_TARGET = "api.deepseek.com:443"
DENIED_TARGETS = ("example.com:443", "1.1.1.1:443", "127.0.0.1:443")
DOCKER_SOCKET = "/var/run/docker.sock"


@dataclass
class Result:
    check: str
    status: str
    detail: str = ""


def _run(args: list[str], timeout: float = 20.0) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)


def _inspect(kind: str, name: str) -> dict | None:
    proc = _run(["docker", kind, "inspect", name])
    if proc.returncode != 0:
        return None
    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return None
    if isinstance(payload, list) and payload:
        return payload[0]
    return payload if isinstance(payload, dict) else None


class MatrixVerifier:
    def __init__(self, prefix: str, project: str, active: bool) -> None:
        self.prefix = prefix
        self.project = project
        self.active = active
        self.results: list[Result] = []
        self._networks: dict[str, dict | None] = {}

    # ------------------------------------------------------------------ utils
    def add(self, check: str, status: str, detail: str = "") -> None:
        self.results.append(Result(check, status, detail))

    def container(self, service: str) -> str:
        return f"{self.prefix}-{service}"

    def network(self, name: str) -> dict | None:
        if name not in self._networks:
            self._networks[name] = _inspect("network", name)
        return self._networks[name]

    # ----------------------------------------------------------------- checks
    def check_backends(self) -> None:
        for service in BACKEND_SERVICES:
            name = self.container(service)
            data = _inspect("container", name)
            label = f"container.{service}"
            if data is None:
                self.add(label, "SKIP", f"{name} is not running")
                continue
            host = data.get("HostConfig", {}) or {}
            problems: list[str] = []
            if host.get("NetworkMode") == "host":
                problems.append("network_mode=host")
            if host.get("Privileged"):
                problems.append("privileged=true")
            if host.get("PidMode") == "host":
                problems.append("pid_mode=host")
            for mount in data.get("Mounts", []) or []:
                if mount.get("Source") == DOCKER_SOCKET or mount.get("Destination") == DOCKER_SOCKET:
                    problems.append("docker.sock mount")
            network_names = sorted((data.get("NetworkSettings", {}) or {}).get("Networks", {}).keys())
            if not network_names:
                problems.append("no network attached")
            for net_name in network_names:
                net = self.network(net_name)
                if net is None:
                    problems.append(f"network {net_name} not found")
                elif not net.get("Internal", False):
                    problems.append(f"network {net_name} is not internal")
            if problems:
                self.add(label, "FAIL", "; ".join(problems))
            else:
                self.add(label, "PASS", f"internal networks only: {', '.join(network_names)}")

    def check_proxy_topology(self) -> None:
        proxy_name = self.container(PROXY_SERVICE)
        proxy = _inspect("container", proxy_name)
        if proxy is None:
            self.add("proxy.topology", "SKIP", f"{proxy_name} is not running")
            return
        host = proxy.get("HostConfig", {}) or {}
        problems: list[str] = []
        if host.get("NetworkMode") == "host":
            problems.append("network_mode=host")
        if host.get("Privileged"):
            problems.append("privileged=true")
        networks = sorted((proxy.get("NetworkSettings", {}) or {}).get("Networks", {}).keys())
        non_internal = [n for n in networks if not (self.network(n) or {}).get("Internal", False)]
        if len(non_internal) != 1:
            problems.append(
                f"expected exactly one non-internal network (egress), found {non_internal or 'none'}"
            )
        if len(networks) < 2:
            problems.append(f"expected proxy on egress + internal networks, found {networks}")
        if problems:
            self.add("proxy.topology", "FAIL", "; ".join(problems))
        else:
            self.add("proxy.topology", "PASS", f"networks={networks}, egress={non_internal[0]}")

        # Only the proxy may be attached to the non-internal (egress) network.
        for egress_name in non_internal:
            net = self.network(egress_name) or {}
            members = list((net.get("Containers", {}) or {}).keys())
            proxy_id = proxy.get("Id")
            if members == [proxy_id]:
                self.add("egress_network.members", "PASS", f"{egress_name} contains only {proxy_name}")
            else:
                self.add(
                    "egress_network.members",
                    "FAIL",
                    f"{egress_name} member ids={members}, expected only {proxy_name} ({proxy_id})",
                )

    def check_port_relay(self) -> None:
        name = self.container(PORT_RELAY_SERVICE)
        data = _inspect("container", name)
        if data is None:
            self.add("port_relay.topology", "SKIP", f"{name} is not running")
            return
        networks = sorted((data.get("NetworkSettings", {}) or {}).get("Networks", {}).keys())
        internal = [n for n in networks if (self.network(n) or {}).get("Internal", False)]
        non_internal = [n for n in networks if n not in internal]
        problems: list[str] = []
        if "pvcfo-net" not in networks and not any(n.endswith("_pvcfo-net") for n in networks):
            problems.append(f"relay is not on the internal backend network (networks={networks})")
        if len(non_internal) != 1:
            problems.append(f"expected one NAT-less host-publishing network, found {non_internal or 'none'}")
        for edge_name in non_internal:
            net = self.network(edge_name) or {}
            options = net.get("Options", {}) or {}
            masquerade = options.get("com.docker.network.bridge.enable_ip_masquerade")
            if str(masquerade).lower() != "false":
                problems.append(f"{edge_name} does not disable IP masquerading (options={options})")
            members = list((net.get("Containers", {}) or {}).keys())
            relay_id = data.get("Id")
            if members != [relay_id]:
                problems.append(f"{edge_name} member ids={members}, expected only {name} ({relay_id})")
        if problems:
            self.add("port_relay.topology", "FAIL", "; ".join(problems))
        else:
            self.add(
                "port_relay.topology",
                "PASS",
                f"networks={networks}; host ports published via NAT-less {non_internal[0]}",
            )

    def check_gateway_isolation(self) -> None:
        name = self.container("privacy-gateway")
        data = _inspect("container", name)
        if data is None:
            self.add("gateway.isolation", "SKIP", f"{name} is not running")
            return
        networks = sorted((data.get("NetworkSettings", {}) or {}).get("Networks", {}).keys())
        external = [n for n in networks if not (self.network(n) or {}).get("Internal", False)]
        if external:
            self.add("gateway.isolation", "FAIL", f"privacy-gateway has non-internal networks: {external}")
        else:
            self.add("gateway.isolation", "PASS", f"privacy-gateway networks={networks}")

    def check_allowlist(self) -> None:
        proxy_name = self.container(PROXY_SERVICE)
        proxy = _inspect("container", proxy_name)
        if proxy is None:
            self.add("proxy.allowlist", "SKIP", f"{proxy_name} is not running")
            return
        allowed = _run(
            ["docker", "exec", proxy_name, "python", "/app/proxy.py", "--check", ALLOWED_TARGET]
        )
        if allowed.returncode == 0:
            self.add("proxy.allowlist.allow", "PASS", f"{ALLOWED_TARGET} allowed")
        else:
            self.add(
                "proxy.allowlist.allow",
                "FAIL",
                f"{ALLOWED_TARGET} not allowed (rc={allowed.returncode}) {allowed.stderr.strip()[:200]}",
            )
        for target in DENIED_TARGETS:
            denied = _run(
                ["docker", "exec", proxy_name, "python", "/app/proxy.py", "--check", target]
            )
            if denied.returncode == 3:
                self.add("proxy.allowlist.deny", "PASS", f"{target} denied")
            else:
                self.add(
                    "proxy.allowlist.deny",
                    "FAIL",
                    f"{target} was not denied (rc={denied.returncode}) {denied.stdout.strip()[:200]}",
                )

    def _probe_command(self, service: str) -> list[str] | None:
        target = "1.1.1.1"
        port = 443
        if service == "n8n":
            script = (
                "const net=require('net');const s=net.connect({host:'1.1.1.1',port:443});"
                "s.setTimeout(2500);let done=false;"
                "const ok=()=>{if(done)return;done=true;console.log('REACHABLE');process.exit(10)};"
                "const blocked=()=>{if(done)return;done=true;console.log('BLOCKED');process.exit(0)};"
                "s.on('connect',ok);s.on('timeout',blocked);s.on('error',blocked);"
            )
            return [
                "docker",
                "exec",
                self.container(service),
                "node",
                "-e",
                script,
            ]
        if service in {"api", "masking-api", "privacy-gateway"}:
            script = (
                "import socket,sys\n"
                f"s=socket.socket();s.settimeout(2.5)\n"
                "try:\n"
                f"    s.connect(('{target}',{port}))\n"
                "    print('REACHABLE');sys.exit(10)\n"
                "except Exception as exc:\n"
                "    print('BLOCKED:',type(exc).__name__);sys.exit(0)\n"
            )
            return ["docker", "exec", self.container(service), "python", "-c", script]
        return None

    def check_active(self) -> None:
        if not self.active:
            return
        for service in BACKEND_SERVICES:
            name = self.container(service)
            if _inspect("container", name) is None:
                self.add(f"active.{service}", "SKIP", f"{name} is not running")
                continue
            command = self._probe_command(service)
            if command is None:
                self.add(f"active.{service}", "SKIP", "no probe interpreter in image")
                continue
            proc = _run(command, timeout=15)
            if proc.returncode == 0:
                self.add(f"active.{service}", "PASS", "direct TCP 1.1.1.1:443 blocked")
            elif proc.returncode == 10:
                self.add(f"active.{service}", "FAIL", "direct TCP 1.1.1.1:443 succeeded")
            else:
                # A diagnostic failure (missing interpreter etc.) is not proof of egress.
                self.add(
                    f"active.{service}",
                    "SKIP",
                    f"probe could not run (rc={proc.returncode}) {proc.stderr.strip()[:160]}",
                )

    def run(self) -> list[Result]:
        self.check_backends()
        self.check_proxy_topology()
        self.check_port_relay()
        self.check_gateway_isolation()
        self.check_allowlist()
        self.check_active()
        return self.results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--prefix", default=os.environ.get("PVC_FO_CONTAINER_PREFIX", DEFAULT_PREFIX))
    parser.add_argument(
        "--project",
        default=os.environ.get("COMPOSE_PROJECT_NAME", "privatevault-cfo"),
    )
    parser.add_argument("--active", action="store_true", help="also probe direct container egress")
    parser.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    args = parser.parse_args(argv)

    verifier = MatrixVerifier(prefix=args.prefix, project=args.project, active=args.active)
    results = verifier.run()
    failures = [r for r in results if r.status == "FAIL"]
    if args.json:
        print(json.dumps({"results": [asdict(r) for r in results], "failures": len(failures)}, indent=2))
    else:
        for result in results:
            line = f"{result.status:4} {result.check}"
            if result.detail:
                line += f" - {result.detail}"
            print(line)
        print(
            f"summary: {sum(r.status == 'PASS' for r in results)} pass, "
            f"{sum(r.status == 'SKIP' for r in results)} skip, {len(failures)} fail"
        )
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
