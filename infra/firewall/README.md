# Egress containment (Linux host firewall)

PrivateVault CFO layers three controls so that only the privacy gateway can
reach a cloud provider, and only through an allowlisted proxy:

1. **Network topology (always on, Compose).** `pvcfo-net` is an `internal`
   Docker bridge. The API, masking API, n8n, Qdrant, PostgreSQL, the privacy
   gateway and (in hybrid/test) the egress proxy attach only to it and
   therefore have no route to the internet. Docker cannot publish ports from
   an internal-only network, so localhost UI/API/n8n/Qdrant ports are exposed
   by a tiny `port-relay` container. The relay joins `pvcfo-net` and
   `pvcfo-edge`, a non-internal bridge with **IP masquerading disabled**; it
   can reach the services but has no NATed internet egress. Only the
   `egress-proxy` joins the masqueraded `egress-net`.
2. **Application allowlist and source restriction (always on).** 
   `infra/egress-proxy/proxy.py` accepts `CONNECT` only for hosts in the
   effective allowlist (`PVC_FO_EGRESS_ALLOWLIST` plus
   `PVC_FO_EGRESS_ALLOWLIST_EXTRA`). Provider/policy destinations default to
   `api.deepseek.com,openrouter.ai`; the public market host
   `www.ecb.europa.eu` is added through the extra variable. IP literals are
   denied unless explicitly allowlisted, non-global resolved upstreams are
   rejected, and plain HTTP forwarding is refused. Compose also restricts
   sources by reverse-DNS container label to the privacy gateway, API (market
   adapter) and a future market-data sidecar. The privacy gateway sets
   `PVC_FO_EGRESS_PROXY_URL=http://egress-proxy:3128`; the hybrid API sets
   `PVC_FO_MARKET_PROXY_URL=http://egress-proxy:3128`.
3. **Host firewall (optional, documented here, not applied by tooling).**
   `nftables.conf` drops new forwarded connections from Docker bridge
   interfaces to public destinations except from the dedicated egress-proxy
   network. It defends against a container accidentally getting a route to
   the internet (for example a second network or a Docker default-gateway
   change). It is a host-level backstop, not a replacement for controls 1-2.

## Files

| File | Purpose |
| --- | --- |
| `nftables.conf` | nftables template; `@EGRESS_SUBNET@` is replaced by `apply.sh`. |
| `apply.sh` | Auto-detects (or takes) the egress network CIDR, validates with `nft -c`, then creates only the `inet pvcfo_egress` table. Supports `--print`/`--check`. |
| `remove.sh` | Deletes the `inet pvcfo_egress` table. |
| `test_isolated.py` | Exercises the rendered template in temporary network namespaces only (deny unlisted source, allow egress subnet); verifies the host table and `net.ipv4.ip_forward` are unchanged. |
| `../scripts/verify_egress_matrix.py` | Checks the running topology (internal backend, proxy-only egress network, NAT-less port-relay edge), proxy allow/deny decisions, no host networking/privileged containers/Docker socket mounts, and (with `--active`) the full active suite (direct egress, DNS, IPv4/IPv6, proxy allow/deny, source restriction). |
| `../scripts/run_isolated_egress_lab.py` | Isolated redirect/private-upstream lab: controlled redirector, lab proxy and probe on separate lab networks. |

## Applying (not done by `make`/Compose)

Only run this on the dedicated Linux host that runs the Compose stack. Review
the rendered rules first:

```bash
bash -n infra/firewall/apply.sh infra/firewall/remove.sh
# Start hybrid or test stack so the egress network exists, then:
./infra/firewall/apply.sh --print
sudo ./infra/firewall/apply.sh --check
sudo ./infra/firewall/apply.sh
./infra/scripts/verify_egress_matrix.py --active
```

If auto-detection cannot find the network, pass the CIDR explicitly:

```bash
sudo PVC_FO_EGRESS_SUBNET=172.30.0.0/24 ./infra/firewall/apply.sh
```

Rollback: `sudo ./infra/firewall/remove.sh`. The rules use their own table and
priority (-10), so Docker's tables are not modified.

The firewall is **not applied on the shared development VPS**. Docker network
isolation and the application allowlist are the enforcement there. The
template is exercised safely by `test_isolated.py` in temporary network
namespaces (requires root/CAP_NET_ADMIN; it prints `NOT_RUN` otherwise):

```bash
.venv/bin/python infra/firewall/test_isolated.py --json
```

The rc.2 active evidence records 8/8 isolated firewall checks passing while
the host table stayed absent. CI may not have CAP_NET_ADMIN; the script then
reports `NOT_RUN` rather than modifying host rules.

## What the rules do

* Return/established traffic is accepted.
* New forwarded traffic whose IPv4 source is in `@EGRESS_SUBNET@` is accepted.
  That subnet belongs to `egress-net`, which only `egress-proxy` joins. The
  port-relay's `pvcfo-edge` subnet is not in the set; its masquerading is
  disabled, so it has no NATed egress and would be dropped by these rules.
* New forwarded traffic from any Docker bridge (`iifname "br-*"`) to a
  non-private IPv4 destination is dropped. Private destinations (RFC1918,
  loopback, link-local, multicast) stay reachable for host/Docker plumbing.
* New forwarded IPv6 traffic from Docker bridges to non-private destinations is
  dropped unconditionally; only IPv4 egress through the proxy is supported.
* The chain runs at priority -10, before Docker's own `forward` rules.

## Verification matrix (`verify_egress_matrix.py`)

| Check | Expected when hybrid/test stack runs | When stack absent |
| --- | --- | --- |
| Backend containers (`n8n`, `qdrant`, `postgres`, `api`, `masking-api`, `privacy-gateway`) attach only to internal networks | PASS | SKIP |
| Only `egress-proxy` is attached to `egress-net` | PASS | SKIP |
| `port-relay` is on the internal backend plus a NAT-less edge network, alone on that edge | PASS | SKIP |
| `privacy-gateway` is not on `egress-net` and has no published ports | PASS | SKIP |
| Proxy allows `api.deepseek.com:443`, `openrouter.ai:443`, `www.ecb.europa.eu:443` (`--check`) | PASS | SKIP |
| Proxy denies `example.com:443`, `1.1.1.1:443`, IPv6 literal and loopback | PASS | SKIP |
| No `network_mode: host`, `privileged`, or `/var/run/docker.sock` mount | PASS | SKIP |
| `--active`: direct DNS/UDP/TCP, HTTPS example.com, direct IPv4/IPv6 from every backend fails | PASS | SKIP |
| `--active`: proxy allow from gateway/API, destination deny from all, source deny for masking/postgres/qdrant/n8n | PASS | SKIP |
| `--active`: gateway `GET /api/v1/models` via proxy (TLS/HTTP 200), direct fails; API direct ECB fails | PASS | SKIP |

Set `PVC_FO_CONTAINER_PREFIX=pvcfo-demo` and `COMPOSE_PROJECT_NAME=pvcfo-demo`
for an isolated demo stack; the script reads both variables.

## Residual limitations (honest list)

* The host firewall only helps if it is installed. Tooling does not apply it,
  and CI cannot test it. On hosts using legacy iptables or non-bridge CNI
  plugins, the rules may not match; adapt and re-verify.
* Firewall rules restrict **sources**, not destinations. Any process in the
  egress-proxy container, or anything that manages to join `egress-net`, can
  reach arbitrary internet hosts. Destination control is the proxy's hostname
  allowlist. A compromised proxy process is a full egress bypass.
* Hostname allowlisting is resolved by the proxy at connect time. A poisoned
  DNS answer (or DNS rebinding) for an allowlisted hostname is not detected,
  and the allowlisted hostname could resolve to a private/link-local address.
  The firewall's private-destination rules do not stop the proxy (its subnet
  is accepted). Add a DNS pinning / resolved-IP check if your threat model
  requires it. CONNECT is accepted for any port on an allowlisted hostname
  (the gateway itself only uses 443; restrict the proxy further if needed).
* The firewall does not stop data leaving through the Docker embedded DNS
  resolver (queries initiated by containers) or through host processes. DNS
  exfiltration via hostname labels is not addressed. In the Compose stack,
  internal networks cannot resolve external names and direct UDP/TCP DNS is
  blocked by the missing route; the active suite checks this per service.
* Source restriction uses Docker reverse DNS labels. Both allowed sources
  (privacy gateway and market API) share the same destination allowlist, so a
  compromised API process could reach `openrouter.ai`/`api.deepseek.com` and a
  compromised gateway could reach `www.ecb.europa.eu`. Per-source destination
  mapping is a future hardening step.
* Containers using `network_mode: host`, `macvlan`/`ipvlan` networks, or
  running on a remote Docker daemon are outside the scope of these rules.
  `verify_egress_matrix.py` checks the Compose network modes it knows about.
* Published ports (`127.0.0.1:...`) are provided through `port-relay`. If an
  operator re-enables masquerading on `pvcfo-edge` or adds another non-internal
  network, containers there would regain an internet route; the firewall rules
  remain a backstop only when actually applied. Verify with
  `verify_egress_matrix.py` after any network change.
* The rules are IPv4-only for egress; IPv6 container egress is blocked, so
  IPv6-only cloud endpoints are not reachable even through the proxy.
* Root on the host can always remove the table; this is defence in depth, not
  a boundary against a malicious host administrator.

## Policy alignment

`policies/strict_hybrid.yaml` and `policies/controlled_hybrid.yaml` are the
source of truth for gateway provider destinations. The Compose
`PVC_FO_EGRESS_ALLOWLIST` default stays aligned with them
(`api.deepseek.com,openrouter.ai`); `PVC_FO_EGRESS_ALLOWLIST_EXTRA` adds the
public market host `www.ecb.europa.eu`. The mock provider never opens a socket.
If another provider destination is added to a policy, add the same hostname to
`PVC_FO_EGRESS_ALLOWLIST` and re-run `./infra/scripts/verify_egress_matrix.py`
and `scripts/dev_static_checks.py`. `scripts/dev_static_checks.py` checks the
policy/default alignment in CI.
