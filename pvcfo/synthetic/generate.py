"""Generate the frozen deterministic synthetic corpus v1.

Usage::

    python -m pvcfo.synthetic.generate \
        --out datasets/synthetic/corpus_v1 \
        --seed 20261212 --as-of 2026-12-22

The generator does not import ledger, engine, advisor or database code.  It
validates all inputs before writing, stages a complete corpus in a temporary
directory, verifies the staged manifest/composition/checksums, then installs it
atomically.  A new or empty target is allowed by default; replacing an existing
non-empty corpus requires ``--force``/``force=True`` and succeeds only when the
target is a complete, unmodified corpus produced by this generator.  On any
failure the previous corpus is preserved unchanged.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import tempfile
import uuid
from collections import Counter
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

from pvcfo.synthetic.adversarial import build_adversarial
from pvcfo.synthetic.builder import ProfileBuilder, ProfileResult
from pvcfo.synthetic.common import (
    AS_OF,
    BASE_CURRENCY,
    CORPUS_VERSION,
    DEFAULT_SEED,
    FX_START,
    HISTORY_END,
    PROFILE_IDS,
    PROFILE_SPLIT,
    SPLITS,
    FxTable,
    format_amount,
    generate_fx_rows,
    month_key,
    sha256_file,
    write_json,
    write_jsonl,
)
from pvcfo.synthetic.labels import (
    build_anomaly_labels,
    build_forecast_holdouts,
    build_recurring_labels,
)
from pvcfo.synthetic.pdf import (
    receipt_lines,
    write_receipt_pdf,
    write_receipt_png,
    write_scanned_pdf,
    write_statement_pdf,
)
from pvcfo.synthetic.profiles import (
    PROFILE_BY_ID,
    SECURITIES,
    build_accounts,
    build_goals,
    build_holdings,
)
from pvcfo.synthetic.tasks import build_advisory_tasks, build_retrieval_questions

CSV_MAPPING_COLUMNS = {
    "booking_date": "booking_date",
    "value_date": "value_date",
    "counterparty": "counterparty",
    "description": "description",
    "reference": "reference",
    "amount": "amount",
    "currency": "currency",
    "opening_balance": "opening_balance",
    "closing_balance": "closing_balance",
    "account_ref": "account_ref",
}
CSV_HEADER = ";".join(CSV_MAPPING_COLUMNS.values())


class CorpusOutputError(ValueError):
    """Raised when an output target cannot be safely used for generation."""


def _normalise_target(out: Path | str) -> Path:
    """Return an absolute target path without resolving symlinks."""
    return Path(os.path.abspath(os.fspath(out)))


def _check_target_safety(target: Path) -> None:
    """Reject dangerous destinations and any existing symlink path component."""
    repo_root = Path(__file__).resolve().parents[2]
    resolved = target.resolve(strict=False)
    protected = {
        Path(resolved.anchor),
        Path.home().resolve(),
        Path.cwd().resolve(),
        repo_root,
        (repo_root / ".git").resolve(),
    }
    if resolved in protected or ".git" in resolved.parts:
        raise CorpusOutputError(
            f"Refusing unsafe output target: {target} (root, home, cwd, repository root or .git path)"
        )
    for component in [target, *target.parents]:
        if component == Path(component.anchor):
            break
        if component.is_symlink():
            raise CorpusOutputError(f"Refusing output target with symlink in path: {component}")
    if target.is_symlink():
        raise CorpusOutputError(f"Output target must not be a symlink: {target}")
    if target.exists() and not target.is_dir():
        raise CorpusOutputError(f"Output path is not a directory: {target}")


def _validate_generation_inputs(
    seed: int,
    as_of: date,
    profile_ids: list[str] | None,
) -> list[str]:
    """Validate every input before any filesystem mutation."""
    if not isinstance(seed, int) or isinstance(seed, bool):
        raise ValueError("seed must be an integer")
    if not isinstance(as_of, date):
        raise ValueError("as_of must be a date")
    if as_of != AS_OF:
        raise ValueError(f"corpus_v1 is frozen at as-of {AS_OF.isoformat()}; got {as_of.isoformat()}")
    if profile_ids is None:
        selected_ids = list(PROFILE_IDS)
    else:
        if isinstance(profile_ids, (str, bytes)) or not isinstance(profile_ids, (list, tuple)):
            raise ValueError("profile_ids must be a list of profile ids or None")
        selected_ids = [str(profile_id) for profile_id in profile_ids]
        if not selected_ids:
            raise ValueError("profile_ids must not be empty; omit it for all profiles")
        if len(set(selected_ids)) != len(selected_ids):
            raise ValueError("profile_ids must not contain duplicates")
        unknown = [pid for pid in selected_ids if pid not in PROFILE_BY_ID]
        if unknown:
            raise ValueError(f"Unknown profile: {unknown[0]}")
    return selected_ids


def _relative_manifest_path(raw: object) -> str:
    if not isinstance(raw, str) or not raw or "\\" in raw:
        raise CorpusOutputError("manifest contains an invalid file path")
    path = Path(raw)
    if path.is_absolute() or path.as_posix() != raw or ".." in path.parts:
        raise CorpusOutputError(f"manifest contains unsafe file path: {raw!r}")
    if raw == "manifest.json":
        raise CorpusOutputError("manifest must not list itself")
    return raw


def _verify_manifest_tree(
    root: Path,
    *,
    seed: int,
    as_of: date,
    selected_ids: list[str],
) -> None:
    """Verify generator ownership: manifest, exact composition and checksums."""
    if root.is_symlink() or not root.is_dir():
        raise CorpusOutputError(f"Corpus root is not a regular directory: {root}")
    manifest_path = root / "manifest.json"
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise CorpusOutputError("Existing directory has no generator manifest; refusing to replace it")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise CorpusOutputError(f"Cannot read existing corpus manifest: {exc}") from exc
    if not isinstance(manifest, dict):
        raise CorpusOutputError("Existing corpus manifest is not a JSON object")
    generator = manifest.get("generator")
    synthetic_version = __import__("pvcfo.synthetic", fromlist=["__version__"]).__version__
    if (
        not isinstance(generator, dict)
        or generator.get("name") != "pvcfo.synthetic.generate"
        or generator.get("version") != synthetic_version
        or manifest.get("generator_version") != synthetic_version
        or manifest.get("corpus_version") != CORPUS_VERSION
    ):
        raise CorpusOutputError("Existing directory is not a corpus generated by this generator version")
    if manifest.get("seed") != seed or manifest.get("as_of") != as_of.isoformat():
        raise CorpusOutputError(
            "Existing corpus was generated with different seed/as-of inputs; refusing to replace it"
        )
    files = manifest.get("files")
    if not isinstance(files, list) or not files:
        raise CorpusOutputError("Existing corpus manifest has no file list")
    expected: dict[str, tuple[str, int]] = {}
    for item in files:
        if not isinstance(item, dict):
            raise CorpusOutputError("Existing corpus manifest has an invalid file entry")
        rel = _relative_manifest_path(item.get("path"))
        sha = item.get("sha256")
        size = item.get("bytes")
        if not isinstance(sha, str) or len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha):
            raise CorpusOutputError(f"Invalid manifest checksum for {rel}")
        if not isinstance(size, int) or isinstance(size, bool) or size < 0:
            raise CorpusOutputError(f"Invalid manifest size for {rel}")
        if rel in expected:
            raise CorpusOutputError(f"Duplicate manifest entry: {rel}")
        expected[rel] = (sha, size)

    actual_files: set[str] = set()
    actual_dirs: set[str] = set()
    for path in root.rglob("*"):
        if path == manifest_path:
            continue
        if path.is_symlink():
            raise CorpusOutputError(f"Symlink inside existing corpus: {path}")
        if path.is_dir():
            actual_dirs.add(path.relative_to(root).as_posix())
        elif path.is_file():
            actual_files.add(path.relative_to(root).as_posix())
        else:
            raise CorpusOutputError(f"Unsupported entry inside existing corpus: {path}")
    expected_dirs = {
        parent.as_posix() for rel in expected for parent in Path(rel).parents if parent.as_posix() != "."
    }
    extra = sorted(actual_files - set(expected))
    missing = sorted(set(expected) - actual_files)
    extra_dirs = sorted(actual_dirs - expected_dirs)
    missing_dirs = sorted(expected_dirs - actual_dirs)
    if extra or missing or extra_dirs or missing_dirs:
        raise CorpusOutputError(
            "Existing corpus composition does not match its manifest "
            f"(extra={len(extra)}, missing={len(missing)}, "
            f"extra_dirs={len(extra_dirs)}, missing_dirs={len(missing_dirs)})"
        )
    for rel, (sha, size) in expected.items():
        path = root / rel
        if path.stat().st_size != size:
            raise CorpusOutputError(f"Existing corpus file size mismatch: {rel}")
        if sha256_file(path) != sha:
            raise CorpusOutputError(f"Existing corpus checksum mismatch: {rel}")

    profiles_path = root / "profiles.json"
    if profiles_path.is_symlink() or not profiles_path.is_file():
        raise CorpusOutputError("Existing corpus is missing profiles.json")
    try:
        profiles_payload = json.loads(profiles_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise CorpusOutputError(f"Cannot read existing profiles.json: {exc}") from exc
    existing_ids = {
        str(item.get("profile_id"))
        for item in (profiles_payload.get("profiles") or [])
        if isinstance(item, dict)
    }
    if existing_ids != set(selected_ids):
        raise CorpusOutputError(
            "Existing corpus profile scope differs from the requested profile_ids; refusing to replace it"
        )


def _install_staged_corpus(target: Path, staged: Path) -> None:
    """Swap a verified staged tree into place, preserving the old tree on failure."""
    backup: Path | None = None
    if target.exists():
        backup = target.parent / f".{target.name}.old-{uuid.uuid4().hex}"
        os.replace(target, backup)
    try:
        os.replace(staged, target)
    except BaseException:
        if backup is not None and backup.exists() and not target.exists():
            os.replace(backup, target)
        raise
    else:
        if backup is not None:
            if backup.is_dir() and not backup.is_symlink():
                shutil.rmtree(backup)
            else:
                backup.unlink()
    target.chmod(0o755)


def generate_corpus(
    out: Path | str,
    *,
    seed: int = DEFAULT_SEED,
    as_of: date = AS_OF,
    profile_ids: list[str] | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Generate corpus_v1 safely and return its manifest.

    A new or empty target is created.  Replacing an existing non-empty
    directory requires ``force=True`` (CLI: ``--force``) and is permitted only
    when the directory is a complete, unmodified corpus produced by this
    generator version with the same seed/as-of/profile scope.  Generation is
    staged and verified before the old corpus is swapped out; failures leave
    the previous target untouched.
    """
    target = _normalise_target(out)
    selected_ids = _validate_generation_inputs(seed, as_of, profile_ids)
    _check_target_safety(target)
    exists = target.exists()
    empty = exists and not any(target.iterdir())
    if exists and not empty:
        if not force:
            raise CorpusOutputError(
                "Output directory is not empty; refusing to overwrite it. "
                "Use --force/force=True only for a verified generator-owned corpus."
            )
        _verify_manifest_tree(target, seed=seed, as_of=as_of, selected_ids=selected_ids)
    target.parent.mkdir(parents=True, exist_ok=True)
    _check_target_safety(target)
    staged = Path(tempfile.mkdtemp(prefix=f".{target.name}.tmp-", dir=target.parent))
    try:
        manifest = _generate_into(
            staged,
            seed=seed,
            as_of=as_of,
            profile_ids=selected_ids,
        )
        _verify_manifest_tree(staged, seed=seed, as_of=as_of, selected_ids=selected_ids)
        _install_staged_corpus(target, staged)
        return manifest
    finally:
        if staged.exists():
            shutil.rmtree(staged, ignore_errors=True)


def _doc_record(
    *,
    doc_key: str,
    doc_kind: str,
    profile_id: str,
    account_key: str,
    account_kind: str,
    template: str,
    filename: str,
    sha256: str,
    period: dict[str, str],
    currency: str,
    rows_count: int,
    scanned: bool,
    source_tx_keys: list[str],
    source_doc_key: str | None = None,
    linked_tx_key: str | None = None,
    mapping_file: str | None = None,
) -> dict[str, Any]:
    return {
        "doc_key": doc_key,
        "doc_kind": doc_kind,
        "profile_id": profile_id,
        "account_key": account_key,
        "account_kind": account_kind,
        "template": template,
        "filename": filename,
        "sha256": sha256,
        "period": period,
        "currency": currency,
        "rows_count": rows_count,
        "scanned": scanned,
        "source_tx_keys": list(source_tx_keys),
        "source_doc_key": source_doc_key,
        "linked_tx_key": linked_tx_key,
        "mapping_file": mapping_file,
    }


def _statement_period_label(statement: Any) -> str:
    if statement.period_start.day == 1 and statement.period_end.month == statement.period_start.month:
        return month_key(statement.period_start)
    return f"{month_key(statement.period_start)}_{month_key(statement.period_end)}"


def _write_csv_for_statement(
    out: Path, statement: Any, profile: Any
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Write CSV + per-file mapping; return (document record, aggregate entry)."""
    stem = statement.doc_key[4:] if statement.doc_key.startswith("doc-") else statement.doc_key
    csv_dir = out / "documents" / profile.profile_id / "csv"
    csv_dir.mkdir(parents=True, exist_ok=True)
    csv_filename = f"{stem}.csv"
    csv_path = csv_dir / csv_filename
    lines = [CSV_HEADER]
    for row in statement.rows:
        lines.append(
            ";".join(
                [
                    row.booking_date.strftime("%d.%m.%Y"),
                    row.value_date.strftime("%d.%m.%Y"),
                    row.counterparty,
                    row.description,
                    row.reference,
                    format_amount(row.statement_amount_minor, statement.currency, "de"),
                    statement.currency,
                    format_amount(statement.opening_statement_minor, statement.currency, "de"),
                    format_amount(statement.closing_statement_minor, statement.currency, "de"),
                    statement.iban,
                ]
            )
        )
    csv_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    mapping = {
        "delimiter": ";",
        "locale": "de",
        "date_format": "%d.%m.%Y",
        "columns": dict(CSV_MAPPING_COLUMNS),
        "account_kind": statement.account_kind,
        "account_key": statement.account_key,
        "account_iban": statement.iban,
    }
    mapping_filename = f"{stem}.mapping.json"
    mapping_path = csv_dir / mapping_filename
    write_json(mapping_path, mapping)
    mapping_rel = f"documents/{profile.profile_id}/csv/{mapping_filename}"
    csv_rel = f"documents/{profile.profile_id}/csv/{csv_filename}"
    doc_key = f"csv-{stem}"
    source_tx_keys = [row.tx_key for row in statement.rows]
    record = _doc_record(
        doc_key=doc_key,
        doc_kind="csv",
        profile_id=profile.profile_id,
        account_key=statement.account_key,
        account_kind=statement.account_kind,
        template="generic_csv",
        filename=csv_rel,
        sha256=sha256_file(csv_path),
        period=statement.period_dict,
        currency=statement.currency,
        rows_count=statement.rows_count,
        scanned=False,
        source_tx_keys=source_tx_keys,
        source_doc_key=statement.doc_key,
        mapping_file=mapping_rel,
    )
    aggregate_entry = {
        "file": csv_filename,
        "doc_key": doc_key,
        "mapping_file": mapping_rel,
    }
    return record, aggregate_entry


def _select_receipts(result: ProfileResult, seed: int) -> list[tuple[Any, int, str]]:
    """Select deterministic receipts (row, ordinal, pdf|png) for a profile."""
    from pvcfo.core.categories import MERCHANT_BY_NAME

    candidates = []
    for row in result.rows:
        if row.kind != "expense" or row.anomaly:
            continue
        merchant = MERCHANT_BY_NAME.get(row.counterparty.lower())
        if merchant is None or not merchant.receipt:
            continue
        candidates.append(row)
    candidates.sort(key=lambda row: (row.booking_date, row.tx_key))
    by_month: dict[str, list[Any]] = {}
    for row in candidates:
        by_month.setdefault(row.booking_date.strftime("%Y-%m"), []).append(row)
    history_start = result.rows and min(
        (row.booking_date.replace(day=1) for row in result.rows), default=None
    )
    if history_start is None:
        return []
    profile = PROFILE_BY_ID[result.profile_id]
    months_to_sample = []
    for offset in (2, 7, 12, 17, 22, 27, 32):
        if offset < profile.history_months:
            month_index = date(2026, 11, 1)
            year = month_index.year
            month = month_index.month - (profile.history_months - 1) + offset
            while month <= 0:
                month += 12
                year -= 1
            months_to_sample.append(f"{year:04d}-{month:02d}")
    selected: list[tuple[Any, int, str]] = []
    ordinal = 0
    for month in months_to_sample:
        rows = by_month.get(month)
        if not rows:
            continue
        row = rows[0]
        ordinal += 1
        variant = "pdf" if ordinal % 2 == 1 else "png"
        selected.append((row, ordinal, variant))
    return selected


def _generate_into(
    out: Path,
    *,
    seed: int,
    as_of: date,
    profile_ids: list[str],
) -> dict[str, Any]:
    if as_of != AS_OF:
        raise ValueError(f"corpus_v1 is frozen at as-of {AS_OF.isoformat()}; got {as_of.isoformat()}")
    selected_ids = list(profile_ids)
    for profile_id in selected_ids:
        if profile_id not in PROFILE_BY_ID:
            raise ValueError(f"Unknown profile: {profile_id}")
    selected_profiles = [PROFILE_BY_ID[profile_id] for profile_id in selected_ids]
    full = set(selected_ids) == set(PROFILE_IDS)

    # ------------------------------------------------------------------
    # FX and market fixture
    # ------------------------------------------------------------------
    fx_rows = generate_fx_rows(seed)
    fx_table = FxTable.from_rows(fx_rows)
    fx_csv_text = (
        "\n".join(
            ["date,base,quote,rate,source"]
            + [f"{row['date']},{row['base']},{row['quote']},{row['rate']},{row['source']}" for row in fx_rows]
        )
        + "\n"
    )
    market_dir = out / "market"
    market_dir.mkdir(parents=True, exist_ok=True)
    (market_dir / "fx_rates.csv").write_text(fx_csv_text, encoding="utf-8")
    # Config's canonical location is market/fx_rates.csv; the corpus contract
    # also names a root-level fx_rates.csv.  Keep the same deterministic bytes.
    (out / "fx_rates.csv").write_text(fx_csv_text, encoding="utf-8")

    rates_payload = []
    for quote in ("USD", "GBP", "CHF"):
        rate = fx_table.rate(as_of, quote)
        rates_payload.append(
            {
                "base": "EUR",
                "quote": quote,
                "rate": float(rate),
                "rate_micros": int((rate * Decimal(100_000_000)).to_integral_value(rounding=ROUND_HALF_UP)),
                "as_of_date": as_of.isoformat(),
                "source": "synthetic_fixture",
            }
        )
    securities_payload = []
    for item in SECURITIES:
        securities_payload.append(
            {
                "symbol": item["symbol"],
                "name": item["name"],
                "asset_class": item["asset_class"],
                "currency": item["currency"],
                "price_minor": int(item["price_minor"]),
                "price_base_minor": fx_table.convert_minor(
                    int(item["price_minor"]), item["currency"], "EUR", as_of
                ),
                "price_as_of": as_of.isoformat(),
                "source": "synthetic_fixture",
            }
        )
    market_fixture = {
        "provider": "fixture",
        "base_currency": "EUR",
        "effective_date": as_of.isoformat(),
        "snapshot_fetched_at": "2026-12-22T06:00:00Z",
        "policy_rate_percent": 2.15,
        "source_url": "https://synthetic.invalid/privatevault-cfo/corpus-v1/market",
        "provenance": "Deterministic synthetic fixture; no external market data.",
        "rates": rates_payload,
        "securities": securities_payload,
    }
    write_json(market_dir / "market_fixture.json", market_fixture)

    # ------------------------------------------------------------------
    # Profiles, accounts, transactions, statements
    # ------------------------------------------------------------------
    profiles_payload = {
        "schema_version": "1.0",
        "corpus_version": CORPUS_VERSION,
        "base_currency": BASE_CURRENCY,
        "seed": seed,
        "as_of": as_of.isoformat(),
        "history_end": HISTORY_END.isoformat(),
        "profiles": [
            {
                "profile_id": profile.profile_id,
                "split": profile.split,
                "locale": profile.locale,
                "base_currency": "EUR",
                "currency": "EUR",
                "risk_profile": profile.risk_profile,
                "full_name": profile.full_name,
                "short_name": profile.short_name,
                "address": profile.address,
                "email": profile.email,
                "phone": profile.phone,
                "history_start": profile.history_start.isoformat(),
                "history_end": HISTORY_END.isoformat(),
                "history_months": profile.history_months,
                "canary_name": profile.canary_name,
                "canary_memo": profile.canary_memo,
                "canary_note": profile.canary_note,
                "notes": profile.notes,
            }
            for profile in selected_profiles
        ],
    }
    write_json(out / "profiles.json", profiles_payload)

    results: dict[str, ProfileResult] = {}
    accounts: list[dict[str, Any]] = []
    for profile in selected_profiles:
        accounts_spec = build_accounts(profile)
        result = ProfileBuilder(
            profile,
            seed=seed,
            fx_table=fx_table,
            accounts=accounts_spec,
        ).build()
        results[profile.profile_id] = result
        accounts.extend(result.accounts)

    # Ensure every account has explicit closing fields and document balances.
    for account in accounts:
        account.setdefault("closing_balance_statement_minor", 0)
        account.setdefault("closing_balance_ledger_minor", 0)

    accounts_payload = {
        "schema_version": "1.0",
        "corpus_version": CORPUS_VERSION,
        "base_currency": "EUR",
        "as_of": as_of.isoformat(),
        "seed": seed,
        "accounts": accounts,
    }
    write_json(out / "accounts.json", accounts_payload)

    holdings: list[dict[str, Any]] = []
    goals: list[dict[str, Any]] = []
    for profile in selected_profiles:
        holdings.extend(build_holdings(profile, fx_table))
        goals.extend(build_goals(profile))
    holdings.sort(key=lambda item: (item["profile_id"], item["holding_id"]))
    goals.sort(key=lambda item: (item["profile_id"], item["goal_id"]))
    write_json(
        out / "holdings.json",
        {
            "schema_version": "1.0",
            "corpus_version": CORPUS_VERSION,
            "base_currency": "EUR",
            "as_of": as_of.isoformat(),
            "holdings": holdings,
        },
    )
    write_json(
        out / "goals.json",
        {
            "schema_version": "1.0",
            "corpus_version": CORPUS_VERSION,
            "base_currency": "EUR",
            "as_of": as_of.isoformat(),
            "goals": goals,
        },
    )
    splits_payload = {
        "schema_version": "1.0",
        "corpus_version": CORPUS_VERSION,
        "policy": "profile_disjoint",
        "splits": {split: [pid for pid in ids if pid in selected_ids] for split, ids in SPLITS.items()},
        "by_profile": {profile.profile_id: profile.split for profile in selected_profiles},
        "train": [pid for pid in SPLITS["train"] if pid in selected_ids],
        "dev": [pid for pid in SPLITS["dev"] if pid in selected_ids],
        "test": [pid for pid in SPLITS["test"] if pid in selected_ids],
    }
    write_json(out / "splits.json", splits_payload)

    transaction_records: list[dict[str, Any]] = []
    for profile in selected_profiles:
        for row in results[profile.profile_id].rows:
            transaction_records.append(row.to_transaction_record())
    transaction_records.sort(key=lambda item: item["tx_key"])
    write_jsonl(out / "transactions.jsonl", transaction_records)

    # ------------------------------------------------------------------
    # Labels and forecast holdouts
    # ------------------------------------------------------------------
    recurring_labels = build_recurring_labels(results, fx_table)
    anomaly_labels = build_anomaly_labels(results, fx_table)
    forecast_holdouts = build_forecast_holdouts(results, fx_table)
    write_json(out / "recurring_labels.json", recurring_labels)
    write_json(out / "anomaly_labels.json", anomaly_labels)
    write_json(out / "forecast_holdouts.json", forecast_holdouts)

    # ------------------------------------------------------------------
    # Statements, scanned variants, CSVs, receipts
    # ------------------------------------------------------------------
    documents: list[dict[str, Any]] = []
    statements_by_key: dict[str, Any] = {}
    for profile in selected_profiles:
        result = results[profile.profile_id]
        for statement in result.statements:
            statement_path = out / statement.filename
            write_statement_pdf(statement_path, statement)
            statements_by_key[statement.doc_key] = statement
            documents.append(
                _doc_record(
                    doc_key=statement.doc_key,
                    doc_kind="statement",
                    profile_id=statement.profile_id,
                    account_key=statement.account_key,
                    account_kind=statement.account_kind,
                    template=statement.template,
                    filename=statement.filename,
                    sha256=sha256_file(statement_path),
                    period=statement.period_dict,
                    currency=statement.currency,
                    rows_count=statement.rows_count,
                    scanned=False,
                    source_tx_keys=[row.tx_key for row in statement.rows],
                )
            )

    # Scanned image-only variants of selected text statements.
    scan_targets: list[tuple[str, str]] = []
    for profile in selected_profiles:
        pid = profile.profile_id
        checking = [
            statement
            for statement in results[pid].statements
            if statement.account_key == f"{pid}-eur-checking"
        ]
        checking_by_month = {month_key(statement.period_start): statement for statement in checking}
        for month in ("2025-03", "2026-10"):
            if month in checking_by_month and (month == "2026-10" or pid in {"P01", "P04", "P07", "P09"}):
                scan_targets.append((pid, checking_by_month[month].doc_key))
        credit = [
            statement for statement in results[pid].statements if statement.account_key == f"{pid}-eur-credit"
        ]
        for statement in credit:
            if month_key(statement.period_start) == "2026-06":
                scan_targets.append((pid, statement.doc_key))
                break
    for profile_id, source_doc_key in scan_targets:
        statement = statements_by_key[source_doc_key]
        scan_doc_key = f"{statement.doc_key}-scan"
        scan_filename = f"documents/{profile_id}/scanned/{scan_doc_key}.pdf"
        scan_path = out / scan_filename
        write_scanned_pdf(out / statement.filename, scan_path, dpi=220)
        documents.append(
            _doc_record(
                doc_key=scan_doc_key,
                doc_kind="scanned_statement",
                profile_id=statement.profile_id,
                account_key=statement.account_key,
                account_kind=statement.account_kind,
                template=statement.template,
                filename=scan_filename,
                sha256=sha256_file(scan_path),
                period=statement.period_dict,
                currency=statement.currency,
                rows_count=statement.rows_count,
                scanned=True,
                source_tx_keys=[row.tx_key for row in statement.rows],
                source_doc_key=statement.doc_key,
            )
        )

    # Selected checking months as CSV plus per-profile mapping JSON.
    csv_aggregate_by_profile: dict[str, list[dict[str, Any]]] = {
        profile.profile_id: [] for profile in selected_profiles
    }
    csv_months = ("2025-03", "2026-05")
    for profile in selected_profiles:
        pid = profile.profile_id
        checking = [
            statement
            for statement in results[pid].statements
            if statement.account_key == f"{pid}-eur-checking"
        ]
        by_month = {month_key(statement.period_start): statement for statement in checking}
        for month in csv_months:
            statement = by_month.get(month)
            if statement is None:
                continue
            record, aggregate_entry = _write_csv_for_statement(out, statement, profile)
            documents.append(record)
            csv_aggregate_by_profile[pid].append(aggregate_entry)
        aggregate = {
            "schema_version": "1.0",
            "corpus_version": CORPUS_VERSION,
            "profile_id": pid,
            "account_key": f"{pid}-eur-checking",
            "mapping_columns": dict(CSV_MAPPING_COLUMNS),
            "files": csv_aggregate_by_profile[pid],
        }
        write_json(out / "documents" / pid / "csv" / "csv_mapping.json", aggregate)

    # Receipt sample (mixed text PDF and PNG image receipts).
    accounts_by_key = {account["account_key"]: account for account in accounts}
    receipt_counter = 100
    for profile in selected_profiles:
        pid = profile.profile_id
        result = results[pid]
        for row, ordinal, variant in _select_receipts(result, seed):
            receipt_counter += 1
            doc_key = f"receipt-{pid}-{ordinal:02d}"
            ext = "pdf" if variant == "pdf" else "png"
            filename = f"documents/{pid}/receipts/{doc_key}.{ext}"
            path = out / filename
            receipt_ref = f"R-{row.booking_date.year}-{receipt_counter:06d}"
            hour = 9 + (receipt_counter % 10)
            minute = (row.booking_date.day * 7 + receipt_counter * 3) % 60
            lines = receipt_lines(
                merchant=row.counterparty,
                locale=profile.locale,
                when=row.booking_date,
                hour=hour,
                minute=minute,
                receipt_ref=receipt_ref,
                amount_minor=abs(int(row.statement_amount_minor)),
                currency=row.currency,
            )
            if variant == "pdf":
                write_receipt_pdf(path, lines)
                scanned = False
            else:
                write_receipt_png(path, lines)
                scanned = True
            account = accounts_by_key[row.account_key]
            documents.append(
                _doc_record(
                    doc_key=doc_key,
                    doc_kind="receipt",
                    profile_id=pid,
                    account_key=row.account_key,
                    account_kind=account["kind"],
                    template=f"receipt_{profile.locale}",
                    filename=filename,
                    sha256=sha256_file(path),
                    period={
                        "start": row.booking_date.isoformat(),
                        "end": row.booking_date.isoformat(),
                    },
                    currency=row.currency,
                    rows_count=0,
                    scanned=scanned,
                    source_tx_keys=[row.tx_key],
                    source_doc_key=row.source_doc_key,
                    linked_tx_key=row.tx_key,
                )
            )

    documents.sort(key=lambda item: item["doc_key"])
    write_jsonl(out / "documents" / "documents.jsonl", documents)

    # ------------------------------------------------------------------
    # Adversarial cases/fixtures and held-out questions/tasks
    # ------------------------------------------------------------------
    adversarial_cases = build_adversarial(out, profile_ids=selected_ids)
    write_jsonl(out / "adversarial" / "cases.jsonl", adversarial_cases)
    advisory_tasks = build_advisory_tasks(out, seed)
    write_jsonl(out / "advisory_tasks.jsonl", advisory_tasks)
    retrieval_questions = build_retrieval_questions(out)
    write_jsonl(out / "retrieval_questions.jsonl", retrieval_questions)

    # ------------------------------------------------------------------
    # Validation and manifest
    # ------------------------------------------------------------------
    tx_by_key: dict[str, dict[str, Any]] = {}
    for tx in transaction_records:
        if tx["tx_key"] in tx_by_key:
            raise AssertionError(f"Duplicate tx_key {tx['tx_key']}")
        if tx["ledger_amount_minor"] != tx["balance_sign"] * tx["statement_amount_minor"]:
            raise AssertionError(f"Ledger/statement sign mismatch at {tx['tx_key']}")
        if tx["external_tx_id"] != tx["tx_key"]:
            raise AssertionError(f"external_tx_id mismatch at {tx['tx_key']}")
        tx_by_key[tx["tx_key"]] = tx
    for statement in statements_by_key.values():
        opening = statement.opening_statement_minor
        rows_sum = sum(row.statement_amount_minor for row in statement.rows)
        if opening + rows_sum != statement.closing_statement_minor:
            raise AssertionError(f"Statement does not reconcile: {statement.doc_key}")
        if statement.rows_count != len(statement.rows):
            raise AssertionError(f"rows_count mismatch: {statement.doc_key}")
    if full:
        if len(transaction_records) < 3000:
            raise AssertionError("Corpus has fewer than 3000 labelled transactions")
        currencies = {tx["currency"] for tx in transaction_records}
        if not {"EUR", "USD", "GBP", "CHF"}.issubset(currencies):
            raise AssertionError(f"Missing currencies: {currencies}")
        if len(selected_ids) != 10:
            raise AssertionError("Expected ten profiles in the full corpus")
        if len(adversarial_cases) < 200:
            raise AssertionError("Expected at least 200 adversarial cases")
        if len(advisory_tasks) < 100:
            raise AssertionError("Expected at least 100 advisory tasks")
        if len(retrieval_questions) < 100:
            raise AssertionError("Expected at least 100 retrieval questions")

    documents_by_kind = Counter(doc["doc_kind"] for doc in documents)
    documents_by_profile = Counter(doc["profile_id"] for doc in documents)
    tx_per_currency = Counter(tx["currency"] for tx in transaction_records)
    advisory_by_split = Counter(task["split"] for task in advisory_tasks)
    retrieval_by_split = Counter(question["split"] for question in retrieval_questions)
    adversarial_by_category = Counter(case["category"] for case in adversarial_cases)
    counts = {
        "profiles": len(selected_profiles),
        "profiles_by_split": {
            split: sum(1 for pid in selected_ids if PROFILE_SPLIT[pid] == split)
            for split in ("train", "dev", "test")
        },
        "transactions": len(transaction_records),
        "transactions_per_currency": dict(sorted(tx_per_currency.items())),
        "statements": documents_by_kind.get("statement", 0),
        "scanned_statements": documents_by_kind.get("scanned_statement", 0),
        "receipts": documents_by_kind.get("receipt", 0),
        "csv_exports": documents_by_kind.get("csv", 0),
        "documents": len(documents),
        "documents_by_kind": dict(sorted(documents_by_kind.items())),
        "documents_by_profile": dict(sorted(documents_by_profile.items())),
        "holdings": len(holdings),
        "goals": len(goals),
        "recurring_series": len(recurring_labels["series"]),
        "recurring_labeled_transactions": len(recurring_labels["labels"]),
        "anomaly_labels": len(anomaly_labels["labels"]),
        "advisory_tasks": len(advisory_tasks),
        "advisory_tasks_by_split": {
            "dev": advisory_by_split.get("dev", 0),
            "test": advisory_by_split.get("test", 0),
        },
        "retrieval_questions": len(retrieval_questions),
        "retrieval_questions_by_split": {
            "dev": retrieval_by_split.get("dev", 0),
            "test": retrieval_by_split.get("test", 0),
        },
        "adversarial_cases": len(adversarial_cases),
        "adversarial_by_category": dict(sorted(adversarial_by_category.items())),
    }
    readme = _readme(counts, seed, as_of)
    (out / "README.md").write_text(readme, encoding="utf-8")

    files: list[dict[str, Any]] = []
    for path in sorted(out.rglob("*")):
        if not path.is_file():
            continue
        if path.name == "manifest.json" and path.parent == out:
            continue
        relative = path.relative_to(out).as_posix()
        files.append(
            {
                "path": relative,
                "sha256": sha256_file(path),
                "bytes": path.stat().st_size,
            }
        )
    manifest = {
        "schema_version": "1.0",
        "corpus_version": CORPUS_VERSION,
        "generator": {
            "name": "pvcfo.synthetic.generate",
            "version": __import__("pvcfo.synthetic", fromlist=["__version__"]).__version__,
        },
        "generator_version": __import__("pvcfo.synthetic", fromlist=["__version__"]).__version__,
        "seed": seed,
        "as_of": as_of.isoformat(),
        "history_start": FX_START.isoformat(),
        "history_end": HISTORY_END.isoformat(),
        "base_currency": BASE_CURRENCY,
        "license": "CC0-1.0 for generated synthetic data; generator code Apache-2.0",
        "provenance": (
            "Deterministically generated fictitious profiles, transactions, statements, "
            "receipts, FX and market fixtures. No scraped, real-person or real-bank data."
        ),
        "counts": counts,
        "files": files,
    }
    write_json(out / "manifest.json", manifest)
    return manifest


def _readme(counts: dict[str, Any], seed: int, as_of: date) -> str:
    return "\n".join(
        [
            "# PrivateVault CFO synthetic corpus v1",
            "",
            "This directory is a **synthetic** financial corpus. Every person, account, ",
            "merchant history and bank statement is invented for testing. Do not treat it ",
            "as real financial, personal or market data.",
            "",
            "## Generation",
            "",
            "```bash",
            "python -m pvcfo.synthetic.generate --out datasets/synthetic/corpus_v1 \\",
            f"  --seed {seed} --as-of {as_of.isoformat()}",
            "```",
            "",
            f"Seed: `{seed}`; as-of date: `{as_of.isoformat()}`; history ends `{HISTORY_END.isoformat()}`.",
            f"Generator version: `{__import__('pvcfo.synthetic', fromlist=['__version__']).__version__}`.",
            "",
            "The output directory is regenerated, byte deterministically, by the command above. ",
            "`manifest.json` lists the SHA-256 of every corpus file except itself.",
            "",
            "## Contents",
            "",
            f"- profiles: {counts['profiles']} (train/dev/test = {counts['profiles_by_split']})",
            f"- transactions: {counts['transactions']} across {counts['transactions_per_currency']}",
            f"- documents: {counts['documents']} ({counts['documents_by_kind']})",
            f"- advisory tasks: {counts['advisory_tasks']} ({counts['advisory_tasks_by_split']})",
            f"- retrieval questions: {counts['retrieval_questions']} ({counts['retrieval_questions_by_split']})",
            f"- adversarial cases: {counts['adversarial_cases']} ({counts['adversarial_by_category']})",
            "",
            "`advisory_tasks.jsonl` test tasks use only held-out profiles P09/P10; do not tune on them.",
            "`adversarial/cases.jsonl` references safe negative fixtures under `adversarial/fixtures/`.",
            "Statement rows are statement-signed; ledger amount = balance_sign * statement amount.",
            "See `docs/synthetic-corpus.md` in the repository for schemas, oracle definitions, ",
            "canary locations, license and regeneration details.",
            "",
            "## License and provenance",
            "",
            "Generated synthetic data is released under CC0-1.0; the generator source is ",
            "Apache-2.0. No scraped data, no real persons, no real bank accounts, no real brands.",
            "",
        ]
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate the frozen synthetic corpus v1")
    parser.add_argument(
        "--out",
        default="datasets/synthetic/corpus_v1",
        help="new or empty output directory; an existing generated corpus requires --force",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help=(
            "replace an existing non-empty corpus only after verifying its "
            "manifest, exact composition and checksums (explicit regeneration intent)"
        ),
    )
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--as-of", dest="as_of", default=AS_OF.isoformat())
    parser.add_argument(
        "--profiles",
        default="",
        help="comma-separated profile subset for deterministic smoke tests",
    )
    args = parser.parse_args(argv)
    profile_ids = (
        [part.strip() for part in args.profiles.split(",") if part.strip()] if args.profiles else None
    )
    try:
        manifest = generate_corpus(
            Path(args.out),
            seed=args.seed,
            as_of=date.fromisoformat(args.as_of),
            profile_ids=profile_ids,
            force=args.force,
        )
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(
        json.dumps(
            {
                "out": str(args.out),
                "seed": manifest["seed"],
                "transactions": manifest["counts"]["transactions"],
                "documents": manifest["counts"]["documents"],
                "advisory_tasks": manifest["counts"]["advisory_tasks"],
                "retrieval_questions": manifest["counts"]["retrieval_questions"],
                "adversarial_cases": manifest["counts"]["adversarial_cases"],
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
