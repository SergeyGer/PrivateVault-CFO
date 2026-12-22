#!/usr/bin/env bash
# Render and apply the PrivateVault CFO nftables egress containment rules.
#
# NOT run automatically by the project.  Review infra/firewall/README.md first.
# This script only touches the dedicated nftables table "inet pvcfo_egress".
#
# Usage:
#   sudo PVC_FO_EGRESS_SUBNET=172.30.0.0/24 ./infra/firewall/apply.sh
#   sudo ./infra/firewall/apply.sh            # auto-detect from the egress network
#   ./infra/firewall/apply.sh --print         # print rendered rules, no changes
#   ./infra/firewall/apply.sh --check         # validate rendered rules, no changes
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TEMPLATE="${SCRIPT_DIR}/nftables.conf"
TABLE="inet pvcfo_egress"
PROJECT="${COMPOSE_PROJECT_NAME:-privatevault-cfo}"
NETWORK="${PVC_FO_EGRESS_NETWORK:-${PROJECT}_egress-net}"
MODE="apply"
if [[ "${1:-}" == "--print" ]]; then
  MODE="print"
elif [[ "${1:-}" == "--check" ]]; then
  MODE="check"
elif [[ -n "${1:-}" ]]; then
  echo "usage: $0 [--print|--check]" >&2
  exit 2
fi

SUBNET="${PVC_FO_EGRESS_SUBNET:-}"
if [[ -z "${SUBNET}" ]]; then
  if ! command -v docker >/dev/null 2>&1; then
    echo "error: docker not found and PVC_FO_EGRESS_SUBNET not provided" >&2
    exit 2
  fi
  SUBNET="$(docker network inspect "${NETWORK}" \
    --format '{{(index .IPAM.Config 0).Subnet}}' 2>/dev/null || true)"
  if [[ -z "${SUBNET}" ]]; then
    echo "error: could not determine subnet of Docker network '${NETWORK}'." >&2
    echo "       Start the hybrid/test egress proxy or pass PVC_FO_EGRESS_SUBNET=..." >&2
    exit 2
  fi
fi

if [[ ! "${SUBNET}" =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}/[0-9]{1,2}$ ]]; then
  echo "error: PVC_FO_EGRESS_SUBNET must be an IPv4 CIDR, got '${SUBNET}'" >&2
  exit 2
fi

if [[ "${MODE}" == "print" ]]; then
  sed "s|@EGRESS_SUBNET@|${SUBNET}|g" "${TEMPLATE}"
  exit 0
fi

if ! command -v nft >/dev/null 2>&1; then
  echo "error: nft (nftables) is not installed on this host" >&2
  exit 2
fi

RENDERED="$(mktemp)"
cleanup() { rm -f "${RENDERED}"; }
trap cleanup EXIT
sed "s|@EGRESS_SUBNET@|${SUBNET}|g" "${TEMPLATE}" > "${RENDERED}"

if ! nft -c -f "${RENDERED}"; then
  echo "error: nftables validation failed; nothing was changed" >&2
  exit 1
fi
if [[ "${MODE}" == "check" ]]; then
  echo "nftables rules are valid for egress subnet ${SUBNET} (not applied)"
  exit 0
fi

if [[ "$(id -u)" -ne 0 ]]; then
  echo "error: applying nftables rules requires root (use sudo)" >&2
  exit 1
fi

# Replace our table atomically enough for a dev host; validation already passed.
nft delete table ${TABLE} 2>/dev/null || true
nft -f "${RENDERED}"
echo "applied ${TABLE} (egress subnet ${SUBNET}). Docker bridge traffic can now only egress through the proxy network."
