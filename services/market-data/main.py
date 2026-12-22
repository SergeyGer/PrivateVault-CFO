"""Small operator CLI/service for the public market/rate adapter.

This process has no internet access in the default/hybrid Compose networks; it
is intended for refreshing public FX/market data from the deterministic fixture
(local/demo/test) or, on an explicitly egress-enabled host, from the ECB.

Usage::

    python services/market-data/main.py refresh [--provider fixture|ecb] [--as-of YYYY-MM-DD]
    python services/market-data/main.py status  [--as-of YYYY-MM-DD]

It uses the same ``PVC_FO_DATABASE_URL`` and ``pvcfo.market.service`` functions
as ``POST /v1/market/refresh`` and writes only public rate data.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))


def _parse_as_of(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise SystemExit(f"invalid --as-of date: {value!r} (expected YYYY-MM-DD)") from exc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PrivateVault CFO public market-data utility")
    parser.add_argument("command", choices=("refresh", "status"))
    parser.add_argument("--provider", choices=("fixture", "ecb"), default=None)
    parser.add_argument("--as-of", dest="as_of", default=None)
    args = parser.parse_args(argv)

    try:
        from pvcfo.config import get_settings
        from pvcfo.db.session import bootstrap_database, session_scope
        from pvcfo.market.service import market_status, refresh_public_market_data
    except Exception as exc:  # noqa: BLE001 - report an actionable message
        raise SystemExit(f"market modules are not available: {exc}") from exc

    settings = get_settings()
    as_of = _parse_as_of(args.as_of)
    if args.command == "refresh":
        if args.provider == "ecb" and not settings.hybrid_enabled:
            raise SystemExit(
                "ECB refresh is only permitted when hybrid is explicitly enabled "
                "(PVC_FO_HYBRID_ENABLED=true); use --provider fixture locally."
            )
        bootstrap_database(settings)
        with session_scope(settings) as session:
            result = refresh_public_market_data(
                session, provider=args.provider, as_of=as_of, settings=settings
            )
    else:
        with session_scope(settings) as session:
            result = market_status(session, as_of=as_of, settings=settings)
    print(json.dumps(result, default=str, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
