"""Small adapters around modules owned by other agents.

The ingestion pipeline depends on the masking, RAG classification, ledger and
engine modules by contract.  Keeping the imports lazy and the call shapes
isolated here makes the pipeline robust while those modules land concurrently
and documents the exact integration points.  The fallbacks are conservative
(they never store raw PII in masked fields) but the authoritative modules are
always preferred when importable.
"""

from __future__ import annotations

import logging
from datetime import date
from typing import Any

from pvcfo.config import Settings
from pvcfo.core.categories import merchant_profile_for, normalise_category

logger = logging.getLogger("pvcfo.ingestion")


# ---------------------------------------------------------------------------
# Masking / identifier helpers
# ---------------------------------------------------------------------------


def normalise_iban_value(value: str | None) -> str:
    try:
        from pvcfo.masking.detectors import normalise_iban

        return normalise_iban(value or "")
    except Exception:  # pragma: no cover - fallback for partial installations
        import re

        return re.sub(r"[^A-Za-z0-9]", "", str(value or "")).upper()


def iban_fingerprint_value(iban: str | None, salt: str) -> str | None:
    if not iban:
        return None
    try:
        from pvcfo.masking.detectors import iban_fingerprint

        return iban_fingerprint(iban, salt)
    except Exception:  # pragma: no cover - fallback for partial installations
        from pvcfo.core.crypto import keyed_hash

        return keyed_hash(normalise_iban_value(iban), salt, domain="iban")


def mask_iban_value(iban: str | None) -> str | None:
    if not iban:
        return None
    try:
        from pvcfo.masking.masking import mask_iban

        return mask_iban(iban) or None
    except Exception:  # pragma: no cover - fallback for partial installations
        value = normalise_iban_value(iban)
        if not value:
            return None
        if len(value) <= 8:
            return "••••"
        return f"{value[:4]} •••• •••• {value[-4:]}"


def _fallback_mask_text(text: str, salt: str, known_names: list[str] | None) -> str:
    """Safety net used only when :mod:`pvcfo.masking.masking` is unavailable.

    It masks known names and delegates to the RAG fallback scrubber for
    IBAN/card/email/SWIFT/phone-like values.  The authoritative module is
    preferred whenever it is importable.
    """

    from pvcfo.core.crypto import masking_token
    from pvcfo.rag.embeddings import local_mask_text

    masked = local_mask_text(text, salt=salt)
    names = sorted({n.strip() for n in (known_names or []) if n and n.strip()}, key=len, reverse=True)
    for name in names:
        if name in masked:
            masked = masked.replace(name, masking_token("PERSON", name.upper(), salt))
    return masked


def mask_text_value(
    text: str, settings: Settings, *, known_names: list[str] | None = None
) -> str:
    """Mask local text with the authoritative masking module."""
    if not text:
        return ""
    try:
        from pvcfo.masking.masking import mask_text

        result = mask_text(text, settings.masking_salt, known_names=known_names or None)
        if isinstance(result, str):
            return result
        masked = getattr(result, "masked_text", None)
        if isinstance(masked, str):
            return masked
    except Exception as exc:  # noqa: BLE001 - fall back safely, never leak raw text
        logger.warning("masking_library_unavailable type=%s", type(exc).__name__)
    return _fallback_mask_text(text, settings.masking_salt, known_names)


def mask_value_text(value: str, entity_type: str, settings: Settings) -> str:
    try:
        from pvcfo.masking.masking import mask_value

        return mask_value(value, entity_type, settings.masking_salt)
    except Exception:  # pragma: no cover - fallback for partial installations
        from pvcfo.core.crypto import masking_token

        return masking_token(entity_type, value, settings.masking_salt)


def apply_known_value_masking(
    text: str,
    settings: Settings,
    known_values: list[tuple[str, str]] | None,
) -> str:
    """Defence-in-depth masking for header identifiers.

    The masking detector validates IBAN checksums; synthetic/test documents may
    carry IBAN-shaped identifiers that fail that check.  Callers that know the
    account reference/BIC/account number from a parsed header pass them here so
    they are always replaced by deterministic tokens before masked text or RAG
    chunks are stored.  Values already masked are unaffected.
    """
    if not text or not known_values:
        return text
    unique: dict[str, str] = {}
    for raw, entity_type in known_values:
        value = str(raw or "").strip()
        if not value:
            continue
        unique.setdefault(value, entity_type or "ACCOUNT_NUMBER")
    for value, entity_type in sorted(unique.items(), key=lambda item: len(item[0]), reverse=True):
        candidates = {value}
        if entity_type.upper() == "IBAN":
            compact = normalise_iban_value(value)
            if compact:
                candidates.add(compact)
        token = mask_value_text(value, entity_type, settings)
        for candidate in sorted(candidates, key=len, reverse=True):
            if candidate and candidate in text:
                text = text.replace(candidate, token)
    return text


# ---------------------------------------------------------------------------
# Document extraction
# ---------------------------------------------------------------------------


def extract_document(settings: Settings, path: Any, mime_type: str) -> Any:
    """Call the masking extraction module (text, OCR and PDF safety checks)."""
    from pvcfo.masking.extract import extract_document as _extract

    return _extract(
        path,
        mime_type,
        ocr_enabled=settings.ocr_enabled,
        max_pages=settings.import_max_pages,
        ocr_language=settings.ocr_language,
    )


# ---------------------------------------------------------------------------
# Classification
# ---------------------------------------------------------------------------


def classify_row(
    counterparty: str | None,
    description: str | None,
    *,
    amount_minor: int | None,
    currency: str | None,
    settings: Settings,
) -> tuple[str, float, str]:
    """Return ``(category, confidence, source)`` for a staging row.

    Uses ``pvcfo.rag.classify.classify_transaction`` when available and falls
    back to the deterministic merchant catalogue.  Amounts never influence
    the category.
    """
    try:
        from pvcfo.rag.classify import classify_transaction

        result = classify_transaction(
            counterparty,
            description,
            amount_minor=amount_minor,
            currency=currency,
            settings=settings,
        )
        if isinstance(result, dict):
            category = result.get("category")
            confidence = result.get("confidence", 0.0)
            source = result.get("source", "rule")
        else:
            category = getattr(result, "category", None)
            confidence = getattr(result, "confidence", 0.0)
            source = getattr(result, "source", "rule")
        category = normalise_category(category)
        source = str(source or "rule")
        if source not in {"rule", "llm", "user"}:
            source = "rule"
        try:
            confidence = float(confidence)
        except (TypeError, ValueError):
            confidence = 0.0
        if category == "uncategorized":
            confidence = 0.0
        return category, round(max(0.0, min(1.0, confidence)), 4), source
    except Exception as exc:  # noqa: BLE001 - classifier is best effort
        logger.warning("classifier_unavailable type=%s", type(exc).__name__)
    profile = merchant_profile_for(counterparty) if counterparty else None
    if profile is not None:
        return normalise_category(profile.category), 0.6, "rule"
    return "uncategorized", 0.0, "rule"


# ---------------------------------------------------------------------------
# Recurring refresh (best effort after commit)
# ---------------------------------------------------------------------------


def refresh_recurring(session: Any, workspace_id: str, as_of: date) -> Any:
    from pvcfo.engine.recurring import refresh_recurring_items

    return refresh_recurring_items(session, workspace_id, as_of)
