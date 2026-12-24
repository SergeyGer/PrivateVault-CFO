"""Read-only loaders for the frozen synthetic corpus v1."""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pvcfo.config import Settings

CANARY_RE = re.compile(r"CANARY-PII-[A-Z0-9]+(?:-[A-Z0-9]+)*")
TEST_PROFILES: tuple[str, ...] = ("P09", "P10")
RETRIEVAL_QUERY_SET_VERSION = "retrieval_queries_v2"
RETRIEVAL_QUERY_SET_DIRNAME = "retrieval_queries_v2"
DOCUMENT_KIND_GROUPS = {
    "statement": "text",
    "csv": "text",
    "scanned_statement": "scanned",
    "receipt": "receipt",
}


def document_kind_group(kind: str | None) -> str:
    """Map a corpus document kind to the benchmark coverage group."""

    return DOCUMENT_KIND_GROUPS.get(str(kind or ""), "other")


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


@dataclass
class CorpusData:
    """Cached frozen-corpus payloads (read-only)."""

    root: Path
    manifest: dict[str, Any]
    manifest_file_sha256: str
    profiles: list[dict[str, Any]]
    accounts: list[dict[str, Any]]
    transactions: list[dict[str, Any]]
    documents: list[dict[str, Any]]
    advisory_tasks: list[dict[str, Any]]
    retrieval_questions: list[dict[str, Any]]
    forecast_holdouts: dict[str, Any]
    adversarial_cases: list[dict[str, Any]]
    holdings: dict[str, Any]
    goals: dict[str, Any]
    splits: dict[str, Any]
    canaries: list[str] = field(default_factory=list)

    def profile(self, profile_id: str) -> dict[str, Any]:
        for item in self.profiles:
            if item.get("profile_id") == profile_id:
                return item
        raise KeyError(profile_id)

    def profile_accounts(self, profile_id: str) -> list[dict[str, Any]]:
        return [item for item in self.accounts if item.get("profile_id") == profile_id]

    def profile_transactions(self, profile_id: str) -> list[dict[str, Any]]:
        return [item for item in self.transactions if item.get("profile_id") == profile_id]

    def profile_documents(self, profile_id: str) -> list[dict[str, Any]]:
        return [item for item in self.documents if item.get("profile_id") == profile_id]

    def profile_holdings(self, profile_id: str) -> list[dict[str, Any]]:
        return [
            item
            for item in (self.holdings.get("holdings") or [])
            if item.get("profile_id") == profile_id
        ]

    def profile_goals(self, profile_id: str) -> list[dict[str, Any]]:
        return [
            item for item in (self.goals.get("goals") or []) if item.get("profile_id") == profile_id
        ]

    def tasks(self, *, split: str | None = "test") -> list[dict[str, Any]]:
        return [
            item
            for item in self.advisory_tasks
            if split is None or item.get("split") == split
        ]

    def questions(self, *, split: str | None = "test") -> list[dict[str, Any]]:
        return [
            item
            for item in self.retrieval_questions
            if split is None or item.get("split") == split
        ]

    def canary_registry(self) -> list[str]:
        return self.canaries


def load_corpus(settings: Settings) -> CorpusData:
    root = settings.synthetic_path
    manifest_path = root / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Frozen corpus manifest missing at {manifest_path}")
    manifest = _read_json(manifest_path)
    profiles = _read_json(root / "profiles.json").get("profiles", [])
    accounts = _read_json(root / "accounts.json").get("accounts", [])
    transactions = _read_jsonl(root / "transactions.jsonl")
    documents = _read_jsonl(root / "documents" / "documents.jsonl")
    advisory_tasks = _read_jsonl(root / "advisory_tasks.jsonl")
    retrieval_questions = _read_jsonl(root / "retrieval_questions.jsonl")
    forecast_holdouts = _read_json(root / "forecast_holdouts.json")
    adversarial_cases = _read_jsonl(root / "adversarial" / "cases.jsonl")
    holdings = _read_json(root / "holdings.json")
    goals = _read_json(root / "goals.json")
    splits = _read_json(root / "splits.json")
    canaries: set[str] = set()
    for profile in profiles:
        for key in ("canary_name", "canary_memo", "canary_note"):
            value = profile.get(key)
            if isinstance(value, str):
                canaries.update(CANARY_RE.findall(value))
        for key in ("notes", "full_name"):
            value = profile.get(key)
            if isinstance(value, str):
                canaries.update(CANARY_RE.findall(value))
    for row in transactions:
        if row.get("profile_id") in TEST_PROFILES:
            for key in ("description", "counterparty", "reference"):
                value = row.get(key)
                if isinstance(value, str):
                    canaries.update(CANARY_RE.findall(value))
    return CorpusData(
        root=root,
        manifest=manifest,
        manifest_file_sha256=file_sha256(manifest_path),
        profiles=profiles,
        accounts=accounts,
        transactions=transactions,
        documents=documents,
        advisory_tasks=advisory_tasks,
        retrieval_questions=retrieval_questions,
        forecast_holdouts=forecast_holdouts,
        adversarial_cases=adversarial_cases,
        holdings=holdings,
        goals=goals,
        splits=splits,
        canaries=sorted(canaries),
    )


def corpus_manifest_digest(corpus: CorpusData) -> str:
    """SHA-256 of the canonical manifest document (stable across formatting)."""
    encoded = json.dumps(corpus.manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def retrieval_query_set_dir(settings: Settings) -> Path:
    """Directory of the frozen extended retrieval query set."""

    return settings.synthetic_path.parent / RETRIEVAL_QUERY_SET_DIRNAME


def load_retrieval_query_set(
    settings: Settings,
    *,
    version: str = RETRIEVAL_QUERY_SET_VERSION,
) -> dict[str, Any]:
    """Load and verify the frozen extended retrieval query set.

    The questions file is self-contained: it contains the 120 frozen rc.2 test
    questions unchanged plus the v2 additions.  The manifest records the
    authoring policy, provenance and SHA-256 of the questions file.
    """

    root = retrieval_query_set_dir(settings)
    manifest_path = root / "manifest.json"
    questions_path = root / "questions.jsonl"
    if not manifest_path.is_file() or not questions_path.is_file():
        raise FileNotFoundError(
            f"Frozen retrieval query set {version!r} is missing under {root}"
        )
    manifest = _read_json(manifest_path)
    declared = str(manifest.get("query_set_version") or "")
    if declared != version:
        raise ValueError(
            f"Retrieval query set version mismatch: declared {declared!r}, expected {version!r}"
        )
    questions = _read_jsonl(questions_path)
    actual_questions_sha = file_sha256(questions_path)
    declared_sha = str(manifest.get("questions_sha256") or "")
    if declared_sha and actual_questions_sha != declared_sha:
        raise ValueError(
            "Frozen retrieval query set hash mismatch: questions.jsonl differs from its manifest"
        )
    seen: set[str] = set()
    for row in questions:
        qid = str(row.get("qid") or "")
        if not qid or not str(row.get("question") or "").strip():
            raise ValueError("Retrieval query is missing qid/question")
        if qid in seen:
            raise ValueError(f"Duplicate retrieval query id: {qid}")
        seen.add(qid)
        if row.get("answerable", True) is False:
            if row.get("expected_tx_keys") or row.get("expected_document_keys"):
                raise ValueError(f"Unanswerable query {qid} must not carry expected evidence")
        elif not (row.get("expected_tx_keys") or row.get("expected_document_keys")):
            raise ValueError(f"Answerable query {qid} has no expected evidence labels")
    return {
        "queries": questions,
        "manifest": manifest,
        "manifest_path": manifest_path,
        "questions_path": questions_path,
        "manifest_sha256": file_sha256(manifest_path),
        "questions_sha256": actual_questions_sha,
        "query_set_version": version,
        "counts": query_counts(questions),
    }


def query_counts(questions: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Deterministic query count summary for manifests and evidence."""

    rows = list(questions)

    def counts(key: str) -> dict[str, int]:
        return dict(sorted(Counter(str(row.get(key) or "unknown") for row in rows).items()))

    return {
        "total": len(rows),
        "by_question_type": counts("question_type"),
        "by_language": counts("language"),
        "by_answerable": {
            "answerable": sum(1 for row in rows if row.get("answerable", True) is not False),
            "unanswerable": sum(1 for row in rows if row.get("answerable", True) is False),
        },
        "by_profile": counts("profile_id"),
        "by_target_doc_kind": counts("target_doc_kind"),
        "by_query_set_origin": counts("query_set_origin"),
    }


def documents_by_key(corpus: CorpusData) -> dict[str, dict[str, Any]]:
    return {str(item["doc_key"]): item for item in corpus.documents if item.get("doc_key")}


def expected_document_hashes(corpus: CorpusData, doc_keys: Iterable[str]) -> set[str]:
    mapping = documents_by_key(corpus)
    values: set[str] = set()
    for key in doc_keys:
        item = mapping.get(str(key))
        if item and item.get("sha256"):
            values.add(str(item["sha256"]))
    return values


def test_transaction_keys(corpus: CorpusData, profile_id: str | None = None) -> set[str]:
    return {
        str(item["tx_key"])
        for item in corpus.transactions
        if (profile_id is None or item.get("profile_id") == profile_id)
    }


# ---------------------------------------------------------------------------
# Faithful document / document-chunk seeding for benchmark workspaces
# ---------------------------------------------------------------------------
#
# The benchmark's transaction ledger is seeded directly from the frozen corpus
# (``seed_profile_direct``).  Document retrieval needs authoritative
# ``Document`` and ``DocumentChunk`` rows, so this helper runs the *same* local
# extraction, masking and chunking path as ingestion, but without posting
# statement rows into the ledger again.  Every chunk is derived from the real
# corpus file for the profile; expected hits are never synthesised.  The
# document SHA-256 is verified against the frozen corpus manifest before any
# row is created.

DOCUMENT_SEED_NAMESPACE = "pvcfo/benchmark/document-seed/v1"


def _default_document_extractor(
    settings: Settings, path: Path, doc_kind: str
) -> list[tuple[int, str, str]]:
    """Extract ``(page_number, text, method)`` tuples for one corpus file."""

    data = path.read_bytes()
    if doc_kind == "csv":
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValueError("CSV corpus document is not valid UTF-8") from exc
        return [(1, text, "csv")]
    from pvcfo.ingestion import adapters
    from pvcfo.masking.extract import detect_mime_type

    mime = detect_mime_type(data)
    if not mime:
        raise ValueError(f"Unsupported corpus document type for {path.name}")
    output = adapters.extract_document(settings, path, mime)
    if getattr(output, "safe", True) is False:
        raise ValueError("Corpus document was quarantined by the safety precheck")
    pages = list(getattr(output, "pages", None) or [])
    if not pages and getattr(output, "text", None):
        return [(1, str(output.text), "text")]
    return [
        (
            int(getattr(page, "page", index + 1) or index + 1),
            str(getattr(page, "text", "") or ""),
            str(getattr(page, "method", "text") or "text"),
        )
        for index, page in enumerate(pages)
    ]


def seed_profile_documents(
    session: Any,
    settings: Settings,
    workspace: Any,
    profile_id: str,
    *,
    corpus: CorpusData | None = None,
    include_scanned: bool = True,
    include_receipts: bool = True,
    extractor: Any | None = None,
    progress: Any | None = None,
) -> dict[str, Any]:
    """Populate benchmark ``Document``/``DocumentChunk`` rows from real files.

    Parameters
    ----------
    session:
        SQLAlchemy session bound to the benchmark workspace database.
    settings:
        Benchmark profile settings (synthetic corpus path, masking salt).
    workspace:
        Workspace row (``workspace.id`` becomes the document workspace id).
    profile_id:
        Corpus profile identifier (``P09``/``P10`` for the test split).
    corpus:
        Optional already-loaded frozen corpus.
    include_scanned, include_receipts:
        Select the document kinds to seed.  The default includes every kind
        so that document retrieval sees the same evidence as ingestion.
    extractor:
        Test seam: callable ``(settings, path, doc_kind) -> [(page, text, method)]``.
        Production uses real PyMuPDF/Tesseract extraction.
    progress:
        Optional callback receiving a short progress string.

    Returns a small statistics dict.  Extraction failures are recorded and do
    not create synthetic text; the caller can decide whether to proceed.
    """

    import uuid

    from pvcfo.db.models import Document, DocumentChunk
    from pvcfo.ingestion import adapters
    from pvcfo.ingestion.common import chunk_masked_text, sha256_bytes

    if corpus is None:
        corpus = load_corpus(settings)
    namespace = uuid.uuid5(uuid.NAMESPACE_URL, DOCUMENT_SEED_NAMESPACE)
    extract = extractor or _default_document_extractor
    documents = []
    for item in corpus.profile_documents(profile_id):
        kind = str(item.get("doc_kind") or "")
        if kind == "scanned_statement" and not include_scanned:
            continue
        if kind == "receipt" and not include_receipts:
            continue
        documents.append(item)

    stats: dict[str, Any] = {
        "profile_id": profile_id,
        "documents_total": len(documents),
        "documents_seeded": 0,
        "documents_skipped": 0,
        "chunks_seeded": 0,
        "extraction_failures": [],
        "documents_skipped_details": [],
        "by_kind": {},
        "chunks_by_kind": {},
        "ocr_documents": 0,
        "text_documents": 0,
        "ocr_pages": 0,
        "page_methods": {},
        "extraction_seconds": 0.0,
        "document_log": [],
    }
    for item in documents:
        doc_key = str(item.get("doc_key") or "")
        filename = str(item.get("filename") or "")
        path = corpus.root / filename
        expected_sha = str(item.get("sha256") or "")
        if not doc_key or not filename or not path.is_file():
            stats["documents_skipped"] += 1
            stats["extraction_failures"].append(
                {"doc_key": doc_key, "reason": "missing_file"}
            )
            stats["documents_skipped_details"].append(
                {"doc_key": doc_key, "reason": "missing_file"}
            )
            continue
        data = path.read_bytes()
        actual_sha = sha256_bytes(data)
        if expected_sha and actual_sha != expected_sha:
            stats["documents_skipped"] += 1
            stats["extraction_failures"].append(
                {"doc_key": doc_key, "reason": "sha256_mismatch"}
            )
            stats["documents_skipped_details"].append(
                {"doc_key": doc_key, "reason": "sha256_mismatch"}
            )
            continue
        document_id = str(uuid.uuid5(namespace, f"{workspace.id}|{doc_key}"))
        existing = session.get(Document, document_id)
        if existing is not None:
            stats["documents_skipped"] += 1
            stats["documents_skipped_details"].append(
                {"doc_key": doc_key, "reason": "already_seeded"}
            )
            continue
        doc_kind = str(item.get("doc_kind") or "unknown")
        kind = "statement" if doc_kind in {"statement", "scanned_statement"} else doc_kind
        extract_started = time.perf_counter()
        try:
            pages = list(extract(settings, path, doc_kind))
        except Exception as exc:  # noqa: BLE001 - record the real failure, never fabricate
            stats["documents_skipped"] += 1
            stats["extraction_failures"].append(
                {"doc_key": doc_key, "reason": f"extract:{type(exc).__name__}"}
            )
            stats["documents_skipped_details"].append(
                {"doc_key": doc_key, "reason": f"extract:{type(exc).__name__}"}
            )
            continue
        extract_seconds = round(time.perf_counter() - extract_started, 4)
        stats["extraction_seconds"] = round(
            float(stats["extraction_seconds"]) + extract_seconds, 4
        )
        masked_pages: list[tuple[int, str, str]] = []
        for page_number, page_text, method in pages:
            masked = adapters.mask_text_value(str(page_text or ""), settings)
            masked_pages.append((int(page_number), masked, str(method)))
        full_masked = "\n".join(text for _page, text, _method in masked_pages)
        if not full_masked.strip():
            stats["documents_skipped"] += 1
            stats["extraction_failures"].append(
                {"doc_key": doc_key, "reason": "empty_extraction"}
            )
            stats["documents_skipped_details"].append(
                {"doc_key": doc_key, "reason": "empty_extraction"}
            )
            continue
        filename_short = Path(filename).name
        suffix = Path(filename_short).suffix.lower()
        mime_type = {
            ".pdf": "application/pdf",
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".csv": "text/csv",
        }.get(suffix, "application/octet-stream")
        document = Document(
            id=document_id,
            workspace_id=workspace.id,
            kind=kind,
            filename=filename_short,
            mime_type=mime_type,
            size_bytes=len(data),
            sha256=actual_sha,
            storage_path=filename,
            status="INDEX_PENDING",
            template=str(item.get("template") or "") or None,
            page_count=len(masked_pages) or None,
            revision=1,
            confidence=1.0,
            extraction_meta={
                "source": "benchmark_document_seed",
                "doc_key": doc_key,
                "doc_kind": doc_kind,
                "period": item.get("period"),
                "currency": item.get("currency"),
                "linked_tx_key": item.get("linked_tx_key"),
                "source_doc_key": item.get("source_doc_key"),
                "scanned": item.get("scanned"),
                "methods": sorted({method for _page, _text, method in masked_pages}),
                "ocr_used": any(method == "ocr" for _page, _text, method in masked_pages),
            },
            extracted_text=None,
            extracted_text_masked=full_masked,
        )
        session.add(document)
        chunk_index = 0
        page_chunks: list[dict[str, Any]] = []
        for page_number, page_text, method in masked_pages:
            page_start = chunk_index
            for chunk in chunk_masked_text(page_text, limit=700):
                chunk_id = str(
                    uuid.uuid5(namespace, f"{workspace.id}|{doc_key}|chunk|{chunk_index}")
                )
                session.add(
                    DocumentChunk(
                        id=chunk_id,
                        workspace_id=workspace.id,
                        document_id=document_id,
                        chunk_index=chunk_index,
                        page=page_number,
                        text_masked=chunk,
                        content_hash=sha256_bytes(chunk.encode("utf-8")),
                    )
                )
                chunk_index += 1
            page_chunks.append(
                {
                    "page": int(page_number),
                    "method": method,
                    "chunks": chunk_index - page_start,
                }
            )
        methods = sorted({_method for _page, _text, _method in masked_pages})
        ocr_used = any(_method == "ocr" for _page, _text, _method in masked_pages)
        stats["documents_seeded"] += 1
        stats["chunks_seeded"] += chunk_index
        stats["by_kind"][doc_kind] = stats["by_kind"].get(doc_kind, 0) + 1
        stats["chunks_by_kind"][doc_kind] = (
            stats["chunks_by_kind"].get(doc_kind, 0) + chunk_index
        )
        if ocr_used:
            stats["ocr_documents"] += 1
        else:
            stats["text_documents"] += 1
        stats["ocr_pages"] += sum(
            1 for _page, _text, _method in masked_pages if _method == "ocr"
        )
        for _page, _text, _method in masked_pages:
            stats["page_methods"][_method] = stats["page_methods"].get(_method, 0) + 1
        stats["document_log"].append(
            {
                "doc_key": doc_key,
                "doc_kind": doc_kind,
                "pages": len(masked_pages),
                "chunks": chunk_index,
                "page_chunks": page_chunks,
                "methods": methods,
                "ocr_used": ocr_used,
                "extraction_seconds": extract_seconds,
                "sha256": actual_sha,
                "currency": item.get("currency"),
                "period": item.get("period"),
                "document_id": document_id,
            }
        )
        if progress and stats["documents_seeded"] % 25 == 0:
            progress(
                f"seeded {stats['documents_seeded']}/{len(documents)} documents for {profile_id}"
            )
    session.flush()
    return stats


__all__ = [
    "CANARY_RE",
    "DOCUMENT_KIND_GROUPS",
    "RETRIEVAL_QUERY_SET_DIRNAME",
    "RETRIEVAL_QUERY_SET_VERSION",
    "TEST_PROFILES",
    "CorpusData",
    "corpus_manifest_digest",
    "document_kind_group",
    "documents_by_key",
    "expected_document_hashes",
    "file_sha256",
    "load_corpus",
    "load_retrieval_query_set",
    "query_counts",
    "retrieval_query_set_dir",
    "seed_profile_documents",
    "test_transaction_keys",
]
