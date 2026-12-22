"""Ingestion-specific error types.

Most import failures use the shared error classes in
:mod:`pvcfo.core.errors`.  PDFs containing active content need an explicit
``IMPORT_MALICIOUS_PDF`` code, which the shared module does not define; the
subclass keeps the public error envelope stable.
"""

from __future__ import annotations

from pvcfo.core.errors import ImportError_


class ImportMaliciousPdfError(ImportError_):
    code = "IMPORT_MALICIOUS_PDF"
    status_code = 422


class ImportFileMissingError(ImportError_):
    code = "IMPORT_FILE_MISSING"
    status_code = 422


__all__ = ["ImportFileMissingError", "ImportMaliciousPdfError"]
