"""Determinism smoke test for the synthetic corpus generator."""

from __future__ import annotations

import hashlib
from pathlib import Path

from pvcfo.synthetic.generate import generate_corpus


def _tree_hashes(root: Path) -> dict[str, str]:
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def test_small_subset_generation_is_byte_deterministic(tmp_path: Path) -> None:
    first = tmp_path / "first"
    second = tmp_path / "second"
    generate_corpus(first, seed=20261212, profile_ids=["P09"])
    generate_corpus(second, seed=20261212, profile_ids=["P09"])
    first_hashes = _tree_hashes(first)
    second_hashes = _tree_hashes(second)
    assert first_hashes == second_hashes
    assert "manifest.json" in first_hashes
    assert "transactions.jsonl" in first_hashes
    # The subset is a held-out test profile, so held-out artifacts are generated
    # while train-only data is not.
    assert (first / "advisory_tasks.jsonl").read_text("utf-8").count("\n") == 60
    assert (first / "retrieval_questions.jsonl").read_text("utf-8").count("\n") == 60
    assert (first / "splits.json").is_file()
    assert "P09" in (first / "profiles.json").read_text("utf-8")
    assert "P01" not in _read_profile_ids(first / "profiles.json")


def _read_profile_ids(path: Path) -> set[str]:
    import json

    data = json.loads(path.read_text("utf-8"))
    return {item["profile_id"] for item in data["profiles"]}
