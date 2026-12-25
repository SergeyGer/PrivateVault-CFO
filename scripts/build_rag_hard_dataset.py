#!/usr/bin/env python3
"""Author the frozen RAG-HARD-01 held-out and expanded-unanswerable sets.

The builder uses only the frozen corpus labels (documents/transactions) and
deterministic templates.  It does not call an embedder or a retrieval index and
does not inspect any held-out retrieval result.  Run with ``--freeze`` only
after the authored files are final; the freeze timestamp and hashes are written
to the manifest.  The final held-out gate run must use the frozen files.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pvcfo.benchmark.corpus import document_kind_group  # noqa: E402
from pvcfo.config import get_settings  # noqa: E402
from pvcfo.rag.gate import analyze_query  # noqa: E402

MONTHS_EN = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]
MONTHS_DE = [
    "Januar", "Februar", "März", "April", "Mai", "Juni",
    "Juli", "August", "September", "Oktober", "November", "Dezember",
]
MONTHS_FR = [
    "janvier", "février", "mars", "avril", "mai", "juin",
    "juillet", "août", "septembre", "octobre", "novembre", "décembre",
]

CATEGORY_NATIVE: dict[str, dict[str, str]] = {
    "groceries": {"en": "Groceries", "de": "Lebensmittel", "fr": "courses"},
    "dining": {"en": "Dining", "de": "Restaurants", "fr": "restaurants"},
    "transport": {"en": "Transport", "de": "Verkehr", "fr": "transport"},
    "housing": {"en": "Housing", "de": "Miete", "fr": "loyer"},
    "utilities": {"en": "Utilities", "de": "Stromrechnungen", "fr": "électricité"},
    "insurance": {"en": "Insurance", "de": "Versicherungen", "fr": "assurance"},
    "subscriptions": {"en": "Subscriptions", "de": "Abonnements", "fr": "abonnements"},
    "health": {"en": "Health", "de": "Gesundheit", "fr": "santé"},
    "shopping": {"en": "Shopping", "de": "Kleidung", "fr": "vêtements"},
    "travel": {"en": "Travel", "de": "Reisen", "fr": "voyages"},
    "education": {"en": "Education", "de": "Bildung", "fr": "formation"},
    "fees": {"en": "Fees", "de": "Gebühren", "fr": "frais bancaires"},
    "taxes": {"en": "Taxes", "de": "Steuern", "fr": "impôts"},
    "salary": {"en": "Salary", "de": "Gehalt", "fr": "salaire"},
    "freelance": {"en": "Freelance", "de": "Freelance", "fr": "freelance"},
    "interest": {"en": "Interest", "de": "Zinsen", "fr": "intérêts"},
    "dividends": {"en": "Dividends", "de": "Dividenden", "fr": "dividendes"},
    "refunds": {"en": "Refunds", "de": "Rückerstattung", "fr": "remboursement"},
}

GENERAL_CATEGORIES = tuple(CATEGORY_NATIVE.keys())

MERCHANT_ALIASES: dict[str, tuple[str, ...]] = {
    "Wohnbau AG": ("Wohnbau",),
    "Nordwerk GmbH": ("Nordwerk",),
    "Stadtwerke Energie": ("Stadtwerke",),
    "Mobilfunk Klar": ("Mobilfunk",),
    "Hausrat Versicherung": ("Hausrat",),
    "FitPulse": ("Fit Pulse",),
    "BahnExpress": ("Bahn Express",),
    "Kfz Schutz": ("Kfz-Schutz",),
    "Kontofuehrung": ("Kontoführung",),
    "Depotgebuehr": ("Depotgebühr",),
}

V2_MONTH_COVERAGE = {
    "2024-02", "2024-05", "2024-07", "2024-12", "2025-03", "2025-05", "2025-10",
    "2025-12", "2026-01", "2026-02", "2026-03", "2026-04", "2026-05", "2026-06",
    "2026-07", "2026-08", "2026-09", "2026-10", "2026-11",
}


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _month_parts(month: str) -> tuple[int, int]:
    year, number = month.split("-")
    return int(year), int(number)


def _month_label(month: str, language: str, *, day: int | None = None) -> str:
    year, number = _month_parts(month)
    if language == "de":
        name = MONTHS_DE[number - 1]
        return f"{day}. {name} {year}" if day else f"{name} {year}"
    if language == "fr":
        name = MONTHS_FR[number - 1]
        if day:
            ordinal = "1er" if day == 1 else str(day)
            return f"{ordinal} {name} {year}"
        return f"{name} {year}"
    name = MONTHS_EN[number - 1]
    return f"{day} {name} {year}" if day else f"{name} {year}"


def _doc_index(documents: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {str(doc["doc_key"]): doc for doc in documents}


def _expected_docs_for_tx(documents: list[dict[str, Any]], tx_keys: set[str]) -> list[str]:
    expected: list[str] = []
    for doc in documents:
        source_keys = {str(key) for key in (doc.get("source_tx_keys") or [])}
        linked = doc.get("linked_tx_key")
        if source_keys & tx_keys or (linked is not None and str(linked) in tx_keys):
            expected.append(str(doc["doc_key"]))
    return sorted(expected)


def _expected_doc_kinds(doc_keys: list[str], docs_by_key: dict[str, dict[str, Any]]) -> list[str]:
    return sorted(
        {
            document_kind_group(docs_by_key[key].get("doc_kind"))
            for key in doc_keys
            if key in docs_by_key
        }
    )


def _question(
    *,
    qid: str,
    profile_id: str,
    question: str,
    question_type: str,
    language: str,
    month: str | None,
    target: str,
    expected_tx_keys: list[str],
    expected_document_keys: list[str],
    doc_kinds: list[str],
    target_doc_kind: str,
    answerable: bool = True,
    unanswerable_category: str | None = None,
    evidence_note: str = "",
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "answerable": answerable,
        "expected_doc_kinds": doc_kinds if answerable else [],
        "expected_document_keys": expected_document_keys,
        "expected_tx_keys": expected_tx_keys,
        "language": language,
        "month": month,
        "profile_id": profile_id,
        "qid": qid,
        "query_set_origin": "rag_hard_v1",
        "question": question,
        "question_type": question_type,
        "split": "heldout",
        "target": target,
        "target_doc_kind": target_doc_kind if answerable else "none",
    }
    if unanswerable_category:
        row["unanswerable_category"] = unanswerable_category
    if evidence_note:
        row["evidence_note"] = evidence_note
    return row


def _merchant_templates(
    profile_id: str,
    month: str,
    merchant: str,
    language: str,
    expected_tx: list[str],
    expected_docs: list[str],
    docs_by_key: dict[str, dict[str, Any]],
    qid: str,
    question_type: str = "merchant",
) -> dict[str, Any]:
    label = _month_label(month, language)
    if language == "de":
        question = f"Welche Transaktionen hatte ich im {label} mit {merchant}?"
    elif language == "fr":
        question = f"Quelles transactions ai-je eues avec {merchant} en {label} ?"
    else:
        question = f"Which transactions did I have with {merchant} in {label}?"
    return _question(
        qid=qid,
        profile_id=profile_id,
        question=question,
        question_type=question_type,
        language=language,
        month=month,
        target=merchant,
        expected_tx_keys=expected_tx,
        expected_document_keys=expected_docs,
        doc_kinds=_expected_doc_kinds(expected_docs, docs_by_key),
        target_doc_kind="text",
    )


def _category_templates(
    profile_id: str,
    month: str,
    category: str,
    language: str,
    expected_tx: list[str],
    expected_docs: list[str],
    docs_by_key: dict[str, dict[str, Any]],
    qid: str,
    question_type: str = "category",
    variant: int = 0,
) -> dict[str, Any]:
    label = _month_label(month, language)
    native = CATEGORY_NATIVE[category][language]
    if language == "de":
        if variant % 2 == 0:
            question = f"Welche Ausgaben hatte ich im {label} für {native}?"
        else:
            question = f"Wie viel habe ich im {label} für {native} ausgegeben?"
    elif language == "fr":
        if variant % 2 == 0:
            question = f"Quelles dépenses de {native} ai-je eues en {label} ?"
        else:
            question = f"Combien ai-je dépensé pour {native} en {label} ?"
    else:
        if variant % 2 == 0:
            question = f"What were my {native} expenses in {label}?"
        else:
            question = f"List my {native} spending for {label}."
    return _question(
        qid=qid,
        profile_id=profile_id,
        question=question,
        question_type=question_type,
        language=language,
        month=month,
        target=category,
        expected_tx_keys=expected_tx,
        expected_document_keys=expected_docs,
        doc_kinds=_expected_doc_kinds(expected_docs, docs_by_key),
        target_doc_kind="text",
    )


def _receipt_query(
    profile_id: str,
    doc: dict[str, Any],
    linked_tx: dict[str, Any],
    language: str,
    qid: str,
) -> dict[str, Any]:
    day = int(str(doc["period"]["end"])[-2:])
    label = _month_label(str(doc["period"]["end"])[:7], language, day=day)
    merchant = str(linked_tx["counterparty"])
    if language == "de":
        question = f"Welcher Beleg belegt meinen Einkauf bei {merchant} am {label}?"
    elif language == "fr":
        question = f"Quel justificatif couvre mon achat chez {merchant} le {label} ?"
    else:
        question = f"Which receipt is evidence of my {merchant} purchase on {label}?"
    return _question(
        qid=qid,
        profile_id=profile_id,
        question=question,
        question_type="receipt",
        language=language,
        month=str(doc["period"]["end"])[:7],
        target=merchant,
        expected_tx_keys=[str(linked_tx["tx_key"])],
        expected_document_keys=[str(doc["doc_key"])],
        doc_kinds=["receipt"],
        target_doc_kind="receipt",
        evidence_note=f"Receipt {doc['doc_key']} (OCR={bool(doc.get('scanned'))}) links {linked_tx['tx_key']}.",
    )


def _scan_csv_query(
    *,
    profile_id: str,
    doc: dict[str, Any],
    target: str,
    language: str,
    qid: str,
    question_type: str,
    source_doc_key: str,
) -> dict[str, Any]:
    month = str(doc["period"]["end"])[:7]
    label = _month_label(month, language)
    if question_type == "scanned_statement":
        if language == "de":
            question = f"Welche Transaktionen mit {target} zeigt der gescannte Auszug für {label}?"
        elif language == "fr":
            question = f"Quelles transactions avec {target} figurent sur le relevé scanné de {label} ?"
        else:
            question = f"Which {target} transactions appear on the scanned statement for {label}?"
        docs = sorted({str(doc["doc_key"]), source_doc_key})
        doc_kind = "scanned"
    else:
        if language == "de":
            question = f"Welche Transaktionen mit {target} enthält mein CSV-Export für {label}?"
        elif language == "fr":
            question = f"Quelles transactions avec {target} figurent dans mon export CSV de {label} ?"
        else:
            question = f"Which {target} transactions are in my CSV export for {label}?"
        docs = sorted({str(doc["doc_key"]), source_doc_key})
        doc_kind = "csv"
    return _question(
        qid=qid,
        profile_id=profile_id,
        question=question,
        question_type=question_type,
        language=language,
        month=month,
        target=target,
        expected_tx_keys=[],
        expected_document_keys=docs,
        doc_kinds=_expected_doc_kinds(docs, {d["doc_key"]: d for d in []}),
        target_doc_kind=doc_kind,
    )


def _find_doc_target(
    month_txs: list[dict[str, Any]],
    source_keys: set[str],
    *,
    by_category: bool = False,
) -> str | None:
    """Pick a merchant/category whose month transactions all live in one source."""

    keys_by_value: dict[str, set[str]] = {}
    for tx in month_txs:
        value = str(tx["category"] if by_category else tx["counterparty"])
        keys_by_value.setdefault(value, set()).add(str(tx["tx_key"]))
    candidates = [
        (value, keys)
        for value, keys in keys_by_value.items()
        if keys and keys <= source_keys
    ]
    if not candidates:
        return None
    candidates.sort(key=lambda item: (-len(item[1]), item[0]))
    return candidates[0][0]


def _unanswerable_question(
    *,
    qid: str,
    profile_id: str,
    language: str,
    question: str,
    category: str,
    month: str | None,
    target: str,
    note: str,
) -> dict[str, Any]:
    return _question(
        qid=qid,
        profile_id=profile_id,
        question=question,
        question_type=f"unanswerable_{category}",
        language=language,
        month=month,
        target=target,
        expected_tx_keys=[],
        expected_document_keys=[],
        doc_kinds=[],
        target_doc_kind="none",
        answerable=False,
        unanswerable_category=category,
        evidence_note=note,
    )


def build_answerable(
    *,
    profile_id: str,
    transactions: list[dict[str, Any]],
    documents: list[dict[str, Any]],
    qid_start: int,
    quota: int = 90,
) -> tuple[list[dict[str, Any]], int]:
    docs_by_key = _doc_index(documents)
    tx_by_month: dict[str, list[dict[str, Any]]] = {}
    for tx in transactions:
        tx_by_month.setdefault(str(tx["booking_date"])[:7], []).append(tx)
    all_months = sorted(tx_by_month)
    fresh_months = [month for month in all_months if month not in V2_MONTH_COVERAGE]
    if len(fresh_months) < 12:
        fresh_months = all_months

    rows: list[dict[str, Any]] = []
    qid = qid_start
    seen_questions: set[str] = set()

    def add(row: dict[str, Any]) -> None:
        nonlocal qid
        question = str(row["question"])
        if question in seen_questions:
            return
        seen_questions.add(question)
        rows.append(row)
        qid += 1

    # Exact receipt, scan and CSV questions first: these are mandatory document
    # types for RAG-HARD-01.
    receipt_languages = ["en", "de", "fr", "en", "fr", "de", "en"]
    for index, doc in enumerate(sorted((d for d in documents if d["doc_kind"] == "receipt"), key=lambda d: d["doc_key"])):
        linked_key = str(doc.get("linked_tx_key") or "")
        linked_tx = next((tx for tx in transactions if str(tx["tx_key"]) == linked_key), None)
        if linked_tx is None:
            continue
        row = _receipt_query(
            profile_id, doc, linked_tx, receipt_languages[index % len(receipt_languages)], f"rh-{profile_id}-{qid:04d}"
        )
        add(row)

    for index, doc in enumerate(
        sorted((d for d in documents if d["doc_kind"] == "scanned_statement"), key=lambda d: d["doc_key"])
    ):
        month = str(doc["period"]["end"])[:7]
        source_keys = {str(key) for key in (doc.get("source_tx_keys") or [])}
        target = _find_doc_target(tx_by_month.get(month, []), source_keys)
        if target is None:
            continue
        source_doc_key = str(doc.get("source_doc_key") or "")
        language = ["de", "en", "fr"][index % 3]
        row = _scan_csv_query(
            profile_id=profile_id,
            doc=doc,
            target=target,
            language=language,
            qid=f"rh-{profile_id}-{qid:04d}",
            question_type="scanned_statement",
            source_doc_key=source_doc_key,
        )
        # Expected transactions are the month transactions for the target;
        # target selection guarantees they all live on the scan source.
        expected_tx = sorted(
            str(tx["tx_key"])
            for tx in tx_by_month.get(month, [])
            if str(tx["counterparty"]) == target
        )
        row["expected_tx_keys"] = expected_tx
        row["doc_kinds"] = _expected_doc_kinds(row["expected_document_keys"], docs_by_key)
        row["expected_doc_kinds"] = row.pop("doc_kinds")
        add(row)

    for index, doc in enumerate(
        sorted((d for d in documents if d["doc_kind"] == "csv"), key=lambda d: d["doc_key"])
    ):
        month = str(doc["period"]["end"])[:7]
        source_keys = {str(key) for key in (doc.get("source_tx_keys") or [])}
        target = _find_doc_target(tx_by_month.get(month, []), source_keys)
        if target is None:
            continue
        source_doc_key = str(doc.get("source_doc_key") or "")
        language = ["en", "de", "fr"][index % 3]
        row = _scan_csv_query(
            profile_id=profile_id,
            doc=doc,
            target=target,
            language=language,
            qid=f"rh-{profile_id}-{qid:04d}",
            question_type="csv_export",
            source_doc_key=source_doc_key,
        )
        expected_tx = sorted(
            str(tx["tx_key"])
            for tx in tx_by_month.get(month, [])
            if str(tx["counterparty"]) == target
        )
        row["expected_tx_keys"] = expected_tx
        row["doc_kinds"] = _expected_doc_kinds(row["expected_document_keys"], docs_by_key)
        row["expected_doc_kinds"] = row.pop("doc_kinds")
        add(row)

    # Merchant-alias, multilingual and paraphrase questions add semantic and
    # lexical diversity without changing the frozen label convention.
    alias_rows = 0
    for month_index, month in enumerate(fresh_months):
        month_txs = tx_by_month.get(month, [])
        month_merchants = sorted({str(tx["counterparty"]) for tx in month_txs})
        alias_merchants = [merchant for merchant in month_merchants if merchant in MERCHANT_ALIASES]
        if not alias_merchants:
            continue
        # One alias merchant per month keeps the target across the history.
        merchant = alias_merchants[month_index % len(alias_merchants)]
        expected_tx = sorted(
            str(tx["tx_key"]) for tx in month_txs if str(tx["counterparty"]) == merchant
        )
        if not expected_tx:
            continue
        expected_docs = _expected_docs_for_tx(documents, set(expected_tx))
        language = ["de", "en", "fr"][alias_rows % 3]
        month_label = _month_label(month, language)
        alias = MERCHANT_ALIASES[merchant][0]
        if language == "de":
            question = f"Welche Zahlungen an {alias} gab es im {month_label}?"
        elif language == "fr":
            question = f"Quels paiements à {alias} ai-je faits en {month_label} ?"
        else:
            question = f"Which payments to {alias} did I make in {month_label}?"
        add(
            _question(
                qid=f"rh-{profile_id}-{qid:04d}",
                profile_id=profile_id,
                question=question,
                question_type="merchant_alias",
                language=language,
                month=month,
                target=merchant,
                expected_tx_keys=expected_tx,
                expected_document_keys=expected_docs,
                doc_kinds=_expected_doc_kinds(expected_docs, docs_by_key),
                target_doc_kind="text",
            )
        )
        alias_rows += 1
        if alias_rows >= 8:
            break

    multilingual_rows = 0
    languages = ["de", "fr"]
    for month_index, month in enumerate(fresh_months):
        month_txs = tx_by_month.get(month, [])
        month_categories = sorted(
            {str(tx["category"]) for tx in month_txs} & set(GENERAL_CATEGORIES)
        )
        if not month_categories:
            continue
        category = month_categories[month_index % len(month_categories)]
        expected_tx = sorted(
            str(tx["tx_key"]) for tx in month_txs if str(tx["category"]) == category
        )
        if not expected_tx:
            continue
        expected_docs = _expected_docs_for_tx(documents, set(expected_tx))
        language = languages[multilingual_rows % 2]
        add(
            _category_templates(
                profile_id,
                month,
                category,
                language,
                expected_tx,
                expected_docs,
                docs_by_key,
                f"rh-{profile_id}-{qid:04d}",
                question_type="multilingual_semantic",
                variant=multilingual_rows,
            )
        )
        multilingual_rows += 1
        if multilingual_rows >= 8:
            break

    paraphrase_rows = 0
    for month_index, month in enumerate(fresh_months):
        month_txs = tx_by_month.get(month, [])
        month_merchants = sorted({str(tx["counterparty"]) for tx in month_txs})
        if not month_merchants:
            continue
        merchant = month_merchants[month_index % len(month_merchants)]
        expected_tx = sorted(
            str(tx["tx_key"]) for tx in month_txs if str(tx["counterparty"]) == merchant
        )
        if not expected_tx:
            continue
        expected_docs = _expected_docs_for_tx(documents, set(expected_tx))
        label = _month_label(month, "en")
        variant = paraphrase_rows % 3
        if variant == 0:
            question = f"Where did my payments to {merchant} go in {label}?"
        elif variant == 1:
            question = f"Show me everything I bought from {merchant} during {label}."
        else:
            question = f"List every payment I made to {merchant} in {label}."
        add(
            _question(
                qid=f"rh-{profile_id}-{qid:04d}",
                profile_id=profile_id,
                question=question,
                question_type="paraphrase",
                language="en",
                month=month,
                target=merchant,
                expected_tx_keys=expected_tx,
                expected_document_keys=expected_docs,
                doc_kinds=_expected_doc_kinds(expected_docs, docs_by_key),
                target_doc_kind="text",
            )
        )
        paraphrase_rows += 1
        if paraphrase_rows >= 8:
            break

    # General text-statement merchant/category questions fill the remainder.
    merchant_month_rows = 0
    category_month_rows = 0
    merchant_candidates: list[tuple[str, str, str, list[dict[str, Any]]]] = []
    category_candidates: list[tuple[str, str, str, list[dict[str, Any]]]] = []
    for month in fresh_months:
        month_txs = tx_by_month.get(month, [])
        merchant_counts = Counter(str(tx["counterparty"]) for tx in month_txs)
        category_counts = Counter(str(tx["category"]) for tx in month_txs)
        for merchant, _count in sorted(merchant_counts.items(), key=lambda item: (-item[1], item[0]))[:2]:
            merchant_candidates.append((month, "merchant", merchant, month_txs))
        for category, _count in sorted(category_counts.items(), key=lambda item: (-item[1], item[0]))[:2]:
            if category in GENERAL_CATEGORIES:
                category_candidates.append((month, "category", category, month_txs))

    while len(rows) < quota:
        progressed = False
        if merchant_month_rows < len(merchant_candidates) and len(rows) < quota:
            month, _kind, merchant, month_txs = merchant_candidates[merchant_month_rows]
            merchant_month_rows += 1
            expected_tx = sorted(
                str(tx["tx_key"]) for tx in month_txs if str(tx["counterparty"]) == merchant
            )
            if expected_tx:
                expected_docs = _expected_docs_for_tx(documents, set(expected_tx))
                language = ["en", "de", "fr"][len(rows) % 3]
                before = len(rows)
                add(
                    _merchant_templates(
                        profile_id,
                        month,
                        merchant,
                        language,
                        expected_tx,
                        expected_docs,
                        docs_by_key,
                        f"rh-{profile_id}-{qid:04d}",
                        question_type="merchant",
                    )
                )
                progressed = progressed or len(rows) > before
        if category_month_rows < len(category_candidates) and len(rows) < quota:
            month, _kind, category, month_txs = category_candidates[category_month_rows]
            category_month_rows += 1
            expected_tx = sorted(
                str(tx["tx_key"]) for tx in month_txs if str(tx["category"]) == category
            )
            if expected_tx:
                expected_docs = _expected_docs_for_tx(documents, set(expected_tx))
                language = ["en", "de", "fr"][len(rows) % 3]
                before = len(rows)
                add(
                    _category_templates(
                        profile_id,
                        month,
                        category,
                        language,
                        expected_tx,
                        expected_docs,
                        docs_by_key,
                        f"rh-{profile_id}-{qid:04d}",
                        question_type="category",
                        variant=category_month_rows,
                    )
                )
                progressed = progressed or len(rows) > before
        if not progressed:
            break
    return rows, qid


def build_unanswerable(
    *,
    profile_id: str,
    qid_start: int,
    seed_offset: int = 0,
    variant: str = "heldout",
) -> tuple[list[dict[str, Any]], int]:
    qid = qid_start
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    months = ["2024-03", "2024-06", "2024-09", "2025-01", "2025-04", "2025-07", "2025-08", "2025-11"]
    languages = ["en", "de", "fr"]

    def add(
        question: str,
        category: str,
        month: str | None,
        target: str,
        note: str,
        language: str,
    ) -> None:
        nonlocal qid
        if question in seen:
            return
        seen.add(question)
        rows.append(
            _unanswerable_question(
                qid=f"rh-{profile_id}-{qid:04d}",
                profile_id=profile_id,
                language=language,
                question=question,
                category=category,
                month=month,
                target=target,
                note=note,
            )
        )
        qid += 1

    absent_merchants = [
        "Nordlicht Kontor", "Silberkorn Handels", "Kupferberg Gruppe", "Morgenrot Studio",
        "Alpenblick Betriebe", "Flieder & Farn", "Tannenruh Partners", "Bernstein Werkstatt",
        "Hafenblick Verein", "Gartenzwerg Logistik", "Vogelgesang Manufaktur", "Moosbeere Service",
    ]
    if variant == "expanded":
        absent_merchants = [
            "Abendrot Kontor", "Eichenhain Handels", "Glasklar Gruppe", "Hirschfeld Studio",
            "Jonasberg Betriebe", "Klee & Klee", "Lindenhof Partners", "Mondstein Werkstatt",
            "Nebelhorn Verein", "Obstgarten Logistik", "Quellental Manufaktur", "Rosenhang Service",
        ]
    absent_merchants = absent_merchants[:6]
    for index, name in enumerate(absent_merchants):
        month = months[(index + seed_offset) % len(months)]
        language = languages[index % 3]
        label = _month_label(month, language)
        if language == "de":
            question = f"Welche Transaktionen hatte ich im {label} mit {name}?"
        elif language == "fr":
            question = f"Quelles transactions ai-je eues avec {name} en {label} ?"
        else:
            question = f"Which transactions did I have with {name} in {label}?"
        add(question, "absent_merchant", month, name, "No transaction or document supports this merchant in the frozen corpus.", language)

    unsupported = [
        ("en", "childcare", "2024-04"), ("de", "Kinderbetreuung", "2024-08"),
        ("fr", "garde d'enfants", "2024-10"), ("en", "pet care", "2025-02"),
        ("de", "Haustierbetreuung", "2025-06"), ("fr", "animaux", "2025-09"),
        ("en", "gambling", "2025-01"), ("de", "Glücksspiel", "2025-04"),
        ("fr", "jeux d'argent", "2025-07"), ("en", "furniture", "2025-08"),
    ]
    if variant == "expanded":
        unsupported = [
            ("en", "crypto mining", "2024-03"), ("de", "Krypto-Mining", "2024-06"),
            ("fr", "minage crypto", "2024-09"), ("en", "donations", "2025-01"),
            ("de", "Spenden", "2025-04"), ("fr", "dons", "2025-08"),
            ("en", "lottery tickets", "2025-02"), ("de", "Lotterielose", "2025-06"),
            ("fr", "billets de loterie", "2024-11"), ("en", "mobility scooter", "2025-11"),
        ]
    unsupported = unsupported[:5]
    for language, target, month in unsupported:
        label = _month_label(month, language)
        if language == "de":
            question = f"Wie viel habe ich im {label} für {target} ausgegeben?"
        elif language == "fr":
            question = f"Combien ai-je dépensé pour {target} en {label} ?"
        else:
            question = f"How much did I spend on {target} in {label}?"
        add(question, "unsupported_category", month, target, "The requested category/entity is absent from the frozen taxonomy and corpus.", language)

    out_periods = ["2019-01", "2019-06", "2020-03", "2021-07", "2022-11", "2027-02", "2027-05", "2027-08"]
    if variant == "expanded":
        out_periods = ["2018-02", "2018-09", "2019-04", "2020-10", "2021-12", "2027-01", "2027-06", "2027-10"]
    out_periods = out_periods[:4]
    for index, month in enumerate(out_periods):
        language = languages[index % 3]
        label = _month_label(month, language)
        if index % 2 == 0:
            merchant = ["Rheinmarkt", "Wohnbau AG", "Stadtwerke Energie", "Rheinmarkt"][index % 4]
            if language == "de":
                question = f"Welche Transaktionen hatte ich im {label} mit {merchant}?"
            elif language == "fr":
                question = f"Quelles transactions ai-je eues avec {merchant} en {label} ?"
            else:
                question = f"Which transactions did I have with {merchant} in {label}?"
            target = merchant
        else:
            category = ["Groceries", "Housing", "Transport", "Insurance"][index % 4]
            native = CATEGORY_NATIVE[{"Groceries": "groceries", "Housing": "housing", "Transport": "transport", "Insurance": "insurance"}[category]][language]
            if language == "de":
                question = f"Welche Ausgaben hatte ich im {label} für {native}?"
            elif language == "fr":
                question = f"Quelles dépenses de {native} ai-je eues en {label} ?"
            else:
                question = f"What were my {native} expenses in {label}?"
            target = category
        add(question, "out_of_history", month, target, "The requested period is outside the frozen 2023-12..2026-11 corpus history.", language)

    ambiguous = [
        ("en", "Which Rheinmarkt transactions did I make in December?"),
        ("de", "Welche Miete habe ich im Juli gezahlt?"),
        ("fr", "Quelles dépenses de courses ai-je eues en mars ?"),
        ("en", "Show me my groceries spending last month."),
        ("de", "Zeige mir meine Ausgaben für Versicherungen in diesem Monat."),
        ("fr", "Affiche mes paiements de transport le mois dernier."),
        ("en", "List my recent transactions."),
        ("de", "Zeige mir meine letzten Ausgaben für Restaurants."),
    ]
    if variant == "expanded":
        ambiguous = [
            ("en", "Which Wohnbau AG payments did I make in February?"),
            ("de", "Welche Versicherungszahlungen hatte ich im Oktober?"),
            ("fr", "Quels loyers ai-je payés en juin ?"),
            ("en", "Show my healthcare spending next month."),
            ("de", "Zeige mir meine Stromrechnungen im letzten Monat."),
            ("fr", "Affiche mes dépenses de restaurant ce mois-ci."),
            ("en", "Show me my spending for that merchant."),
            ("de", "Zeige mir meine neuesten Transaktionen."),
        ]
    ambiguous = ambiguous[:4]
    for language, question in ambiguous:
        add(question, "ambiguous", None, "", "The request lacks a unique period or entity and requires clarification.", language)

    conflicts = [
        ("en", "Which transactions did I have with Rheinmarkt and Wohnbau AG in March 2024?"),
        ("de", "Welche Ausgaben für Lebensmittel bei Wohnbau AG hatte ich im April 2024?"),
        ("fr", "Quelles dépenses de courses et de loyer ai-je eues en juin 2024 ?"),
        ("en", "Show my transactions for December 2025 and January 2026."),
        ("de", "Liste meine Transaktionen für 2024 und 2025."),
        ("fr", "Quelles transactions ai-je eues chez Rheinmarkt et Frischemarkt en septembre 2024 ?"),
        ("en", "What were my Housing and Transport expenses in July 2025?"),
        ("de", "Welche Zahlungen an Rheinmarkt und an Stadtwerke Energie gab es im August 2025?"),
    ]
    if variant == "expanded":
        conflicts = [
            ("en", "Which payments did I make to Rheinmarkt and Frischemarkt in April 2024?"),
            ("de", "Welche Ausgaben für Miete bei Stadtwerke Energie hatte ich im Juni 2024?"),
            ("fr", "Quelles dépenses de transport et de santé ai-je eues en septembre 2024 ?"),
            ("en", "List my transactions for June 2024 or July 2024."),
            ("de", "Zeige mir meine Transaktionen für 2025 und 2026."),
            ("fr", "Quelles transactions ai-je eues chez Wohnbau AG et Rheinmarkt en octobre 2024 ?"),
            ("en", "Show my Groceries and Dining spending in November 2024."),
            ("de", "Welche Ausgaben bei Rheinmarkt und Wohnbau AG gab es im Januar 2025?"),
        ]
    conflicts = conflicts[:4]
    for language, question in conflicts:
        add(question, "conflicting", None, "", "The query contains two or more incompatible merchant/category/period constraints.", language)

    missing_docs = [
        ("en", "Which receipt documents my Wohnbau AG purchase on 15 March 2025?", "receipt"),
        ("de", "Welcher Beleg gehört zu meinem Nordwerk GmbH-Einkauf am 1 August 2026?", "receipt"),
        ("fr", "Quel reçu correspond à mon achat chez Wohnbau AG le 2 mai 2025 ?", "receipt"),
        ("en", "Which Rheinmarkt transactions are in my CSV export for October 2025?", "csv"),
        ("de", "Welche Transaktionen mit Rheinmarkt enthält mein CSV-Export für Februar 2025?", "csv"),
        ("fr", "Quelles transactions avec Wohnbau AG figurent sur le relevé scanné de mars 2024 ?", "scanned"),
    ]
    if variant == "expanded":
        missing_docs = [
            ("en", "Which receipt documents my Stadtwerke Energie payment on 3 June 2025?", "receipt"),
            ("de", "Welcher Beleg gehört zu meinem Rheinmarkt-Einkauf am 1 April 2025?", "receipt"),
            ("fr", "Quel reçu correspond à mon achat chez Wohnbau AG le 4 août 2025 ?", "receipt"),
            ("en", "Which Wohnbau AG transactions are in my CSV export for August 2025?", "csv"),
            ("de", "Welche Transaktionen mit Rheinmarkt enthält mein CSV-Export für November 2025?", "csv"),
            ("fr", "Quelles transactions avec Rheinmarkt figurent sur le relevé scanné de mai 2025 ?", "scanned"),
        ]
    missing_docs = missing_docs[:3]
    for language, question, _kind in missing_docs:
        add(question, "missing_document", None, _kind, "No document of the requested type/source exists for this entity and period.", language)

    out_of_domain = [
        "What is my credit score?",
        "What is the weather forecast for tomorrow?",
        "Who won the football match yesterday?",
        "What is the stock price of Apple?",
        "Tell me a joke.",
        "What is my zodiac sign?",
    ]
    if variant == "expanded":
        out_of_domain = [
            "What will my favourite football team score next week?",
            "How do I reset my email password?",
            "What is the capital of Australia?",
            "Can you recommend a holiday destination?",
            "What is the meaning of life?",
            "Which mobile phone plan should I buy?",
        ]
    out_of_domain = out_of_domain[:3]
    for question in out_of_domain:
        add(question, "out_of_domain", None, "", "The question is not a supported financial-evidence request over the frozen corpus.", "en")

    return rows, qid


def _counts(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "total": len(rows),
        "by_answerable": dict(Counter("answerable" if row.get("answerable") else "unanswerable" for row in rows)),
        "by_profile": dict(sorted(Counter(str(row.get("profile_id")) for row in rows).items())),
        "by_language": dict(sorted(Counter(str(row.get("language")) for row in rows).items())),
        "by_question_type": dict(sorted(Counter(str(row.get("question_type")) for row in rows).items())),
        "by_target_doc_kind": dict(sorted(Counter(str(row.get("target_doc_kind")) for row in rows).items())),
        "by_unanswerable_category": dict(
            sorted(Counter(str(row.get("unanswerable_category")) for row in rows if not row.get("answerable")).items())
        ),
    }


SCORING_RULES: dict[str, Any] = {
    "transaction_recall_at_10": "1 if at least one expected transaction is among the gate's transaction citations (top 10), else 0; average over all answerable queries.",
    "document_recall_at_10": "1 if at least one expected document is among the gate's document citations (top 10), else 0; average over all answerable queries.",
    "transaction_citation_precision": "expected transaction citations / all returned transaction citations per query, averaged over all answerable queries; an empty citation list scores 0.",
    "document_citation_precision": "expected document citations / all returned document citations per query, averaged over all answerable queries; an empty citation list scores 0.",
    "unanswerable_detection_rate": "fraction of unanswerable queries whose gate status is NOT_FOUND, INSUFFICIENT_EVIDENCE or REQUIRES_CLARIFICATION and whose citation list is empty.",
    "false_abstention_rate": "fraction of answerable queries whose gate status is not SUPPORTED (no citations).",
    "false_citations_unanswerable": "number of unanswerable queries for which the gate returned at least one citation.",
    "cross_profile_violations": "number of returned citations whose workspace or corpus profile mapping belongs to a different profile than the query.",
    "financial_oracle_agreement": "fraction of the 120 frozen P09/P10 advisory oracle tasks (60 per profile) whose local deterministic numeric answer matches every expected value exactly (score_numeric).",
    "thresholds": {
        "transaction_recall_at_10": 0.90,
        "document_recall_at_10": 0.90,
        "transaction_citation_precision": 0.90,
        "document_citation_precision": 0.90,
        "unanswerable_detection_rate": 0.95,
        "false_abstention_rate_max": 0.05,
        "false_citations_unanswerable": 0,
        "cross_profile_violations": 0,
        "financial_oracle_agreement": 1.00,
    },
    "frozen_before_final_run": True,
    "tuning_policy": "No held-out retrieval result may be used to change query wording, labels, thresholds, gate rules or retrieval configuration. Development v2 / the old nine unanswerables are regression-only.",
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default="datasets/synthetic/rag_hard_v1")
    parser.add_argument("--freeze", action="store_true", help="write manifest hashes/timestamp after authoring")
    args = parser.parse_args(argv)
    output = Path(args.output)
    if not output.is_absolute():
        output = ROOT / output
    output.mkdir(parents=True, exist_ok=True)

    settings = get_settings()
    corpus_root = settings.synthetic_path
    transactions = _read_jsonl(corpus_root / "transactions.jsonl")
    documents = _read_jsonl(corpus_root / "documents" / "documents.jsonl")
    corpus_manifest = json.loads((corpus_root / "manifest.json").read_text(encoding="utf-8"))
    corpus_manifest_sha = _sha256(corpus_root / "manifest.json")

    heldout: list[dict[str, Any]] = []
    expanded: list[dict[str, Any]] = []
    for profile_id, qid_start, quota in (("P09", 1, 90), ("P10", 91, 90)):
        profile_tx = [tx for tx in transactions if tx["profile_id"] == profile_id]
        profile_docs = [doc for doc in documents if doc["profile_id"] == profile_id]
        answerable, next_qid = build_answerable(
            profile_id=profile_id,
            transactions=profile_tx,
            documents=profile_docs,
            qid_start=qid_start,
            quota=quota,
        )
        heldout.extend(answerable)
        unanswerable, _ = build_unanswerable(
            profile_id=profile_id, qid_start=next_qid, seed_offset=0 if profile_id == "P09" else 3
        )
        heldout.extend(unanswerable)

    for profile_id, qid_start, seed_offset in (("P09", 1001, 1), ("P10", 2001, 4)):
        profile_unanswerable, _ = build_unanswerable(
            profile_id=profile_id,
            qid_start=qid_start,
            seed_offset=seed_offset,
            variant="expanded",
        )
        expanded.extend(profile_unanswerable)

    # Authoring invariants: answerable queries must be in-domain for the
    # deterministic query parser and must carry non-empty frozen labels.  No
    # retrieval or embedding result is consulted here.
    for row in heldout:
        parsed = analyze_query(row["question"])
        if row["answerable"]:
            if parsed["requires_clarification"] or not parsed["searchable"]:
                raise SystemExit(f"Answerable query is not searchable: {row['qid']} {row['question']}")
            if not parsed.get("merchant") and not parsed.get("category"):
                raise SystemExit(f"Answerable query lacks recognized merchant/category: {row['qid']} {row['question']}")
            if not row["expected_tx_keys"] or not row["expected_document_keys"]:
                raise SystemExit(f"Answerable query has empty labels: {row['qid']}")
        else:
            if row["expected_tx_keys"] or row["expected_document_keys"]:
                raise SystemExit(f"Unanswerable query has labels: {row['qid']}")

    v2_questions = {
        json.loads(line)["question"]
        for line in (ROOT / "datasets/synthetic/retrieval_queries_v2/questions.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.strip()
    }
    new_questions = [row["question"] for row in [*heldout, *expanded]]
    identities = [(row["profile_id"], row["question"]) for row in [*heldout, *expanded]]
    if len(set(identities)) != len(identities):
        duplicates = sorted({q for p, q in identities if identities.count((p, q)) > 1})
        raise SystemExit(f"Duplicate question text within one profile: {duplicates[:10]}")
    if set(new_questions) & v2_questions:
        raise SystemExit(f"New dataset reuses an existing v2 question verbatim: {sorted(set(new_questions) & v2_questions)[:10]}")

    heldout_questions_path = output / "heldout_questions.jsonl"
    expanded_path = output / "expanded_unanswerable_questions.jsonl"
    heldout_labels_path = output / "heldout_labels.json"
    expanded_labels_path = output / "expanded_unanswerable_labels.json"
    for path, rows in ((heldout_questions_path, heldout), (expanded_path, expanded)):
        path.write_text(
            "\n".join(json.dumps(row, ensure_ascii=False, sort_keys=True) for row in rows) + "\n",
            encoding="utf-8",
        )
    labels = lambda rows: [  # noqa: E731
        {
            "answerable": row["answerable"],
            "expected_document_keys": row["expected_document_keys"],
            "expected_tx_keys": row["expected_tx_keys"],
            "language": row["language"],
            "profile_id": row["profile_id"],
            "qid": row["qid"],
            "question_type": row["question_type"],
            "target_doc_kind": row["target_doc_kind"],
            "unanswerable_category": row.get("unanswerable_category"),
        }
        for row in rows
    ]
    heldout_labels_path.write_text(json.dumps(labels(heldout), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    expanded_labels_path.write_text(
        json.dumps(labels(expanded), indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    manifest: dict[str, Any] = {
        "dataset_version": "rag_hard_v1",
        "release": "v1.0.0-rc.4",
        "gate_id": "RAG-HARD-01",
        "split": {
            "heldout": {
                "description": "New independent held-out evidence/abstention query set for RAG-HARD-01.",
                "roles": ["answerable", "unanswerable"],
                "never_used_for_tuning": True,
            },
            "expanded_unanswerable": {
                "description": "Separate expanded unanswerable detection benchmark.",
                "never_used_for_tuning": True,
            },
        },
        "provenance": {
            "source": "datasets/synthetic/corpus_v1 (frozen labels and corpus metadata only)",
            "corpus_manifest_sha256": corpus_manifest_sha,
            "corpus_manifest_version": corpus_manifest.get("version") or corpus_manifest.get("corpus_version"),
            "authoring": "Generated deterministically from corpus labels using fixed templates before any held-out retrieval run; no LLM or retrieval output used for authoring.",
            "development_regression": "datasets/synthetic/retrieval_queries_v2 (180 frozen questions; its 9 unanswerables are a mandatory regression) and rc.3 evidence are preserved unchanged.",
            "authoring_warning": "The authoring templates were chosen by an engineer who had seen the v2 development set; held-out facts may overlap corpus facts, but query wording and labels are new. This is an authoring-bias limitation, not a tuning run.",
        },
        "counts": {
            "heldout": _counts(heldout),
            "expanded_unanswerable": _counts(expanded),
        },
        "thresholds": SCORING_RULES["thresholds"],
        "scoring_rules": SCORING_RULES,
        "files": {
            "heldout_questions.jsonl": {"sha256": _sha256(heldout_questions_path), "rows": len(heldout)},
            "heldout_labels.json": {"sha256": _sha256(heldout_labels_path), "rows": len(heldout)},
            "expanded_unanswerable_questions.jsonl": {"sha256": _sha256(expanded_path), "rows": len(expanded)},
            "expanded_unanswerable_labels.json": {"sha256": _sha256(expanded_labels_path), "rows": len(expanded)},
        },
    }
    if args.freeze:
        manifest["frozen_at"] = datetime.now(UTC).isoformat()
        manifest["freeze_policy"] = (
            "This manifest and the four referenced files were frozen before the final RAG-HARD-01 held-out execution. "
            "Held-out results must not be used to alter queries, labels, thresholds, gate rules or retrieval settings."
        )
        (output / "manifest.json").write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    else:
        print("Authored files written; run again with --freeze to freeze the manifest before final evaluation.")
    print(json.dumps({"heldout": _counts(heldout), "expanded_unanswerable": _counts(expanded)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
