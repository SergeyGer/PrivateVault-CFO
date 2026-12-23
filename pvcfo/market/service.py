"""Public market/rate adapter (FR-14/FR-16; no private inputs).

Two providers are supported:
* ``fixture`` - frozen synthetic/recorded public rates checked into the corpus
  (deterministic, offline, used by local/demo/test and the benchmark);
* ``ecb`` - the ECB daily reference rates XML over TLS (hybrid/prod only),
  fixed public URL, no redirects, no private parameters.

Rates are stored as EUR pairs with direction 1 EUR = rate quote.  Invalid rows
are rejected explicitly; missing rates are never replaced with 1.0.
"""

from __future__ import annotations

import csv
import json
import xml.etree.ElementTree as ET
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from pvcfo.config import Settings, get_settings
from pvcfo.core.canonical import sha256_json
from pvcfo.core.errors import ForbiddenError, MarketDataError, ValidationError
from pvcfo.core.money import normalise_currency
from pvcfo.core.timeutil import parse_date, utcnow
from pvcfo.db.models import FxRate, MarketSnapshot
from pvcfo.ledger.fx import is_stale_date, upsert_fx_rate

RATE_SCALE = 10**8
MAX_FIXTURE_AGE_DAYS = 370


def _rate_micros(value: object) -> int:
    try:
        rate = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("rate is not a decimal") from exc
    if not rate.is_finite() or rate <= 0:
        raise ValueError("rate must be a positive finite number")
    if rate > Decimal("1000"):
        raise ValueError("rate is implausibly large")
    micros = int((rate * RATE_SCALE).to_integral_value(rounding=ROUND_HALF_UP))
    if micros <= 0:
        raise ValueError("rate is too small")
    return micros


def _parse_fixture_rates(
    settings: Settings, as_of: date
) -> tuple[list[dict[str, Any]], list[str], date | None, dict[str, Any]]:
    """Read fx_rates.csv and market_fixture.json; validate and report bad rows."""
    warnings: list[str] = []
    rows: list[dict[str, Any]] = []
    csv_path = settings.fx_fixture_csv
    if not csv_path.is_file():
        raise MarketDataError("FX fixture is unavailable", details={"path": str(csv_path)})
    try:
        with csv_path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            for index, raw in enumerate(reader, start=1):
                try:
                    base = normalise_currency(raw.get("base", "EUR"))
                    quote = normalise_currency(raw.get("quote", ""))
                    if base != "EUR":
                        raise ValueError("fixture base must be EUR")
                    if quote == base:
                        raise ValueError("base and quote must differ")
                    rate_date = parse_date(raw.get("date", ""))
                    if rate_date > as_of:
                        raise ValueError("rate date is in the future")
                    micros = _rate_micros(raw.get("rate"))
                    source = (raw.get("source") or "synthetic_fixture").strip()[:40]
                    rows.append(
                        {
                            "base": base,
                            "quote": quote,
                            "as_of_date": rate_date,
                            "rate_micros": micros,
                            "source": source,
                        }
                    )
                except Exception as exc:  # noqa: BLE001
                    warnings.append(f"fx row {index} rejected: {type(exc).__name__}")
        if not rows:
            raise MarketDataError("FX fixture contains no valid rates")
    except MarketDataError:
        raise
    except OSError as exc:
        raise MarketDataError("FX fixture could not be read") from exc

    fixture_path = settings.market_fixture
    fixture: dict[str, Any] = {}
    effective: date | None = None
    if fixture_path.is_file():
        try:
            loaded = json.loads(fixture_path.read_text(encoding="utf-8"))
            if not isinstance(loaded, dict):
                raise ValueError("fixture root must be an object")
            fixture = loaded
            if loaded.get("effective_date"):
                effective = parse_date(str(loaded["effective_date"]))
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"market fixture rejected: {type(exc).__name__}")
            fixture = {}
    else:
        warnings.append("market_fixture.json is missing; market context will be omitted")
    if effective is None:
        effective = max(row["as_of_date"] for row in rows)
    if effective > as_of:
        effective = as_of
    return rows, warnings, effective, fixture


def _parse_ecb_xml(text: str) -> tuple[date, dict[str, int]]:
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise MarketDataError("ECB response is not valid XML") from exc
    rates: dict[str, int] = {}
    effective: date | None = None
    for element in root.iter():
        tag = element.tag.split("}")[-1]
        if tag != "Cube":
            continue
        time_value = element.attrib.get("time")
        currency = element.attrib.get("currency")
        rate_value = element.attrib.get("rate")
        if time_value:
            try:
                effective = parse_date(time_value)
            except ValueError as exc:
                raise MarketDataError("ECB response has an invalid date") from exc
        if currency and rate_value:
            try:
                code = normalise_currency(currency.upper())
            except ValueError:
                continue
            if code == "EUR":
                continue
            try:
                rates[code] = _rate_micros(rate_value)
            except ValueError as exc:
                raise MarketDataError("ECB response has an invalid rate") from exc
    if effective is None or not rates:
        raise MarketDataError("ECB response contains no usable rates")
    return effective, rates


def _upsert_snapshot(
    session: Session,
    *,
    provider: str,
    effective_date: date,
    payload: dict[str, Any],
    source_url: str,
    fetched_at: datetime | None = None,
) -> MarketSnapshot:
    digest = sha256_json(payload)
    existing = session.scalars(
        select(MarketSnapshot).where(
            MarketSnapshot.provider == provider,
            MarketSnapshot.effective_date == effective_date,
            MarketSnapshot.digest == digest,
        )
    ).first()
    if existing is not None:
        existing.fetched_at = fetched_at or utcnow()
        session.flush()
        return existing
    snapshot = MarketSnapshot(
        id=__import__("uuid").uuid4().hex,
        provider=provider,
        base_currency="EUR",
        effective_date=effective_date,
        fetched_at=fetched_at or utcnow(),
        payload=payload,
        digest=digest,
        source_url=source_url,
        notes=str(payload.get("notes") or "")[:500] or None,
    )
    session.add(snapshot)
    session.flush()
    return snapshot


def refresh_public_market_data(
    session: Session,
    *,
    provider: str | None = None,
    as_of: date | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Refresh public FX/market snapshots.  Never reads private data."""
    settings = settings or get_settings()
    as_of_date = as_of or settings.as_of
    provider_name = (provider or settings.market_provider).lower()
    warnings: list[str] = []
    if provider_name == "fixture":
        rows, fixture_warnings, effective, fixture = _parse_fixture_rates(settings, as_of_date)
        warnings.extend(fixture_warnings)
        if effective > as_of_date:
            effective = as_of_date
        for row in rows:
            upsert_fx_rate(
                session,
                base_currency=row["base"],
                quote_currency=row["quote"],
                rate_micros=row["rate_micros"],
                as_of_date=row["as_of_date"],
                source=row["source"],
            )
        payload = {
            "provider": "fixture",
            "base_currency": "EUR",
            "effective_date": effective.isoformat(),
            "policy_rate_percent": fixture.get("policy_rate_percent"),
            "rates": {
                key: str(value)
                for key, value in (fixture.get("rates") or {}).items()
                if key != "EUR"
            }
            if isinstance(fixture.get("rates"), dict)
            else fixture.get("rates"),
            "source_url": fixture.get("source_url", "synthetic://corpus_v1/market_fixture.json"),
            "notes": fixture.get("notes", "Frozen synthetic public-rate fixture; not live market data."),
        }
        snapshot = _upsert_snapshot(
            session,
            provider="fixture",
            effective_date=effective,
            payload=payload,
            source_url=str(payload["source_url"]),
        )
        return {
            "provider": "fixture",
            "rows_written": len(rows),
            "snapshot_id": snapshot.id,
            "effective_date": effective.isoformat(),
            "policy_rate_percent": payload.get("policy_rate_percent"),
            "digest": snapshot.digest,
            "warnings": warnings,
            "live": False,
        }
    if provider_name == "ecb":
        if settings.profile not in {"hybrid", "prod"}:
            raise ForbiddenError(
                "ECB refresh is disabled in the offline/local profile; use the fixture provider",
                code="MARKET_REFRESH_DISABLED",
            )
        url = settings.market_source_url
        proxy_url = str(getattr(settings, "market_proxy_url", "") or "").strip()
        if settings.profile in {"hybrid", "prod"} and not proxy_url:
            raise MarketDataError(
                "ECB refresh requires PVC_FO_MARKET_PROXY_URL (the allowlisted egress proxy)"
            )
        client_kwargs: dict[str, Any] = {
            "timeout": 10.0,
            "follow_redirects": False,
            # Never pick up ambient *_PROXY variables or .netrc; egress must be
            # the explicitly configured allowlisted proxy (or fail closed).
            "trust_env": False,
        }
        if proxy_url:
            client_kwargs["proxy"] = proxy_url
        try:
            with httpx.Client(**client_kwargs) as client:
                response = client.get(url, headers={"Accept": "application/xml", "User-Agent": "PrivateVault-CFO/1.0"})
        except Exception as exc:  # noqa: BLE001 - network failure; cached snapshot remains
            raise MarketDataError("ECB public rate refresh failed", details={"reason": type(exc).__name__}) from exc
        if response.status_code != 200:
            raise MarketDataError("ECB public rate refresh returned a non-200 status", details={"status": response.status_code})
        effective, rates = _parse_ecb_xml(response.text)
        if effective > as_of_date:
            raise MarketDataError("ECB effective date is in the future")
        for code, micros in rates.items():
            upsert_fx_rate(
                session,
                base_currency="EUR",
                quote_currency=code,
                rate_micros=micros,
                as_of_date=effective,
                source="ecb",
            )
        payload = {
            "provider": "ecb",
            "base_currency": "EUR",
            "effective_date": effective.isoformat(),
            "policy_rate_percent": None,
            "rates": {code: (Decimal(micros) / RATE_SCALE).normalize() for code, micros in rates.items()},
            "source_url": url,
            "notes": "ECB daily reference rates; no policy rate is inferred from this endpoint.",
        }
        # Decimal values are serialized as strings for canonical JSON.
        payload["rates"] = {code: str(value) for code, value in payload["rates"].items()}
        snapshot = _upsert_snapshot(
            session, provider="ecb", effective_date=effective, payload=payload, source_url=url
        )
        return {
            "provider": "ecb",
            "rows_written": len(rates),
            "snapshot_id": snapshot.id,
            "effective_date": effective.isoformat(),
            "policy_rate_percent": None,
            "digest": snapshot.digest,
            "warnings": warnings,
            "live": True,
        }
    raise ValidationError("Unknown market provider", details={"provider": provider_name})


def _latest_snapshot(session: Session, as_of: date) -> MarketSnapshot | None:
    return session.scalars(
        select(MarketSnapshot)
        .where(MarketSnapshot.effective_date <= as_of)
        .order_by(
            MarketSnapshot.effective_date.desc(),
            MarketSnapshot.fetched_at.desc(),
            MarketSnapshot.created_at.desc(),
            MarketSnapshot.id.desc(),
        )
        .limit(1)
    ).first()


def _latest_rates(session: Session, as_of: date, settings: Settings) -> list[dict[str, Any]]:
    rows = list(
        session.scalars(
            select(FxRate).where(FxRate.base_currency == "EUR", FxRate.as_of_date <= as_of).order_by(
                FxRate.quote_currency.asc(), FxRate.as_of_date.desc(), FxRate.fetched_at.desc()
            )
        )
    )
    latest: dict[str, FxRate] = {}
    for row in rows:
        latest.setdefault(row.quote_currency, row)
    return [
        {
            "base": row.base_currency,
            "quote": row.quote_currency,
            "rate": float(Decimal(row.rate_micros) / RATE_SCALE),
            "rate_decimal": str((Decimal(row.rate_micros) / RATE_SCALE).normalize()),
            "as_of_date": row.as_of_date.isoformat(),
            "source": row.source,
            "fetched_at": row.fetched_at.isoformat() + "Z",
            "stale": is_stale_date(row.as_of_date, as_of, settings.market_stale_hours),
            "rounding_rule": row.rounding_rule,
        }
        for row in sorted(latest.values(), key=lambda r: r.quote_currency)
    ]


def market_status(
    session: Session, *, as_of: date | None = None, settings: Settings | None = None
) -> dict[str, Any]:
    settings = settings or get_settings()
    as_of_date = as_of or settings.as_of
    snapshot = _latest_snapshot(session, as_of_date)
    rates = _latest_rates(session, as_of_date, settings)
    warnings: list[str] = []
    payload = snapshot.payload if snapshot else {}
    policy_rate = payload.get("policy_rate_percent") if payload else None
    if policy_rate is None and snapshot is not None:
        warnings.append("No public policy-rate value in the snapshot; market context is omitted.")
    try:
        policy_rate = float(policy_rate) if policy_rate is not None else None
    except (TypeError, ValueError):
        policy_rate = None
    if policy_rate is None:
        regime = None
    elif policy_rate < 1.0:
        regime = "low"
    elif policy_rate < 3.0:
        regime = "moderate"
    else:
        regime = "high"
    snapshot_view = None
    if snapshot is not None:
        stale = is_stale_date(snapshot.fetched_at.date(), as_of_date, settings.market_stale_hours) or is_stale_date(
            snapshot.effective_date, as_of_date, settings.market_stale_hours
        )
        snapshot_view = {
            "id": snapshot.id,
            "provider": snapshot.provider,
            "effective_date": snapshot.effective_date.isoformat(),
            "fetched_at": snapshot.fetched_at.isoformat() + "Z",
            "stale": stale,
            "digest": snapshot.digest,
            "source_url": snapshot.source_url,
            "policy_rate_percent": policy_rate,
            "rate_regime": regime,
            "notes": snapshot.notes,
        }
    else:
        warnings.append("No public market snapshot has been loaded; rate-based context is omitted.")
    if not rates:
        warnings.append("No FX rates are available; conversions that need FX will fail explicitly.")
    fx_latest = max((r["as_of_date"] for r in rates), default=None)
    fx_stale = bool(rates and any(r["stale"] for r in rates))
    for rate in rates:
        rate["stale"] = is_stale_date(parse_date(rate["as_of_date"]), as_of_date, settings.market_stale_hours)
    return {
        "provider": settings.market_provider,
        "as_of": as_of_date.isoformat(),
        "snapshot": snapshot_view,
        "fx": {
            "latest_date": fx_latest,
            "stale": fx_stale,
            "rates": rates,
        },
        "market_context": {"rate_regime": regime} if regime else None,
        "warnings": warnings,
        "live": bool(snapshot and snapshot.provider == "ecb"),
    }
