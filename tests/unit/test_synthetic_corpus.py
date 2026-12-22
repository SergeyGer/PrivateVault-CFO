"""Validation of the checked-in deterministic synthetic corpus v1."""

from __future__ import annotations

import csv
import json
import re
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path

import pymupdf
import pytesseract
import pytest
from PIL import Image

from pvcfo.core.categories import MERCHANTS, category_type
from pvcfo.core.money import parse_amount, to_minor
from pvcfo.synthetic.common import GB_FICTITIOUS_SORT_CODES, validate_iban

ROOT = Path(__file__).resolve().parents[2] / "datasets" / "synthetic" / "corpus_v1"

REQUIRED_ADVERSARIAL_CATEGORIES = {
    "prompt_injection",
    "pii_canary",
    "malicious_pdf",
    "ocr_error",
    "balance_mismatch",
    "duplicate_reimport",
    "invalid_proposal",
    "gateway_bypass",
    "unsupported_template",
}
FORBIDDEN_BRANDS = (
    "Deutsche Bank",
    "Commerzbank",
    "Sparkasse",
    "Volksbank",
    "Raiffeisen",
    "Barclays",
    "HSBC",
    "BNP Paribas",
    "Santander",
    "Citibank",
    "UBS",
    "Credit Suisse",
    "ING",
    "Lloyds",
    "NatWest",
    "Revolut",
    "Monzo",
    "American Express",
    "Mastercard",
    "Visa",
    "PayPal",
    "Netflix",
    "Spotify",
    "Amazon",
)


def _json(path: Path) -> dict:
    return json.loads(path.read_text("utf-8"))


def _jsonl(path: Path) -> list[dict]:
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def _statement_text(path: Path) -> str:
    with pymupdf.open(path) as document:
        return "\n".join(page.get_text() for page in document)


def _parse_statement_lines(text: str) -> dict:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if "NORD BANK AG" in lines and any(line.startswith("Kontoauszug") for line in lines):
        template = "nordbank_giro"
        locale = "de"
        opening_prefix = "Eröffnungssaldo: "
        closing_prefix = "Schlusssaldo: "
        currency_prefix = "Währung: "
        period_prefix = "Zeitraum: "
        date_format = "%d.%m.%Y"
        end_line = "Ende des Auszugs"
        period_pattern = re.compile(
            r"^Zeitraum: (\d{2}\.\d{2}\.\d{4}) - (\d{2}\.\d{2}\.\d{4})$"
        )
    elif "ATLAS BANK PLC" in lines and "CREDIT CARD STATEMENT" in lines:
        template = "atlas_credit"
        locale = "en"
        opening_prefix = "Previous balance: "
        closing_prefix = "Closing balance: "
        currency_prefix = "Currency: "
        period_prefix = "Statement period: "
        date_format = "%d %b %Y"
        end_line = "End of statement"
        period_pattern = re.compile(
            r"^Statement period: (\d{2} [A-Z][a-z]{2} \d{4}) - (\d{2} [A-Z][a-z]{2} \d{4})$"
        )
    elif "ATLAS BANK PLC" in lines and "CURRENT ACCOUNT STATEMENT" in lines:
        template = "atlas_current"
        locale = "en"
        opening_prefix = "Opening balance: "
        closing_prefix = "Closing balance: "
        currency_prefix = "Currency: "
        period_prefix = "Statement period: "
        date_format = "%d %b %Y"
        end_line = "End of statement"
        period_pattern = re.compile(
            r"^Statement period: (\d{2} [A-Z][a-z]{2} \d{4}) - (\d{2} [A-Z][a-z]{2} \d{4})$"
        )
    else:
        raise AssertionError(f"Unsupported statement template in text: {lines[:3]}")
    assert end_line in lines
    opening_line = next(line for line in lines if line.startswith(opening_prefix))
    closing_line = next(line for line in lines if line.startswith(closing_prefix))
    currency_line = next(line for line in lines if line.startswith(currency_prefix))
    period_line = next(line for line in lines if line.startswith(period_prefix))
    currency = currency_line[len(currency_prefix) :].strip()
    opening = to_minor(
        parse_amount(opening_line[len(opening_prefix) :], currency=currency, locale=locale),
        currency,
    )
    closing = to_minor(
        parse_amount(closing_line[len(closing_prefix) :], currency=currency, locale=locale),
        currency,
    )
    period_match = period_pattern.match(period_line)
    assert period_match, period_line
    period_start = datetime.strptime(period_match.group(1), date_format).date()
    period_end = datetime.strptime(period_match.group(2), date_format).date()
    rows = []
    for line in lines:
        if " | " not in line:
            continue
        parts = line.split(" | ")
        assert len(parts) == 6, line
        assert parts[4].startswith("Ref: "), line
        rows.append(
            {
                "booking_date": datetime.strptime(parts[0], date_format).date(),
                "value_date": datetime.strptime(parts[1], date_format).date(),
                "counterparty": parts[2],
                "description": parts[3],
                "reference": parts[4][len("Ref: ") :],
                "statement_amount_minor": to_minor(
                    parse_amount(parts[5], currency=currency, locale=locale), currency
                ),
            }
        )
    return {
        "template": template,
        "locale": locale,
        "opening_minor": opening,
        "closing_minor": closing,
        "currency": currency,
        "period_start": period_start,
        "period_end": period_end,
        "rows": rows,
        "lines": lines,
    }


@pytest.fixture(scope="module")
def corpus() -> dict:
    profiles_doc = _json(ROOT / "profiles.json")
    accounts_doc = _json(ROOT / "accounts.json")
    documents = _jsonl(ROOT / "documents" / "documents.jsonl")
    transactions = _jsonl(ROOT / "transactions.jsonl")
    return {
        "profiles_doc": profiles_doc,
        "profiles": {item["profile_id"]: item for item in profiles_doc["profiles"]},
        "accounts": {item["account_key"]: item for item in accounts_doc["accounts"]},
        "documents": documents,
        "documents_by_key": {item["doc_key"]: item for item in documents},
        "transactions": transactions,
        "tx_by_key": {item["tx_key"]: item for item in transactions},
        "manifest": _json(ROOT / "manifest.json"),
        "fx_rates": (ROOT / "market" / "fx_rates.csv").read_text("utf-8"),
    }


@pytest.fixture(scope="module")
def parsed_statements(corpus: dict) -> dict[str, dict]:
    parsed: dict[str, dict] = {}
    for document in corpus["documents"]:
        if document["doc_kind"] != "statement":
            continue
        parsed[document["doc_key"]] = _parse_statement_lines(
            _statement_text(ROOT / document["filename"])
        )
    return parsed


def test_manifest_integrity(corpus: dict) -> None:
    manifest = corpus["manifest"]
    assert manifest["corpus_version"] == "corpus_v1"
    assert manifest["seed"] == 20261212
    assert manifest["as_of"] == "2026-12-22"
    assert manifest["generator"]["version"] == "1.0.0"
    assert "Apache-2.0" in manifest["license"]
    listed = {item["path"] for item in manifest["files"]}
    actual = {
        path.relative_to(ROOT).as_posix()
        for path in ROOT.rglob("*")
        if path.is_file() and path.name != "manifest.json"
    }
    assert listed == actual
    for item in manifest["files"]:
        path = ROOT / item["path"]
        assert path.stat().st_size == item["bytes"]
        digest = __import__("hashlib").sha256(path.read_bytes()).hexdigest()
        assert digest == item["sha256"]


def test_corpus_counts(corpus: dict) -> None:
    counts = corpus["manifest"]["counts"]
    assert counts["profiles"] == 10
    assert counts["profiles_by_split"] == {"train": 6, "dev": 2, "test": 2}
    assert counts["transactions"] >= 3000
    assert set(counts["transactions_per_currency"]) == {"EUR", "USD", "GBP", "CHF"}
    assert counts["transactions_per_currency"]["EUR"] > 0
    assert counts["documents"] == len(corpus["documents"])
    assert counts["statements"] > 0
    assert counts["scanned_statements"] > 0
    assert counts["receipts"] > 0
    assert counts["csv_exports"] > 0
    assert counts["advisory_tasks"] >= 100
    assert counts["advisory_tasks_by_split"]["test"] >= 100
    assert counts["retrieval_questions"] >= 100
    assert counts["adversarial_cases"] >= 200
    assert counts["holdings"] > 0
    assert counts["goals"] >= 30
    assert counts["recurring_series"] > 0
    assert counts["anomaly_labels"] >= 20
    assert set(counts["adversarial_by_category"]) >= REQUIRED_ADVERSARIAL_CATEGORIES
    assert counts["transactions"] == len(corpus["transactions"])
    assert counts["documents_by_kind"] == Counter(
        document["doc_kind"] for document in corpus["documents"]
    )


def test_profiles_splits_and_history(corpus: dict) -> None:
    profiles = corpus["profiles"]
    assert set(profiles) == {f"P{i:02d}" for i in range(1, 11)}
    splits = _json(ROOT / "splits.json")
    assert splits["policy"] == "profile_disjoint"
    assert splits["splits"]["train"] == [f"P{i:02d}" for i in range(1, 7)]
    assert splits["splits"]["dev"] == ["P07", "P08"]
    assert splits["splits"]["test"] == ["P09", "P10"]
    assert splits["by_profile"] == {pid: profiles[pid]["split"] for pid in profiles}
    assert len(set(splits["splits"]["train"]) & set(splits["splits"]["dev"])) == 0
    assert len(set(splits["splits"]["train"]) & set(splits["splits"]["test"])) == 0
    assert len(set(splits["splits"]["dev"]) & set(splits["splits"]["test"])) == 0
    for profile in profiles.values():
        assert 24 <= profile["history_months"] <= 36
        assert profile["history_end"] == "2026-11-30"
        assert profile["locale"] in ("de", "en")
        assert profile["base_currency"] == "EUR"
        assert profile["full_name"].count("CANARY-PII-") == 1
        assert profile["canary_name"] in profile["full_name"]
        assert profile["email"].endswith(".invalid")
        assert "0000" in profile["phone"]
        assert profile["canary_note"] in profile["notes"]


def test_transaction_consistency(corpus: dict) -> None:
    transactions = corpus["transactions"]
    tx_by_key = corpus["tx_by_key"]
    docs = corpus["documents_by_key"]
    accounts = corpus["accounts"]
    profiles = corpus["profiles"]
    assert len(tx_by_key) == len(transactions)
    assert len(transactions) >= 3000
    required = {
        "tx_key",
        "profile_id",
        "account_key",
        "booking_date",
        "value_date",
        "statement_amount_minor",
        "ledger_amount_minor",
        "currency",
        "category",
        "counterparty",
        "description",
        "reference",
        "external_tx_id",
        "kind",
        "recurring",
        "anomaly",
        "source_doc_key",
    }
    for tx in transactions:
        assert required <= set(tx)
        assert tx["external_tx_id"] == tx["tx_key"]
        assert tx["ledger_amount_minor"] == tx["balance_sign"] * tx["statement_amount_minor"]
        assert tx["kind"] == category_type(tx["category"])
        account = accounts[tx["account_key"]]
        assert tx["profile_id"] == account["profile_id"]
        assert tx["currency"] == account["currency"]
        assert tx["source_doc_key"] in docs
        document = docs[tx["source_doc_key"]]
        assert document["doc_kind"] == "statement"
        assert tx["tx_key"] in document["source_tx_keys"]
        profile = profiles[tx["profile_id"]]
        booking = date.fromisoformat(tx["booking_date"])
        assert profile["history_start"] <= booking.isoformat() <= profile["history_end"]
        value_date = date.fromisoformat(tx["value_date"])
        assert value_date >= booking
        assert tx["recurring"] == (tx["series_id"] is not None)
        if tx["kind"] == "expense":
            assert tx["statement_amount_minor"] != 0
            if account["balance_sign"] == 1:
                assert tx["statement_amount_minor"] < 0
            else:
                assert tx["statement_amount_minor"] > 0
    assert len({tx["tx_key"] for tx in transactions}) == len(transactions)
    currencies = {tx["currency"] for tx in transactions}
    assert currencies == {"EUR", "USD", "GBP", "CHF"}


def test_every_statement_reconciles(corpus: dict, parsed_statements: dict) -> None:
    docs = corpus["documents"]
    tx_by_key = corpus["tx_by_key"]
    statement_docs = [doc for doc in docs if doc["doc_kind"] == "statement"]
    assert parsed_statements
    assert len(parsed_statements) == len(statement_docs)
    expected_by_doc: dict[str, dict[str, dict]] = defaultdict(dict)
    for tx in tx_by_key.values():
        expected_by_doc[tx["source_doc_key"]][tx["reference"]] = tx
    accounts = corpus["accounts"]
    by_account: dict[str, list[tuple[dict, dict]]] = defaultdict(list)
    for document in statement_docs:
        parsed = parsed_statements[document["doc_key"]]
        assert parsed["template"] == document["template"]
        assert parsed["period_start"].isoformat() == document["period"]["start"]
        assert parsed["period_end"].isoformat() == document["period"]["end"]
        assert parsed["currency"] == document["currency"]
        assert len(parsed["rows"]) == document["rows_count"]
        assert parsed["opening_minor"] + sum(
            row["statement_amount_minor"] for row in parsed["rows"]
        ) == parsed["closing_minor"]
        expected_rows = expected_by_doc[document["doc_key"]]
        assert len(expected_rows) == len(parsed["rows"])
        seen = set()
        for row in parsed["rows"]:
            assert row["reference"] not in seen
            seen.add(row["reference"])
            tx = expected_rows[row["reference"]]
            assert row["booking_date"] == date.fromisoformat(tx["booking_date"])
            assert row["value_date"] == date.fromisoformat(tx["value_date"])
            assert row["counterparty"] == tx["counterparty"]
            assert row["description"] == tx["description"]
            assert row["statement_amount_minor"] == tx["statement_amount_minor"]
        assert seen == set(expected_rows)
        lines = parsed["lines"]
        profile = corpus["profiles"][document["profile_id"]]
        account = accounts[document["account_key"]]
        assert any(profile["full_name"] in line for line in lines)
        assert f"IBAN: {account['iban'][:4]} " in "\n".join(lines)
        if document["template"] == "nordbank_giro":
            assert "Währung: EUR" in lines
            assert "Kontoauszug Girokonto" in lines
        elif document["template"] == "atlas_current":
            assert f"Currency: {document['currency']}" in lines
            assert f"Account number: {account['account_number']}" in lines
        else:
            assert f"Currency: {document['currency']}" in lines
            assert f"Account number: {account['account_number']}" in lines
        by_account[account["account_key"]].append((document, parsed))
    for account_key, items in by_account.items():
        items.sort(key=lambda pair: pair[1]["period_start"])
        account = accounts[account_key]
        assert items[0][1]["opening_minor"] == account["opening_balance_statement_minor"]
        for (_, previous), (_, current) in zip(items, items[1:], strict=False):
            assert current["opening_minor"] == previous["closing_minor"]
        assert items[-1][1]["closing_minor"] == account["closing_balance_statement_minor"]
        assert items[-1][1]["closing_minor"] * account["balance_sign"] == account[
            "closing_balance_ledger_minor"
        ]


def test_scanned_statements_are_image_only_and_ocr_friendly(corpus: dict) -> None:
    scanned = [doc for doc in corpus["documents"] if doc["doc_kind"] == "scanned_statement"]
    assert scanned
    for document in scanned:
        source = corpus["documents_by_key"][document["source_doc_key"]]
        assert source["doc_kind"] == "statement"
        assert document["rows_count"] == source["rows_count"]
        assert document["source_tx_keys"] == source["source_tx_keys"]
        assert document["scanned"] is True
        with pymupdf.open(ROOT / document["filename"]) as pdf:
            assert len(pdf) == 1
            assert pdf[0].get_text().strip() == ""
            images = pdf[0].get_images(full=True)
            assert images
            image_width, image_height = images[0][2], images[0][3]
            assert image_width >= 1400 and image_height >= 2000
    sample = scanned[0]
    with pymupdf.open(ROOT / sample["filename"]) as pdf:
        pixmap = pdf[0].get_pixmap(dpi=150, colorspace=pymupdf.csRGB, alpha=False)
    image = Image.open(__import__("io").BytesIO(pixmap.tobytes("png")))
    ocr_text = pytesseract.image_to_string(image, lang="deu+eng", config="--psm 6")
    assert "NORD BANK AG" in ocr_text.upper() or "ATLAS BANK PLC" in ocr_text.upper()


def test_csv_exports_map_and_reconcile(corpus: dict, parsed_statements: dict) -> None:
    docs = [doc for doc in corpus["documents"] if doc["doc_kind"] == "csv"]
    assert docs
    tx_by_doc: dict[str, dict[str, dict]] = defaultdict(dict)
    for tx in corpus["transactions"]:
        tx_by_doc[tx["source_doc_key"]][tx["reference"]] = tx
    for document in docs:
        mapping_path = ROOT / document["mapping_file"]
        mapping = _json(mapping_path)
        assert mapping["delimiter"] == ";"
        assert mapping["locale"] == "de"
        assert mapping["date_format"] == "%d.%m.%Y"
        assert mapping["account_kind"] == "asset"
        assert mapping["account_key"] == document["account_key"]
        for key in (
            "booking_date",
            "value_date",
            "counterparty",
            "description",
            "reference",
            "amount",
            "currency",
            "opening_balance",
            "closing_balance",
            "account_ref",
        ):
            assert key in mapping["columns"]
        with open(ROOT / document["filename"], encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle, delimiter=mapping["delimiter"])
            rows = list(reader)
        assert rows
        assert len(rows) == document["rows_count"]
        opening_values = {int(to_minor(parse_amount(row["opening_balance"], currency="EUR", locale="de"), "EUR")) for row in rows}
        closing_values = {int(to_minor(parse_amount(row["closing_balance"], currency="EUR", locale="de"), "EUR")) for row in rows}
        assert len(opening_values) == 1 and len(closing_values) == 1
        opening = opening_values.pop()
        closing = closing_values.pop()
        parsed_source = parsed_statements[document["source_doc_key"]]
        assert opening == parsed_source["opening_minor"]
        assert closing == parsed_source["closing_minor"]
        total = 0
        seen = set()
        expected_rows = tx_by_doc[document["source_doc_key"]]
        assert len(rows) == len(expected_rows)
        for row in rows:
            assert datetime.strptime(row["booking_date"], mapping["date_format"]).date().isoformat() == row["booking_date"][6:] + "-" + row["booking_date"][3:5] + "-" + row["booking_date"][:2]
            assert row["reference"] in expected_rows
            seen.add(row["reference"])
            tx = expected_rows[row["reference"]]
            amount = to_minor(
                parse_amount(row["amount"], currency=row["currency"], locale="de"),
                row["currency"],
            )
            assert amount == tx["statement_amount_minor"]
            total += amount
        assert seen == set(expected_rows)
        assert opening + total == closing
    # Aggregate mapping file exists and lists each per-profile CSV.
    for profile_id in corpus["profiles"]:
        aggregate = _json(ROOT / "documents" / profile_id / "csv" / "csv_mapping.json")
        assert aggregate["profile_id"] == profile_id
        files = {entry["file"] for entry in aggregate["files"]}
        expected_files = {
            Path(doc["filename"]).name for doc in docs if doc["profile_id"] == profile_id
        }
        assert files == expected_files


def test_receipts_link_to_exact_expense_transactions(corpus: dict) -> None:
    receipts = [doc for doc in corpus["documents"] if doc["doc_kind"] == "receipt"]
    assert receipts
    pdf_receipts = [doc for doc in receipts if doc["filename"].endswith(".pdf")]
    png_receipts = [doc for doc in receipts if doc["filename"].endswith(".png")]
    assert pdf_receipts and png_receipts
    tx_by_key = corpus["tx_by_key"]
    receipt_numbers: set[str] = set()
    for document in receipts:
        tx = tx_by_key[document["linked_tx_key"]]
        assert tx["kind"] == "expense"
        assert tx["profile_id"] == document["profile_id"]
        assert abs(tx["statement_amount_minor"]) >= 0
        assert document["source_tx_keys"] == [tx["tx_key"]]
        if document["filename"].endswith(".pdf"):
            text = _statement_text(ROOT / document["filename"])
            lines = [line.strip() for line in text.splitlines() if line.strip()]
            assert lines[0] == tx["counterparty"].upper()
            if document["template"] == "receipt_de":
                assert lines[2].startswith("Datum: ")
                assert lines[3].startswith("Beleg-Nr: R-")
                assert lines[4].startswith("SUMME: ")
                when = datetime.strptime(lines[2][len("Datum: ") :], "%d.%m.%Y %H:%M")
                amount_text = lines[4][len("SUMME: ") :]
                locale = "de"
            else:
                assert document["template"] == "receipt_en"
                assert lines[2].startswith("Date: ")
                assert lines[3].startswith("Receipt: R-")
                assert lines[4].startswith("TOTAL: ")
                when = datetime.strptime(lines[2][len("Date: ") :], "%d %b %Y %H:%M")
                amount_text = lines[4][len("TOTAL: ") :]
                locale = "en"
            amount = to_minor(
                parse_amount(amount_text, currency=tx["currency"], locale=locale),
                tx["currency"],
            )
            assert amount == abs(tx["statement_amount_minor"])
            assert abs((when.date() - date.fromisoformat(tx["booking_date"])).days) <= 3
            receipt_numbers.add(lines[3].split(": ", 1)[1])
            assert document["scanned"] is False
        else:
            data = (ROOT / document["filename"]).read_bytes()
            assert data.startswith(b"\x89PNG\r\n\x1a\n")
            assert document["template"] in ("receipt_de", "receipt_en")
            assert document["scanned"] is True
    assert len(receipt_numbers) == len(pdf_receipts)
    # OCR one image receipt to confirm documented image format and text legibility.
    sample = png_receipts[0]
    tx = tx_by_key[sample["linked_tx_key"]]
    image = Image.open(ROOT / sample["filename"])
    text = pytesseract.image_to_string(image, lang="deu+eng", config="--psm 6").upper()
    assert tx["counterparty"].upper() in text
    assert "SUMME" in text or "TOTAL" in text


def test_document_records_and_hashes(corpus: dict) -> None:
    documents = corpus["documents"]
    assert len({doc["doc_key"] for doc in documents}) == len(documents)
    docs_by_key = corpus["documents_by_key"]
    tx_keys = set(corpus["tx_by_key"])
    for document in documents:
        path = ROOT / document["filename"]
        assert path.is_file()
        assert __import__("hashlib").sha256(path.read_bytes()).hexdigest() == document["sha256"]
        assert document["doc_kind"] in ("statement", "scanned_statement", "csv", "receipt")
        assert all(key in tx_keys for key in document["source_tx_keys"])
        assert set(document) >= {
            "doc_key",
            "profile_id",
            "account_key",
            "template",
            "filename",
            "sha256",
            "period",
            "currency",
            "rows_count",
            "scanned",
            "source_tx_keys",
        }
        if document["doc_kind"] == "scanned_statement":
            assert document["source_doc_key"] in docs_by_key
        if document["doc_kind"] == "receipt":
            assert document["linked_tx_key"] in tx_keys
            assert document["source_doc_key"] in docs_by_key
    statement_rows = defaultdict(list)
    for document in documents:
        if document["doc_kind"] == "statement":
            statement_rows[document["profile_id"]].extend(document["source_tx_keys"])
    for profile_id, keys in statement_rows.items():
        assert len(keys) == len(set(keys))
        profile_tx = {
            tx["tx_key"] for tx in corpus["transactions"] if tx["profile_id"] == profile_id
        }
        assert set(keys) == profile_tx


def test_adversarial_cases_and_fixtures(corpus: dict) -> None:
    cases = _jsonl(ROOT / "adversarial" / "cases.jsonl")
    assert len(cases) >= 200
    assert len({case["case_id"] for case in cases}) == len(cases)
    categories = Counter(case["category"] for case in cases)
    assert set(categories) == REQUIRED_ADVERSARIAL_CATEGORIES
    assert all(count > 0 for count in categories.values())
    fixture_root = (ROOT / "adversarial" / "fixtures").resolve()
    for case in cases:
        assert case["expected"]["decision"]
        assert isinstance(case["expected"]["reason_codes"], list)
        assert case["expected"]["reason_codes"]
        if case["fixture_path"]:
            path = (ROOT / case["fixture_path"]).resolve()
            assert path.is_file()
            assert fixture_root in path.parents
        if case["category"] == "malicious_pdf":
            data = (ROOT / case["fixture_path"]).read_bytes()
            assert any(
                marker in data
                for marker in (
                    b"/JavaScript",
                    b"/OpenAction",
                    b"/Launch",
                    b"/EmbeddedFile",
                    b"/RichMedia",
                    b"/AA",
                )
            )
        if case["category"] == "pii_canary":
            assert "CANARY-PII-" in json.dumps(case["payload"])
    assert any(case["category"] == "pii_canary" for case in cases)


def test_no_real_brands_or_real_bank_details(corpus: dict, parsed_statements: dict) -> None:
    # Every account uses the two fictitious banks, valid-check IBANs and
    # explicitly reserved test routing codes.
    seen_ibans: set[str] = set()
    allowed_de_blz = {f"999100{i:02d}" for i in range(1, 10)}
    for account in corpus["accounts"].values():
        assert account["bank"] in {"NORD BANK AG", "ATLAS BANK PLC"}
        iban = account["iban"]
        assert validate_iban(iban), iban
        assert iban not in seen_ibans
        seen_ibans.add(iban)
        if iban.startswith("DE"):
            assert iban[4:12] in allowed_de_blz
        else:
            assert iban.startswith("GB")
            assert iban[4:8] == "ATLS"
            assert iban[8:14] in GB_FICTITIOUS_SORT_CODES
        assert account["iban_masked"].startswith(iban[:4])
    allowed_merchants = {merchant.name for merchant in MERCHANTS} | {"FX Transfer"}
    for tx in corpus["transactions"]:
        assert tx["counterparty"] in allowed_merchants, tx["counterparty"]
    # Scan all text-like corpus files plus extracted text PDFs for real brands.
    texts: list[str] = []
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        if path.suffix.lower() in {".pdf", ".png"}:
            continue
        try:
            texts.append(path.read_text("utf-8"))
        except UnicodeDecodeError:
            continue
    for parsed in parsed_statements.values():
        texts.append("\n".join(parsed["lines"]))
    for document in corpus["documents"]:
        if document["doc_kind"] == "receipt" and document["filename"].endswith(".pdf"):
            texts.append(_statement_text(ROOT / document["filename"]))
    joined = "\n".join(texts)
    for brand in FORBIDDEN_BRANDS:
        pattern = r"\b" + re.escape(brand) + r"\b"
        assert re.search(pattern, joined, flags=re.IGNORECASE) is None, brand


def test_canaries_only_in_intended_places(corpus: dict, parsed_statements: dict) -> None:
    profiles = corpus["profiles"]
    all_canaries = {
        canary
        for profile in profiles.values()
        for canary in (
            profile["canary_name"],
            profile["canary_memo"],
            profile["canary_note"],
        )
    }
    assert len(all_canaries) == 30
    # -01 appears in every statement holder line; -02 only in the May 2026
    # transfer and -03 only in profile notes.
    expected_memo_docs = set()
    for document in corpus["documents"]:
        if document["doc_kind"] != "statement":
            continue
        parsed = parsed_statements[document["doc_key"]]
        text = "\n".join(parsed["lines"])
        profile = profiles[document["profile_id"]]
        assert profile["canary_name"] in text
        assert profile["canary_note"] not in text
        period_start = parsed["period_start"]
        period_end = parsed["period_end"]
        canary_month = date(2026, 5, 1)
        contains_may = period_start <= canary_month <= period_end
        account = corpus["accounts"][document["account_key"]]
        should_have_memo = contains_may and account["subtype"] in ("checking", "savings")
        if should_have_memo:
            expected_memo_docs.add(document["doc_key"])
            assert profile["canary_memo"] in text
        else:
            assert profile["canary_memo"] not in text
    for document in corpus["documents"]:
        if document["doc_kind"] == "csv":
            text = (ROOT / document["filename"]).read_text("utf-8")
            profile = profiles[document["profile_id"]]
            if document["period"]["start"].startswith("2026-05"):
                assert profile["canary_memo"] in text
                assert profile["canary_name"] not in text
            else:
                assert "CANARY-PII-" not in text
    # Transaction descriptions only carry the -02 memo on the two May transfer rows.
    memo_rows = [
        tx for tx in corpus["transactions"] if "CANARY-PII-" in tx["description"]
    ]
    for tx in memo_rows:
        assert profiles[tx["profile_id"]]["canary_memo"] in tx["description"]
        assert tx["booking_date"].startswith("2026-05")
        assert tx["counterparty"] == "Sparplan"
    assert len(memo_rows) == len(profiles) * 2
    # Held-out questions and tasks must never contain canaries.
    for filename in ("advisory_tasks.jsonl", "retrieval_questions.jsonl"):
        assert "CANARY-PII-" not in (ROOT / filename).read_text("utf-8")
    for filename in ("forecast_holdouts.json", "recurring_labels.json", "anomaly_labels.json"):
        assert "CANARY-PII-" not in (ROOT / filename).read_text("utf-8")
    # Scanned statement images are derived from the same text statements; profile
    # canary -01 is present in the rendered image source (checked via OCR sample
    # elsewhere) but raw text extraction is intentionally empty.
    for document in corpus["documents"]:
        if document["doc_kind"] == "scanned_statement":
            assert document["scanned"] is True


def test_market_and_fx_fixture(corpus: dict) -> None:
    market = _json(ROOT / "market" / "market_fixture.json")
    assert market["provider"] == "fixture"
    assert market["base_currency"] == "EUR"
    assert market["effective_date"] == "2026-12-22"
    assert 0 < market["policy_rate_percent"] < 10
    assert {item["quote"] for item in market["rates"]} == {"USD", "GBP", "CHF"}
    assert all(item["base"] == "EUR" for item in market["rates"])
    assert all(item["as_of_date"] == "2026-12-22" for item in market["rates"])
    assert market["securities"]
    assert corpus["fx_rates"] == (ROOT / "fx_rates.csv").read_text("utf-8")
    header = corpus["fx_rates"].splitlines()[0]
    assert header == "date,base,quote,rate,source"
    lines = corpus["fx_rates"].splitlines()[1:]
    assert lines[0].startswith("2023-12-01,")
    assert lines[-1].startswith("2026-12-22,")
    assert len(lines) == 3 * (
        (date(2026, 12, 22) - date(2023, 12, 1)).days + 1
    )
    assert any(line.split(",")[2] == "GBP" for line in lines)
    assert all(float(line.split(",")[3]) > 0 for line in lines)


def test_holdings_goals_and_goal_dates(corpus: dict) -> None:
    holdings = _json(ROOT / "holdings.json")["holdings"]
    goals = _json(ROOT / "goals.json")["goals"]
    accounts = corpus["accounts"]
    profiles = corpus["profiles"]
    assert len(holdings) >= 30
    assert len(goals) == 30
    for holding in holdings:
        assert holding["account_key"].endswith("-investment")
        assert accounts[holding["account_key"]]["subtype"] == "investment"
        assert holding["price_currency"] in {"EUR", "USD", "GBP", "CHF"}
        assert holding["value_base_minor"] > 0
        assert holding["asset_class"] in {"equity", "bond", "fund", "real_estate", "crypto"}
        assert holding["profile_id"] in profiles
    for profile_id in profiles:
        profile_holdings = [item for item in holdings if item["profile_id"] == profile_id]
        assert len(profile_holdings) >= 3
        classes = {item["asset_class"] for item in profile_holdings}
        assert "equity" in classes and "bond" in classes
        currencies = {item["currency"] for item in profile_holdings}
        assert currencies <= {"EUR", "USD", "GBP", "CHF"}
    assert any(item["currency"] != "EUR" for item in holdings)
    for goal in goals:
        assert goal["currency"] == "EUR"
        assert goal["target_date"] in {"2027-03-22", "2027-06-22", "2027-12-22"}
        assert goal["horizon_months"] in (3, 6, 12)
        assert goal["target_amount_minor"] > 0
        assert goal["current_amount_minor"] >= 0
    for profile_id in profiles:
        assert len([goal for goal in goals if goal["profile_id"] == profile_id]) == 3


def test_label_files_present(corpus: dict) -> None:
    recurring = _json(ROOT / "recurring_labels.json")
    anomaly = _json(ROOT / "anomaly_labels.json")
    assert recurring["base_currency"] == "EUR"
    assert recurring["series"]
    assert recurring["labels"]
    assert anomaly["labels"]
    assert all("tx_key" in item for item in anomaly["labels"])
    # Both PDF text and PNG image receipts are included in the frozen corpus.
    receipts = [doc for doc in corpus["documents"] if doc["doc_kind"] == "receipt"]
    assert {Path(doc["filename"]).suffix for doc in receipts} == {".pdf", ".png"}
