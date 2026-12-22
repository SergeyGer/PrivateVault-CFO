#!/usr/bin/env bash
# Remove the PrivateVault CFO egress containment table (rollback helper).
set -euo pipefail

TABLE="inet pvcfo_egress"
if [[ "$(id -u)" -ne 0 ]]; then
  echo "error: removing nftables rules requires root (use sudo)" >&2
  exit 1
fi
if ! command -v nft >/dev/null 2>&1; then
  echo "error: nft (nftables) is not installed on this host" >&2
  exit 2
fi
if nft list table ${TABLE} >/dev/null 2>&1; then
  nft delete table ${TABLE}
  echo "removed ${TABLE}; container egress is unrestricted again"
else
  echo "${TABLE} is not present; nothing to do"
fi
