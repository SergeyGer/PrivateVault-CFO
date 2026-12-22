"""Deterministic PII detection, masking, extraction and token vault.

Convenience re-exports; see the individual modules and ``README.md`` in this
package for the exact contracts.
"""

from pvcfo.masking.detectors import (
    PiiEntity,
    detect_pii,
    iban_fingerprint,
    is_valid_iban,
    normalise_iban,
)
from pvcfo.masking.extract import (
    ExtractionOutput,
    PageText,
    detect_mime_type,
    extract_document,
    extract_pdf_pages,
    extract_pdf_text,
)
from pvcfo.masking.masking import (
    MaskedEntity,
    MaskResult,
    canonical_value,
    mask_iban,
    mask_text,
    mask_value,
)
from pvcfo.masking.vault import TokenVault, VaultEntry

__all__ = [
    "ExtractionOutput",
    "MaskResult",
    "MaskedEntity",
    "PageText",
    "PiiEntity",
    "TokenVault",
    "VaultEntry",
    "canonical_value",
    "detect_mime_type",
    "detect_pii",
    "extract_document",
    "extract_pdf_pages",
    "extract_pdf_text",
    "iban_fingerprint",
    "is_valid_iban",
    "mask_iban",
    "mask_text",
    "mask_value",
    "normalise_iban",
]
