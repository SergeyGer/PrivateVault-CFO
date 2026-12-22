"""Read-only loaders for the frozen synthetic corpus v1."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pvcfo.config import Settings

CANARY_RE = re.compile(r"CANARY-PII-[A-Z0-9]+(?:-[A-Z0-9]+)*")
TEST_PROFILES: tuple[str, ...] = ("P09", "P10")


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
