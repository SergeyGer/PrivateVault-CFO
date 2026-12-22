"""Deterministic PII masking with keyed pseudonym tokens.

Tokens are produced by :func:`pvcfo.core.crypto.masking_token` using the
canonical form of each value:

``[IBAN_XXXXXXXXXX]``, ``[CARD_...]``, ``[SWIFT_...]``, ``[TAX_ID_...]``,
``[EMAIL_...]``, ``[PHONE_...]``, ``[PERSON_...]``, ``[ADDRESS_...]``,
``[ACCOUNT_...]`` (the detector type ``ACCOUNT_NUMBER`` maps to the token prefix
``ACCOUNT``).

The same logical value always yields the same token within a deployment,
regardless of spacing/casing (IBAN spacing, phone separators, email case,
name casing), because canonicalisation happens before hashing.  Tokens do not
embed the raw value and masking is not reversible without the encrypted local
:class:`pvcfo.masking.vault.TokenVault`.

``MaskResult.entities`` deliberately contains :class:`MaskedEntity` objects
without a raw-value field.  Raw values never appear in masked output, summaries
or logs.  An optional ``vault`` keyword on :func:`mask_text` registers each
unique token (token type, raw first-seen value) for local detokenisation.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from pvcfo.core.crypto import masking_token
from pvcfo.masking.detectors import PiiEntity, detect_pii, normalise_iban

__all__ = [
    "ACCOUNT_TOKEN_TYPE",
    "MaskResult",
    "MaskedEntity",
    "TOKEN_TYPE_BY_ENTITY_TYPE",
    "canonical_value",
    "mask_iban",
    "mask_text",
    "mask_value",
    "token_type_for",
]

# Detector entity type -> token prefix.  Detector types are kept in
# MaskedEntity.entity_type for diagnostics; tokens use the contract names.
TOKEN_TYPE_BY_ENTITY_TYPE: dict[str, str] = {
    "IBAN": "IBAN",
    "CARD": "CARD",
    "SWIFT": "SWIFT",
    "TAX_ID": "TAX_ID",
    "EMAIL": "EMAIL",
    "PHONE": "PHONE",
    "PERSON": "PERSON",
    "ADDRESS": "ADDRESS",
    "ACCOUNT_NUMBER": "ACCOUNT",
}

_TOKEN_TYPE_ORDER: tuple[str, ...] = (
    "IBAN",
    "CARD",
    "SWIFT",
    "TAX_ID",
    "EMAIL",
    "PHONE",
    "PERSON",
    "ADDRESS",
    "ACCOUNT",
)

# Backwards/forwards-friendly alias used by the README.
ACCOUNT_TOKEN_TYPE = "ACCOUNT"

_WHITESPACE_RE = re.compile(r"\s+")
_IBAN_SEPARATORS_RE = re.compile(r"[\s\-]+")


def token_type_for(entity_type: str) -> str:
    """Return the token prefix for a detector entity type."""

    normalised = str(entity_type or "").strip().upper()
    return TOKEN_TYPE_BY_ENTITY_TYPE.get(normalised, normalised or "PII")


def canonical_value(value: str, entity_type: str) -> str:
    """Canonicalise a matched value before hashing it into a token.

    Formatting-insensitive for IBAN/card/phone/email/person/address so that
    the same logical value yields a stable token across documents.
    """

    entity = str(entity_type or "").strip().upper()
    text = str(value or "")
    if entity == "IBAN":
        return normalise_iban(text)
    if entity in {"CARD", "ACCOUNT_NUMBER"}:
        return re.sub(r"\D", "", text)
    if entity == "SWIFT":
        return _WHITESPACE_RE.sub("", text).upper()
    if entity == "EMAIL":
        return text.strip().lower()
    if entity == "PHONE":
        stripped = text.strip()
        digits = re.sub(r"\D", "", stripped)
        if stripped.startswith("+") or digits.startswith("00"):
            return "+" + digits.lstrip("0")
        return digits
    if entity == "PERSON":
        return _WHITESPACE_RE.sub(" ", text).strip().casefold()
    if entity == "ADDRESS":
        collapsed = _WHITESPACE_RE.sub(" ", text).strip().rstrip(",;.")
        collapsed = re.sub(r"\s+,", ",", collapsed)
        return collapsed.casefold()
    if entity == "TAX_ID":
        return re.sub(r"[\s\-/]", "", text).strip().upper()
    return _WHITESPACE_RE.sub(" ", text).strip()


@dataclass(frozen=True, slots=True)
class MaskedEntity:
    """A masked entity.  Never carries the raw value."""

    entity_type: str
    token_type: str
    start: int
    end: int
    token: str
    confidence: float
    source: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "entity_type": self.entity_type,
            "token_type": self.token_type,
            "start": self.start,
            "end": self.end,
            "token": self.token,
            "confidence": self.confidence,
            "source": self.source,
        }


@dataclass(frozen=True, slots=True)
class MaskResult:
    """Result of masking a text.

    ``summary`` is a flat counting dictionary, for example
    ``{"IBAN": 1, "PERSON": 1, "total": 2}``.
    """

    masked_text: str
    entities: list[MaskedEntity] = field(default_factory=list)
    summary: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "masked_text": self.masked_text,
            "entities": [entity.to_dict() for entity in self.entities],
            "summary": dict(self.summary),
        }


def mask_value(value: str, entity_type: str, salt: str) -> str:
    """Return the deterministic token for ``value`` of ``entity_type``."""

    token_type = token_type_for(entity_type)
    canonical = canonical_value(value, entity_type)
    return masking_token(token_type, canonical, salt)


def mask_iban(iban: str) -> str:
    """Return the display-safe masked IBAN, e.g. ``DE89 •••• •••• 7890``.

    Only country/check digits and the last four characters are shown; the
    middle is replaced with bullets.  No hashing/vault is involved.
    """

    value = normalise_iban(iban)
    if not value:
        return ""
    if len(value) <= 8:
        return "••••"
    return f"{value[:4]} •••• •••• {value[-4:]}"


def _summarise(entities: list[MaskedEntity]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for entity in entities:
        counts[entity.token_type] = counts.get(entity.token_type, 0) + 1
    summary: dict[str, int] = {}
    for token_type in _TOKEN_TYPE_ORDER:
        if token_type in counts:
            summary[token_type] = counts.pop(token_type)
    for token_type in sorted(counts):
        summary[token_type] = counts[token_type]
    summary["total"] = len(entities)
    return summary


def mask_text(
    text: str,
    salt: str,
    known_names: Iterable[str] | Mapping[str, Any] | str | None = None,
    locale: str | None = None,
    *,
    vault: Any | None = None,
) -> MaskResult:
    """Replace every detected PII span with a deterministic token.

    ``vault`` (optional) must expose ``store(token, entity_type, value)``; when
    provided, each unique token is registered once using its detector type
    (for example ``ACCOUNT_NUMBER``) and the raw first-seen substring.
    """

    if not isinstance(text, str):
        raise TypeError("text must be a str")

    detected: list[PiiEntity] = detect_pii(
        text, salt, locale=locale, known_names=known_names
    )

    pieces: list[str] = []
    masked_entities: list[MaskedEntity] = []
    cursor = 0
    stored_tokens: set[str] = set()

    for entity in detected:
        token_type = token_type_for(entity.entity_type)
        canonical = canonical_value(entity.value, entity.entity_type)
        token = masking_token(token_type, canonical, salt)
        pieces.append(text[cursor : entity.start])
        pieces.append(token)
        cursor = entity.end
        masked_entities.append(
            MaskedEntity(
                entity_type=entity.entity_type,
                token_type=token_type,
                start=entity.start,
                end=entity.end,
                token=token,
                confidence=entity.confidence,
                source=entity.source,
            )
        )
        if vault is not None and token not in stored_tokens:
            vault.store(token, entity.entity_type, entity.value)
            stored_tokens.add(token)

    pieces.append(text[cursor:])
    masked_text = "".join(pieces)
    return MaskResult(
        masked_text=masked_text,
        entities=masked_entities,
        summary=_summarise(masked_entities),
    )
