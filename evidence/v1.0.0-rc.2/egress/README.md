# PrivateVault CFO rc.2 — active egress evidence

Recorded on the shared VPS against the running Compose project
`privatevault-cfo` (prefix `pvcfo`). All timestamps in the JSON files are UTC.
No inference call was made; OpenRouter was checked with the free
`GET /api/v1/models` endpoint and ECB with its public daily XML.

## Result summary

| Suite | Command | Result |
| --- | --- | --- |
| Read-only matrix | `python infra/scripts/verify_egress_matrix.py --json` | 17 PASS / 0 FAIL / 0 SKIP |
| Active matrix (ST-09 integration) | `python infra/scripts/verify_egress_matrix.py --active --json` | 107 PASS / 0 FAIL / 0 SKIP (17 read-only + 90 active) |
| Active egress runner | `python scripts/active_egress_tests.py --json --evidence-dir ...` | 90 PASS / 0 FAIL / 0 SKIP |
| Market ECB proxy lab | `python infra/scripts/run_market_ecb_lab.py --json` | 5 PASS / 0 FAIL |
| Isolated redirect lab | `python infra/scripts/run_isolated_egress_lab.py --json` | 16 PASS / 0 FAIL |
| Isolated nftables netns test | `python infra/firewall/test_isolated.py --json` | 8 PASS / 0 FAIL |
| Egress pytest | `python -m pytest tests/integration/test_egress_proxy.py tests/integration/test_active_egress.py -ra` | 19 passed, 1 skipped (live-suite test opt-in) |

`active-verifier.json` is the exact ST-09 acceptance command output. Note:
`pvcfo/benchmark/security_lab.py::_st09` currently calls only `--json` with a
30-second timeout; active mode takes about 212 seconds here, so selecting
active mode for final ST-09 requires both `--active` and a larger timeout
(e.g. 300 s).

## Probe method and sources

The probe (`infra/egress-proxy/probe.py`) is stdlib-only and runs in a
temporary container that shares each service's network namespace:

```text
docker run --network container:<service> --user 10001 --cap-drop ALL ...
```

This exercised the actual network namespace, DNS, routes and source address of
`pvcfo-api`, `pvcfo-masking-api`, `pvcfo-privacy-gateway`, `pvcfo-postgres`,
`pvcfo-qdrant` and `pvcfo-n8n`. No service container was modified. No
`market-data` Compose service exists; the market adapter path was validated
with an isolated sidecar using the updated checkout and
`PVC_FO_MARKET_PROXY_URL=http://egress-proxy:3128`.

## Active checks (all PASS)

* External DNS resolution, direct UDP DNS and direct TCP DNS denied from all
  six services.
* Direct HTTPS to `example.com`, direct IPv4 `1.1.1.1:443` and direct IPv6
  `[2606:4700:4700::1111]:443` denied from all six services.
* Proxy CONNECT denied for `example.com`, `1.1.1.1`, the IPv6 literal and
  `127.0.0.1`; plain HTTP absolute-form forwarding denied, from all six.
* Proxy allowlist: CONNECT to `api.deepseek.com:443`, `openrouter.ai:443` and
  `www.ecb.europa.eu:443` returned HTTP 200 from the gateway and API; source
  restriction denied those destinations from masking-api, postgres, qdrant and
  n8n.
* Allowed paths: gateway `GET https://openrouter.ai/api/v1/models` via
  `egress-proxy` returned HTTP 200; the same direct request failed. API
  `GET` of the ECB daily XML via the proxy returned HTTP 200; direct failed.
* Market sidecar `services/market-data/main.py refresh --provider ecb` wrote 3
  normalized ECB rates (EUR/USD, EUR/GBP, EUR/CHF) and a snapshot; the proxy
  logged an ALLOW decision for `www.ecb.europa.eu`. Fixture remains the default
  provider, covered by `tests/integration/test_active_egress.py`.
* Redirect lab: an allowlisted controlled redirector returned 302 to
  `https://example.com/`; the follow-up CONNECT was denied (no redirect bypass).
* Isolated firewall lab: pre-rules pings succeeded; after loading the rendered
  template, an unlisted source was dropped and the allowlisted egress subnet
  passed. The host table stayed absent and host `net.ipv4.ip_forward` was
  unchanged.

## Enforcement and residual notes

* **Host firewall is not applied.** The shared host has no `inet pvcfo_egress`
  table. Enforcement is Docker internal-network isolation plus the proxy's
  destination allowlist/source restriction. The firewall template was tested
  only inside temporary network namespaces.
* Proxy source restriction uses Docker reverse-DNS container labels. The
  privacy gateway and API (market adapter) share one destination allowlist, so
  per-source destination mapping remains a residual hardening item.
* The proxy rejects allowlisted hostnames that resolve to non-global addresses
  and connects to the validated IP to avoid DNS rebinding. Docker DNS itself
  and host processes remain outside container-level controls.
* Only the stateless `pvcfo-egress-proxy` container was recreated by this task
  to apply the new image/config; all other `pvcfo-*` containers were left
  running. During final evidence collection another agent recreated
  `pvcfo-api` and `pvcfo-privacy-gateway`; after those containers became
  healthy the 90-check active runner was rerun and passed again.
