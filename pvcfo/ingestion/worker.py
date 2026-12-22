"""Worker entry points for document ingestion.

Kept as a separate module so the API lifespan hook
(``pvcfo.ingestion.worker.process_pending_imports``) and standalone
``services/ingestion`` worker can import a stable interface.
"""

from __future__ import annotations

from pvcfo.ingestion.service import process_import_job, process_pending_imports

__all__ = ["process_import_job", "process_pending_imports"]
