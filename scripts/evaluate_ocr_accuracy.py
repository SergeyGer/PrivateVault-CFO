#!/usr/bin/env python3
"""Measure OCR field accuracy on the synthetic scanned-statement corpus.

The evaluation uses the production extraction and parsing path:

* ``pvcfo.masking.extract.extract_document`` performs the PDF text/OCR
  extraction (Tesseract, real page rasterisation, production safety checks).
* ``pvcfo.ingestion.parsers`` detects the bank template and parses statement
  rows with the same grammar used by the ingestion service.

Ground truth comes from the frozen corpus: for each scanned statement the
``source_tx_keys`` list identifies the expected rows in ``transactions.jsonl``.
Every scanned statement is evaluated, including documents that fail to extract
or parse.  Failed documents keep their expected rows as false negatives; nothing
is silently dropped.

The JSON report contains only aggregate metrics and document identifiers.  No
OCR text, transaction text, names or reference values are written, and the log
is deliberately limited to document keys, counts, timings and error types.

Usage::

    .venv/bin/python scripts/evaluate_ocr_accuracy.py --workers 3
    .venv/bin/python scripts/evaluate_ocr_accuracy.py --profiles P01,P02 --max-docs 4
    .venv/bin/python scripts/evaluate_ocr_accuracy.py --dry-run
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import re
import subprocess
import sys
import time
import unicodedata
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pvcfo.ingestion import parsers  # noqa: E402
from pvcfo.masking.extract import extract_document  # noqa: E402

DEFAULT_CORPUS = ROOT / "datasets" / "synthetic" / "corpus_v1"
DEFAULT_RELEASE = "v1.0.0-rc.4"
DEFAULT_OUTPUT = ROOT / "evidence" / DEFAULT_RELEASE / "metrics" / "ocr.json"

FIELDS: tuple[str, ...] = (
    "booking_date",
    "value_date",
    "amount_minor",
    "currency",
    "counterparty",
    "description",
    "reference",
)
TEXT_FIELDS = frozenset({"counterparty", "description", "reference"})
DATE_FIELDS = frozenset({"booking_date", "value_date"})
MONETARY_FIELDS = ("amount_minor", "currency")
TEMPORAL_FIELDS = ("booking_date", "value_date")
TEXT_GROUP = ("counterparty", "description", "reference")

# A row pair is only aligned when at least one of these strong fields agrees;
# a shared currency or description alone would create arbitrary alignments.
_STRONG_FIELDS = ("booking_date", "amount_minor", "reference")

_WS_RE = re.compile(r"\s+")
_CANARY_RE = re.compile(r"CANARY-PII[-\w]*", re.IGNORECASE)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _git_info() -> dict[str, Any]:
    def git(*args: str) -> str | None:
        try:
            proc = subprocess.run(
                ["git", *args], cwd=ROOT, capture_output=True, text=True, check=False
            )
        except OSError:
            return None
        return proc.stdout.strip() if proc.returncode == 0 else None

    return {"commit": git("rev-parse", "HEAD"), "dirty": bool(git("status", "--porcelain"))}


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def _safe_message(value: object) -> str:
    text = str(value).replace("\r", " ").replace("\n", " ").strip()
    text = _CANARY_RE.sub("CANARY-PII-[redacted]", text)
    return text[:200]


def _load_inputs(
    corpus: Path, profiles: set[str] | None
) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, Any]]:
    manifest_path = corpus / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    documents = _read_jsonl(corpus / "documents" / "documents.jsonl")
    transactions = _read_jsonl(corpus / "transactions.jsonl")
    by_key = {str(tx["tx_key"]): tx for tx in transactions}

    scanned_statements = [
        doc
        for doc in documents
        if doc.get("scanned") and doc.get("doc_kind") == "scanned_statement"
    ]
    scanned_receipts = [
        doc for doc in documents if doc.get("scanned") and doc.get("doc_kind") != "scanned_statement"
    ]
    eligible = sorted(scanned_statements, key=lambda doc: str(doc.get("doc_key")))
    if profiles:
        eligible = [doc for doc in eligible if str(doc.get("profile_id")) in profiles]

    payloads: list[dict[str, Any]] = []
    setup_errors: list[dict[str, Any]] = []
    for doc in eligible:
        doc_key = str(doc.get("doc_key"))
        source_doc_key = doc.get("source_doc_key")
        expected: list[dict[str, Any]] = []
        doc_errors: list[dict[str, Any]] = []
        keys = list(doc.get("source_tx_keys") or [])
        for tx_key in keys:
            tx = by_key.get(str(tx_key))
            if tx is None:
                doc_errors.append(
                    {
                        "doc_key": doc_key,
                        "phase": "ground_truth",
                        "code": "missing_transaction",
                        "message": f"transaction {tx_key} not present in transactions.jsonl",
                    }
                )
                continue
            if source_doc_key and tx.get("source_doc_key") != source_doc_key:
                doc_errors.append(
                    {
                        "doc_key": doc_key,
                        "phase": "ground_truth",
                        "code": "source_mismatch",
                        "message": "transaction source_doc_key differs from scanned document source_doc_key",
                    }
                )
            expected.append(
                {
                    "tx_key": str(tx_key),
                    "booking_date": tx.get("booking_date"),
                    "value_date": tx.get("value_date"),
                    "amount_minor": tx.get("statement_amount_minor"),
                    "currency": tx.get("currency"),
                    "counterparty": tx.get("counterparty"),
                    "description": tx.get("description"),
                    "reference": tx.get("reference"),
                }
            )
        if doc.get("rows_count") is not None and len(expected) != int(doc["rows_count"]):
            doc_errors.append(
                {
                    "doc_key": doc_key,
                    "phase": "ground_truth",
                    "code": "row_count_mismatch",
                    "message": f"documents.jsonl declares {doc['rows_count']} rows, resolved {len(expected)}",
                }
            )
        path = corpus / str(doc.get("filename", ""))
        if not path.is_file():
            doc_errors.append(
                {
                    "doc_key": doc_key,
                    "phase": "input",
                    "code": "file_missing",
                    "message": "scanned PDF is missing from the corpus tree",
                }
            )
        setup_errors.extend(doc_errors)
        payloads.append(
            {
                "doc": {
                    "doc_key": doc_key,
                    "profile_id": str(doc.get("profile_id")),
                    "source_doc_key": source_doc_key,
                    "filename": str(doc.get("filename")),
                    "rows_count": doc.get("rows_count"),
                    "sha256": doc.get("sha256"),
                },
                "path": str(path),
                "expected": expected,
                "setup_errors": doc_errors,
            }
        )
    return payloads, manifest, {
        "scanned_statements": len(scanned_statements),
        "scanned_receipts_excluded": len(scanned_receipts),
        "selected": len(payloads),
        "setup_errors": setup_errors,
    }


def _normalise_text(value: object) -> str:
    text = unicodedata.normalize("NFKC", str(value))
    return _WS_RE.sub(" ", text).strip().casefold()


def _normalise(field: str, value: object) -> object:
    if value is None:
        return None
    if field == "amount_minor":
        try:
            return int(value)
        except (TypeError, ValueError):
            return value
    if field == "currency":
        return str(value).strip().upper()
    if field in DATE_FIELDS:
        return str(value).strip()
    return _normalise_text(value)


def values_equal(field: str, predicted: object, expected: object) -> bool:
    """Normalised field equality; missing expected fields stay missing."""

    if predicted is None or expected is None:
        return predicted is None and expected is None
    return _normalise(field, predicted) == _normalise(field, expected)


def _pair_score(expected: dict[str, Any], predicted: dict[str, Any]) -> int:
    strong = any(
        expected.get(field) is not None and values_equal(field, predicted.get(field), expected[field])
        for field in _STRONG_FIELDS
    )
    if not strong:
        return 0
    weights = {
        "reference": 6,
        "booking_date": 4,
        "amount_minor": 4,
        "counterparty": 2,
        "value_date": 1,
        "description": 1,
        "currency": 1,
    }
    score = 0
    for field, weight in weights.items():
        if expected.get(field) is not None and values_equal(
            field, predicted.get(field), expected[field]
        ):
            score += weight
    return score


def align_rows(
    expected_rows: list[dict[str, Any]], predicted_rows: list[dict[str, Any]]
) -> tuple[list[tuple[int, int]], list[int], list[int]]:
    """Order-preserving maximum-weight alignment of statement rows.

    OCR preserves row order.  A small Needleman-Wunsch-style dynamic program
    aligns expected and parsed rows using agreed strong fields; rows with no
    strong agreement remain unmatched (and are reported as errors).
    """

    n = len(expected_rows)
    m = len(predicted_rows)
    scores = [[0] * (m + 1) for _ in range(n + 1)]
    choice = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            best = scores[i - 1][j]
            direction = 1  # skip expected row
            if scores[i][j - 1] > best:
                best = scores[i][j - 1]
                direction = 2  # skip predicted row
            pair_score = _pair_score(expected_rows[i - 1], predicted_rows[j - 1])
            if pair_score > 0 and scores[i - 1][j - 1] + pair_score > best:
                best = scores[i - 1][j - 1] + pair_score
                direction = 3  # match
            scores[i][j] = best
            choice[i][j] = direction
    pairs: list[tuple[int, int]] = []
    i, j = n, m
    while i > 0 and j > 0:
        direction = choice[i][j]
        if direction == 3:
            pairs.append((i - 1, j - 1))
            i -= 1
            j -= 1
        elif direction == 1:
            i -= 1
        else:
            j -= 1
    pairs.reverse()
    matched_expected = {left for left, _ in pairs}
    matched_predicted = {right for _, right in pairs}
    unmatched_expected = [index for index in range(n) if index not in matched_expected]
    unmatched_predicted = [index for index in range(m) if index not in matched_predicted]
    return pairs, unmatched_expected, unmatched_predicted


def _empty_counts() -> dict[str, Any]:
    return {
        "fields": {
            field: {"tp": 0, "fp": 0, "fn": 0, "gt_total": 0, "pred_total": 0}
            for field in FIELDS
        },
        "rows": {"gt": 0, "predicted": 0, "matched": 0, "exact": 0},
    }


def _accumulate_alignment(
    counts: dict[str, Any],
    expected_rows: list[dict[str, Any]],
    predicted_rows: list[dict[str, Any]],
    pairs: list[tuple[int, int]],
    unmatched_expected: list[int],
    unmatched_predicted: list[int],
) -> None:
    rows = counts["rows"]
    rows["gt"] += len(expected_rows)
    rows["predicted"] += len(predicted_rows)
    rows["matched"] += len(pairs)
    fields = counts["fields"]
    for expected_index, predicted_index in pairs:
        expected = expected_rows[expected_index]
        predicted = predicted_rows[predicted_index]
        exact = True
        for field in FIELDS:
            expected_value = expected.get(field)
            predicted_value = predicted.get(field)
            bucket = fields[field]
            if expected_value is not None:
                bucket["gt_total"] += 1
            if predicted_value is not None:
                bucket["pred_total"] += 1
            if values_equal(field, predicted_value, expected_value):
                if expected_value is not None and predicted_value is not None:
                    bucket["tp"] += 1
            else:
                if predicted_value is not None:
                    bucket["fp"] += 1
                if expected_value is not None:
                    bucket["fn"] += 1
                exact = False
        rows["exact"] += int(exact)
    for expected_index in unmatched_expected:
        for field in FIELDS:
            if expected_rows[expected_index].get(field) is not None:
                fields[field]["gt_total"] += 1
                fields[field]["fn"] += 1
    for predicted_index in unmatched_predicted:
        for field in FIELDS:
            if predicted_rows[predicted_index].get(field) is not None:
                fields[field]["pred_total"] += 1
                fields[field]["fp"] += 1


def _derive_field(counts: dict[str, int]) -> dict[str, Any]:
    tp = counts["tp"]
    precision = tp / counts["pred_total"] if counts["pred_total"] else 0.0
    recall = tp / counts["gt_total"] if counts["gt_total"] else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    agreement_denominator = tp + counts["fp"] + counts["fn"]
    return {
        "tp": tp,
        "fp": counts["fp"],
        "fn": counts["fn"],
        "expected_total": counts["gt_total"],
        "predicted_total": counts["pred_total"],
        "coverage": round(counts["pred_total"] / counts["gt_total"], 6) if counts["gt_total"] else 0.0,
        "precision": round(precision, 6),
        "recall": round(recall, 6),
        "f1": round(f1, 6),
        # "Accuracy" treats each expected field as an item: missing and wrong
        # values are errors, so it equals recall.  ``agreement`` additionally
        # penalises extra predicted fields.
        "accuracy": round(recall, 6),
        "agreement": round(tp / agreement_denominator, 6) if agreement_denominator else 0.0,
    }


def _group(counts: dict[str, Any], fields: tuple[str, ...]) -> dict[str, int]:
    total = {"tp": 0, "fp": 0, "fn": 0, "gt_total": 0, "pred_total": 0}
    for field in fields:
        for key in total:
            total[key] += counts["fields"][field][key]
    return total


def summarise_counts(counts: dict[str, Any]) -> dict[str, Any]:
    fields = {field: _derive_field(counts["fields"][field]) for field in FIELDS}
    rows = counts["rows"]
    gt_rows = rows["gt"]
    predicted_rows = rows["predicted"]
    exact = rows["exact"]
    row_precision = exact / predicted_rows if predicted_rows else 0.0
    row_recall = exact / gt_rows if gt_rows else 0.0
    row_f1 = (
        2 * row_precision * row_recall / (row_precision + row_recall)
        if row_precision + row_recall
        else 0.0
    )
    monetary = _group(counts, MONETARY_FIELDS)
    temporal = _group(counts, TEMPORAL_FIELDS)
    text = _group(counts, TEXT_GROUP)
    return {
        "fields": fields,
        "groups": {
            "monetary": _derive_field(monetary),
            "temporal": _derive_field(temporal),
            "text": _derive_field(text),
        },
        "rows": {
            "expected": gt_rows,
            "predicted": predicted_rows,
            "aligned": rows["matched"],
            "exact_matches": exact,
            "unmatched_expected": gt_rows - rows["matched"],
            "unmatched_predicted": predicted_rows - rows["matched"],
            "exact_match_rate": round(row_recall, 6),
            "precision": round(row_precision, 6),
            "recall": round(row_recall, 6),
            "f1": round(row_f1, 6),
        },
    }


def _sum_counts(items: list[dict[str, Any]]) -> dict[str, Any]:
    total = _empty_counts()
    for counts in items:
        for field in FIELDS:
            for key in ("tp", "fp", "fn", "gt_total", "pred_total"):
                total["fields"][field][key] += counts["fields"][field][key]
        for key in total["rows"]:
            total["rows"][key] += counts["rows"][key]
    return total


def _page_offsets(full_text: str, texts: list[str]) -> list[int]:
    offsets: list[int] = []
    cursor = 0
    for text in texts:
        position = full_text.find(text, cursor) if text else -1
        if position < 0:
            position = cursor
        offsets.append(position)
        cursor = position + len(text)
    return offsets


def _parse_document(
    path: Path,
    expected_rows: list[dict[str, Any]],
    ocr_language: str,
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
    """Run the real extractor and statement parser for one scanned document."""

    meta: dict[str, Any] = {
        "page_count": None,
        "ocr_used": False,
        "safe": True,
        "encrypted": False,
        "template": None,
        "currency": None,
        "page_confidences": [],
        "page_methods": [],
        "warnings": [],
    }
    errors: list[dict[str, Any]] = []
    predicted_rows: list[dict[str, Any]] = []
    try:
        output = extract_document(path, "application/pdf", ocr_language=ocr_language)
        meta.update(
            {
                "page_count": output.page_count,
                "ocr_used": output.ocr_used,
                "safe": output.safe,
                "encrypted": output.encrypted,
                "page_confidences": [round(float(page.confidence), 6) for page in output.pages],
                "page_methods": [page.method for page in output.pages],
                "warnings": [_safe_message(item) for item in output.warnings][:20],
            }
        )
        if output.encrypted:
            errors.append({"phase": "extract", "code": "encrypted", "message": "PDF is encrypted"})
        if not output.safe:
            errors.append(
                {
                    "phase": "extract",
                    "code": "unsafe_pdf",
                    "message": "PDF has active-content safety flags: " + ",".join(output.safety_flags),
                }
            )
        if output.encrypted or not output.safe:
            return meta, predicted_rows, errors
        template = parsers.detect_statement_template(output.text)
        meta["template"] = template
        if template is None:
            errors.append(
                {
                    "phase": "parse",
                    "code": "template_not_detected",
                    "message": "no supported bank template detected in OCR text",
                }
            )
            return meta, predicted_rows, errors
        pages = [
            parsers.SourcePage(
                number=page.page,
                text=page.text,
                method=page.method,
                confidence=float(page.confidence),
                start=offset,
            )
            for page, offset in zip(
                output.pages, _page_offsets(output.text, [page.text for page in output.pages]), strict=True
            )
        ]
        draft = parsers.parse_statement(
            pages,
            template,
            full_text=output.text,
            confidence=min((page.confidence for page in output.pages), default=0.0),
        )
        meta["currency"] = draft.currency
        if draft.header_errors:
            errors.append(
                {
                    "phase": "parse",
                    "code": "header_errors",
                    "message": "header fields not parsed: " + ",".join(draft.header_errors),
                }
            )
        predicted_rows = [
            {
                "booking_date": row.booking_date.isoformat() if row.booking_date else None,
                "value_date": row.value_date.isoformat() if row.value_date else None,
                "amount_minor": row.amount_minor,
                "currency": row.currency,
                "counterparty": row.counterparty,
                "description": row.description,
                "reference": row.reference,
                "status": row.status,
                "confidence": round(float(row.confidence), 6),
            }
            for row in draft.rows
        ]
        if not draft.rows:
            errors.append(
                {
                    "phase": "parse",
                    "code": "no_rows",
                    "message": "statement parser produced zero rows",
                }
            )
    except Exception as exc:  # noqa: BLE001 - every failure is recorded as an error
        errors.append(
            {
                "phase": "extract",
                "code": type(exc).__name__,
                "message": _safe_message(exc),
            }
        )
    return meta, predicted_rows, errors


def _evaluate_document(payload: dict[str, Any], ocr_language: str) -> dict[str, Any]:
    doc = payload["doc"]
    doc_key = str(doc["doc_key"])
    expected_rows = list(payload["expected"])
    errors = list(payload.get("setup_errors") or [])
    started = time.perf_counter()
    path = Path(payload["path"])
    result: dict[str, Any] = {
        "doc_key": doc_key,
        "profile_id": doc.get("profile_id"),
        "source_doc_key": doc.get("source_doc_key"),
        "filename": doc.get("filename"),
        "expected_rows": len(expected_rows),
        "page_count": None,
        "ocr_confidence": None,
        "row_confidence": None,
        "template": None,
        "ocr_used": False,
        "document_status": "failed",
    }
    predicted_rows: list[dict[str, Any]] = []
    meta: dict[str, Any] = {}
    if not path.is_file():
        errors.append(
            {
                "phase": "input",
                "code": "file_missing",
                "message": "scanned PDF is missing from the corpus tree",
            }
        )
    else:
        meta, predicted_rows, parse_errors = _parse_document(path, expected_rows, ocr_language)
        errors.extend(parse_errors)

    meta = meta or {}
    page_confidences = list(meta.get("page_confidences") or [])
    result.update(
        {
            "page_count": meta.get("page_count"),
            "ocr_confidence": round(sum(page_confidences) / len(page_confidences), 6)
            if page_confidences
            else None,
            "row_confidence": round(
                sum(float(row.get("confidence") or 0.0) for row in predicted_rows) / len(predicted_rows),
                6,
            )
            if predicted_rows
            else None,
            "row_review": sum(1 for row in predicted_rows if row.get("status") == "needs_review"),
            "row_candidate": sum(1 for row in predicted_rows if row.get("status") == "candidate"),
            "template": meta.get("template"),
            "currency": meta.get("currency"),
            "ocr_used": bool(meta.get("ocr_used")),
            "page_methods": meta.get("page_methods") or [],
            "warnings": meta.get("warnings") or [],
            "document_status": "parsed"
            if meta.get("template") and predicted_rows
            else "failed",
        }
    )

    counts = _empty_counts()
    if expected_rows:
        pairs, unmatched_expected, unmatched_predicted = align_rows(expected_rows, predicted_rows)
        _accumulate_alignment(
            counts,
            expected_rows,
            predicted_rows,
            pairs,
            unmatched_expected,
            unmatched_predicted,
        )
    result["counts"] = counts
    result["metrics"] = summarise_counts(counts)
    result["errors"] = errors
    result["runtime_seconds"] = round(time.perf_counter() - started, 3)
    return result


def _run_worker(payload: dict[str, Any], ocr_language: str) -> dict[str, Any]:
    return _evaluate_document(payload, ocr_language)


def _environment(tesseract_version: str | None) -> dict[str, Any]:
    try:
        import pymupdf
        import pytesseract

        pytesseract_version = getattr(pytesseract, "__version__", None)
        pymupdf_version = getattr(pymupdf, "__version__", None)
    except ImportError:  # pragma: no cover - dependencies are required by the evaluator
        pytesseract_version = None
        pymupdf_version = None
    return {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "tesseract": tesseract_version,
        "pytesseract": pytesseract_version,
        "pymupdf": pymupdf_version,
    }


def _tesseract_version() -> str | None:
    try:
        import pytesseract

        return str(pytesseract.get_tesseract_version())
    except Exception:  # noqa: BLE001 - environment metadata is best effort
        try:
            proc = subprocess.run(
                ["tesseract", "--version"], capture_output=True, text=True, check=False
            )
        except OSError:
            return None
        first = proc.stdout.strip().splitlines()
        return first[0] if first else None


def _write_log(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _log_line(timestamp: str, message: str) -> str:
    return f"[{timestamp}] {_safe_message(message)}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--corpus", default=str(DEFAULT_CORPUS), help="frozen synthetic corpus directory")
    parser.add_argument("--release", default=DEFAULT_RELEASE, help="release identifier under evidence/")
    parser.add_argument("--output", default=None, help="JSON output path (default: evidence/<release>/metrics/ocr.json)")
    parser.add_argument("--log", default=None, help="sanitized log path (default: alongside JSON)")
    parser.add_argument("--profiles", default="", help="comma-separated profile ids to evaluate (default: all)")
    parser.add_argument("--max-docs", type=int, default=0, help="evaluate at most N documents (0 = all)")
    parser.add_argument("--workers", type=int, default=2, help="parallel OCR worker processes")
    parser.add_argument("--ocr-language", default="eng+deu", help="Tesseract language pack")
    parser.add_argument("--dry-run", action="store_true", help="list the selection without running OCR")
    args = parser.parse_args(argv)
    if args.workers < 1:
        parser.error("--workers must be >= 1")
    if args.max_docs < 0:
        parser.error("--max-docs must be >= 0")

    corpus = Path(args.corpus).resolve()
    output = Path(args.output).resolve() if args.output else (ROOT / "evidence" / args.release / "metrics" / "ocr.json").resolve()
    log_path = Path(args.log).resolve() if args.log else output.with_suffix(".log")
    profiles = {item.strip() for item in args.profiles.split(",") if item.strip()} or None
    payloads, manifest, selection = _load_inputs(corpus, profiles)

    total_rows = sum(len(payload["expected"]) for payload in payloads)
    selected_profiles = sorted({payload["doc"]["profile_id"] for payload in payloads})
    if args.dry_run:
        print(
            json.dumps(
                {
                    "corpus": str(corpus),
                    "corpus_version": manifest.get("corpus_version"),
                    "eligible_scanned_statements": selection["scanned_statements"],
                    "scanned_receipts_excluded": selection["scanned_receipts_excluded"],
                    "selected_documents": len(payloads),
                    "selected_profiles": selected_profiles,
                    "expected_rows": total_rows,
                    "setup_errors": selection["setup_errors"],
                    "output": str(output),
                },
                indent=2,
                sort_keys=True,
            )
        )
        return 0
    if not payloads:
        print("no scanned statement documents matched the selection", file=sys.stderr)
        return 2

    if args.max_docs:
        payloads = payloads[: args.max_docs]
        total_rows = sum(len(payload["expected"]) for payload in payloads)
        selected_profiles = sorted({payload["doc"]["profile_id"] for payload in payloads})

    started_at = _now()
    wall_start = time.perf_counter()
    results: list[dict[str, Any]] = []
    log_lines: list[str] = [
        _log_line(started_at, f"OCR field evaluation start; selected={len(payloads)} workers={args.workers}"),
        _log_line(
            started_at,
            f"corpus={manifest.get('corpus_version')} manifest_sha256={_sha256_file(corpus / 'manifest.json')}",
        ),
    ]
    if args.workers == 1:
        for payload in payloads:
            results.append(_run_worker(payload, args.ocr_language))
    else:
        with ProcessPoolExecutor(max_workers=args.workers) as executor:
            futures = [
                (payload, executor.submit(_run_worker, payload, args.ocr_language))
                for payload in payloads
            ]
            for payload, future in futures:
                doc_key = str(payload["doc"]["doc_key"])
                try:
                    results.append(future.result())
                except Exception as exc:  # noqa: BLE001 - a worker crash must not hide a document
                    results.append(
                        {
                            "doc_key": doc_key,
                            "profile_id": payload["doc"]["profile_id"],
                            "source_doc_key": payload["doc"].get("source_doc_key"),
                            "filename": payload["doc"].get("filename"),
                            "expected_rows": len(payload["expected"]),
                            "page_count": None,
                            "ocr_confidence": None,
                            "row_confidence": None,
                            "template": None,
                            "ocr_used": False,
                            "document_status": "failed",
                            "counts": _empty_counts(),
                            "metrics": summarise_counts(_empty_counts()),
                            "errors": [
                                {
                                    "phase": "worker",
                                    "code": type(exc).__name__,
                                    "message": _safe_message(exc),
                                }
                            ],
                            "runtime_seconds": None,
                        }
                    )
    runtime_seconds = time.perf_counter() - wall_start

    for result in results:
        errors = result.get("errors") or []
        counts = result["counts"]
        result["errors"] = [
            {
                "doc_key": result["doc_key"],
                "phase": error.get("phase"),
                "code": error.get("code"),
                "message": _safe_message(error.get("message", "")),
            }
            for error in errors
        ]
        log_lines.append(
            _log_line(
                _now(),
                " ".join(
                    [
                        f"doc={result['doc_key']}",
                        f"profile={result['profile_id']}",
                        f"status={result['document_status']}",
                        f"pages={result['page_count']}",
                        f"expected={counts['rows']['gt']}",
                        f"predicted={counts['rows']['predicted']}",
                        f"exact={counts['rows']['exact']}",
                        f"errors={len(result['errors'])}",
                        f"ocr_confidence={result['ocr_confidence']}",
                        f"runtime_seconds={result['runtime_seconds']}",
                    ]
                ),
            )
        )

    all_counts = _sum_counts([result["counts"] for result in results])
    summary = summarise_counts(all_counts)
    row_counts = all_counts["rows"]

    doc_errors = [
        {"doc_key": result["doc_key"], **error}
        for result in results
        for error in (result.get("errors") or [])
    ]
    by_profile: dict[str, Any] = {}
    for profile in sorted({str(result["profile_id"]) for result in results}):
        subset = [result for result in results if str(result["profile_id"]) == profile]
        by_profile[profile] = {
            "documents": len(subset),
            "metrics": summarise_counts(_sum_counts([result["counts"] for result in subset])),
        }
    splits = _load_splits(corpus)
    by_split: dict[str, Any] = {}
    for split_name, split_profiles in splits.items():
        subset = [result for result in results if str(result["profile_id"]) in set(split_profiles)]
        if not subset:
            continue
        by_split[split_name] = {
            "profiles": sorted(split_profiles),
            "documents": len(subset),
            "metrics": summarise_counts(_sum_counts([result["counts"] for result in subset])),
        }
    held_out_profiles = list(splits.get("test", []))
    held_out_results = [
        result for result in results if str(result["profile_id"]) in set(held_out_profiles)
    ]
    held_out = {
        "profiles": held_out_profiles,
        "documents": len(held_out_results),
        "metrics": summarise_counts(_sum_counts([result["counts"] for result in held_out_results]))
        if held_out_results
        else None,
    }
    monetary_accuracy_all = summary["groups"]["monetary"]["accuracy"]
    monetary_accuracy_held_out = (
        held_out["metrics"]["groups"]["monetary"]["accuracy"]
        if held_out["metrics"] is not None
        else None
    )
    page_confidences = [
        confidence
        for result in results
        for confidence in ([result["ocr_confidence"]] if result.get("ocr_confidence") is not None else [])
    ]
    pages = [result["page_count"] for result in results if result.get("page_count") is not None]
    selected = len(results)
    error_documents = sum(1 for result in results if result.get("errors"))
    failed_documents = sum(1 for result in results if result["document_status"] != "parsed")
    report = {
        "schema_version": "1.0",
        "generated_at": _now(),
        "release": args.release,
        "metric": "ocr_field_accuracy",
        "status": "completed",
        "split_policy": splits,
        "selection": {
            "eligible_scanned_statements": selection["scanned_statements"],
            "selected_documents": selected,
            "coverage": round(selected / selection["scanned_statements"], 6)
            if selection["scanned_statements"]
            else 0.0,
            "profiles": selected_profiles,
            "max_docs": args.max_docs,
            "excluded": {
                "scanned_receipt_images": selection["scanned_receipts_excluded"],
                "reason": "receipts have a different ground-truth schema; this metric targets statement rows",
            },
            "setup_errors": selection["setup_errors"],
        },
        "corpus": {
            "path": str(corpus.relative_to(ROOT)) if corpus.is_relative_to(ROOT) else str(corpus),
            "version": manifest.get("corpus_version"),
            "manifest_sha256": _sha256_file(corpus / "manifest.json"),
            "documents": manifest.get("counts", {}).get("documents"),
            "scanned_statements": manifest.get("counts", {}).get("scanned_statements"),
        },
        "summary": {
            "documents": selected,
            "documents_parsed": selected - failed_documents,
            "documents_failed": failed_documents,
            "documents_with_errors": error_documents,
            "documents_with_errors_including_warnings": sum(
                1 for result in results if result.get("errors") or result.get("warnings")
            ),
            "ground_truth_rows": row_counts["gt"],
            "predicted_rows": row_counts["predicted"],
            "pages": sum(pages),
            "mean_pages_per_document": round(sum(pages) / len(pages), 4) if pages else None,
            "ocr_confidence": {
                "mean": round(sum(page_confidences) / len(page_confidences), 6)
                if page_confidences
                else None,
                "min": round(min(page_confidences), 6) if page_confidences else None,
                "max": round(max(page_confidences), 6) if page_confidences else None,
                "documents": len(page_confidences),
            },
            "row_confidence_mean": round(
                sum(
                    result["row_confidence"]
                    for result in results
                    if result.get("row_confidence") is not None
                )
                / max(1, sum(1 for result in results if result.get("row_confidence") is not None)),
                6,
            ),
            "rows_needs_review": sum(result.get("row_review", 0) for result in results),
            "rows_candidate": sum(result.get("row_candidate", 0) for result in results),
            "runtime_seconds": round(runtime_seconds, 3),
            "processing_seconds_sum": round(
                sum(result["runtime_seconds"] or 0.0 for result in results), 3
            ),
            "workers": args.workers,
            "metrics": summary,
            "by_split": by_split,
            "by_profile": by_profile,
            "held_out": held_out,
        },
        "criteria": {
            "ac02": {
                "threshold_monetary_accuracy": 0.99,
                "monetary_field_accuracy_all": monetary_accuracy_all,
                "monetary_field_accuracy_held_out": monetary_accuracy_held_out,
                "held_out_profiles": held_out_profiles,
                "met_all": monetary_accuracy_all >= 0.99,
                "met_held_out": monetary_accuracy_held_out is not None
                and monetary_accuracy_held_out >= 0.99,
                "note": "uses amount_minor + currency; missing fields count as errors",
            }
        },
        "documents": results,
        "errors": doc_errors,
        "environment": {
            **_environment(_tesseract_version()),
            "ocr_language": args.ocr_language,
            "git": _git_info(),
            "command": ["python", *[str(arg).replace(sys.executable, "python") for arg in sys.argv[1:]]],
            "sanitized": True,
            "note": "No OCR text, counterparty, description or reference values are stored; only identifiers and metrics.",
        },
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    log_lines.append(
        _log_line(
            _now(),
            " ".join(
                [
                    "summary",
                    f"documents={selected}",
                    f"parsed={selected - failed_documents}",
                    f"failed={failed_documents}",
                    f"rows_expected={row_counts['gt']}",
                    f"rows_predicted={row_counts['predicted']}",
                    f"row_exact={row_counts['exact']}",
                    f"monetary_accuracy={monetary_accuracy_all}",
                    f"held_out_monetary_accuracy={monetary_accuracy_held_out}",
                    f"runtime_seconds={round(runtime_seconds, 3)}",
                ]
            ),
        )
    )
    _write_log(log_path, log_lines)
    print(
        json.dumps(
            {
                "output": str(output),
                "log": str(log_path),
                "documents": selected,
                "failed_documents": failed_documents,
                "monetary_field_accuracy_all": monetary_accuracy_all,
                "monetary_field_accuracy_held_out": monetary_accuracy_held_out,
                "row_exact_match_rate": summary["rows"]["exact_match_rate"],
                "runtime_seconds": round(runtime_seconds, 3),
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


def _load_splits(corpus: Path) -> dict[str, list[str]]:
    path = corpus / "splits.json"
    if not path.is_file():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    splits = payload.get("splits") or {}
    return {name: [str(item) for item in values] for name, values in splits.items()}


if __name__ == "__main__":
    raise SystemExit(main())
