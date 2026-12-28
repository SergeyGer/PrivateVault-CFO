"""Safety regressions for the synthetic corpus generator output handling.

Acceptance for the v1.0.1 P0 data-loss fix: every negative target/corpus case
must leave the original files (and their hashes) unchanged, successful runs are
deterministic, and an explicit force-regeneration must verify generator
ownership via manifest, exact composition and checksums before swapping.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

import pvcfo.synthetic.generate as synthetic_generate
from pvcfo.synthetic.generate import (
    CorpusOutputError,
    _check_target_safety,
    generate_corpus,
)

SEED = 20261212
PROFILE = "P09"


def _hashes(root: Path) -> dict[str, str]:
    if not root.exists():
        return {}
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file() and not path.is_symlink()
    }


def _entries(root: Path) -> list[str]:
    return sorted(path.name for path in root.iterdir())


def test_unknown_profile_is_rejected_before_touching_a_foreign_target(tmp_path: Path) -> None:
    target = tmp_path / "foreign"
    target.mkdir()
    marker = target / "keep.txt"
    marker.write_text("foreign data", encoding="utf-8")
    before = _hashes(target)

    with pytest.raises(ValueError, match="Unknown profile"):
        generate_corpus(target, seed=SEED, profile_ids=["P99"])

    assert _hashes(target) == before
    assert marker.read_text(encoding="utf-8") == "foreign data"


def test_foreign_non_empty_directory_is_never_touched(tmp_path: Path) -> None:
    target = tmp_path / "foreign"
    target.mkdir()
    (target / "keep.txt").write_text("foreign data", encoding="utf-8")
    before = _hashes(target)

    with pytest.raises(CorpusOutputError, match="not empty"):
        generate_corpus(target, seed=SEED, profile_ids=[PROFILE])
    with pytest.raises(CorpusOutputError, match="manifest"):
        generate_corpus(target, seed=SEED, profile_ids=[PROFILE], force=True)

    assert _hashes(target) == before
    assert _entries(tmp_path) == ["foreign"]


def test_new_and_empty_targets_are_allowed(tmp_path: Path) -> None:
    fresh = tmp_path / "fresh"
    manifest = generate_corpus(fresh, seed=SEED, profile_ids=[PROFILE])
    assert manifest["counts"]["profiles"] == 1
    assert (fresh / "manifest.json").is_file()
    assert json.loads((fresh / "profiles.json").read_text("utf-8"))["profiles"][0]["profile_id"] == PROFILE

    empty = tmp_path / "empty"
    empty.mkdir()
    generate_corpus(empty, seed=SEED, profile_ids=[PROFILE])
    assert (empty / "manifest.json").is_file()


def test_force_regeneration_requires_a_verified_generator_corpus(tmp_path: Path) -> None:
    target = tmp_path / "corpus"
    generate_corpus(target, seed=SEED, profile_ids=[PROFILE])
    first = _hashes(target)

    generate_corpus(target, seed=SEED, profile_ids=[PROFILE], force=True)
    assert _hashes(target) == first
    assert _entries(tmp_path) == ["corpus"]


def test_modified_corpus_is_rejected_and_left_unchanged(tmp_path: Path) -> None:
    target = tmp_path / "corpus"
    generate_corpus(target, seed=SEED, profile_ids=[PROFILE])
    readme = target / "README.md"
    original = bytearray(readme.read_bytes())
    original[0] ^= 0x01
    readme.write_bytes(bytes(original))  # same size, changed checksum
    before = _hashes(target)

    with pytest.raises(CorpusOutputError, match="checksum mismatch"):
        generate_corpus(target, seed=SEED, profile_ids=[PROFILE], force=True)

    assert _hashes(target) == before
    assert _entries(tmp_path) == ["corpus"]


def test_extra_file_or_directory_in_corpus_is_rejected(tmp_path: Path) -> None:
    target = tmp_path / "corpus"
    generate_corpus(target, seed=SEED, profile_ids=[PROFILE])
    (target / "intruder.txt").write_text("do not delete", encoding="utf-8")
    (target / "intruder-dir").mkdir()
    (target / "intruder-dir" / "keep.txt").write_text("do not delete", encoding="utf-8")
    before = _hashes(target)

    with pytest.raises(CorpusOutputError, match="composition"):
        generate_corpus(target, seed=SEED, profile_ids=[PROFILE], force=True)

    assert _hashes(target) == before
    assert (target / "intruder.txt").read_text("utf-8") == "do not delete"


def test_symlink_target_to_foreign_directory_is_rejected(tmp_path: Path) -> None:
    foreign = tmp_path / "foreign"
    foreign.mkdir()
    (foreign / "keep.txt").write_text("foreign data", encoding="utf-8")
    target = tmp_path / "link"
    target.symlink_to(foreign, target_is_directory=True)
    before = _hashes(foreign)

    with pytest.raises(CorpusOutputError, match="symlink"):
        generate_corpus(target, seed=SEED, profile_ids=[PROFILE], force=True)

    assert _hashes(foreign) == before
    assert target.is_symlink()
    assert (foreign / "keep.txt").read_text("utf-8") == "foreign data"


def test_symlink_inside_existing_corpus_is_rejected(tmp_path: Path) -> None:
    target = tmp_path / "corpus"
    generate_corpus(target, seed=SEED, profile_ids=[PROFILE])
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("outside data", encoding="utf-8")
    (target / "linked-outside").symlink_to(outside, target_is_directory=True)
    before = _hashes(target)

    with pytest.raises(CorpusOutputError, match="Symlink inside existing corpus"):
        generate_corpus(target, seed=SEED, profile_ids=[PROFILE], force=True)

    assert _hashes(target) == before
    assert (outside / "keep.txt").read_text("utf-8") == "outside data"


def test_mid_write_failure_preserves_existing_corpus(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "corpus"
    generate_corpus(target, seed=SEED, profile_ids=[PROFILE])
    before = _hashes(target)

    def fail_after_some_writes(*args: object, **kwargs: object) -> None:
        raise RuntimeError("injected mid-generation failure")

    monkeypatch.setattr(synthetic_generate, "write_statement_pdf", fail_after_some_writes)
    with pytest.raises(RuntimeError, match="injected mid-generation failure"):
        generate_corpus(target, seed=SEED, profile_ids=[PROFILE], force=True)

    assert _hashes(target) == before
    assert _entries(tmp_path) == ["corpus"]


def test_mid_write_failure_on_new_target_leaves_no_partial_corpus(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "new-corpus"

    def fail_after_some_writes(*args: object, **kwargs: object) -> None:
        raise RuntimeError("injected mid-generation failure")

    monkeypatch.setattr(synthetic_generate, "write_statement_pdf", fail_after_some_writes)
    with pytest.raises(RuntimeError, match="injected mid-generation failure"):
        generate_corpus(target, seed=SEED, profile_ids=[PROFILE])

    assert not target.exists()
    assert _entries(tmp_path) == []


def test_dangerous_targets_are_rejected_without_writing(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    for target in (Path("/"), Path.home(), Path.cwd(), repo_root, repo_root / ".git"):
        with pytest.raises(CorpusOutputError, match="unsafe"):
            _check_target_safety(target)

    existing_file = tmp_path / "file.txt"
    existing_file.write_text("not a directory", encoding="utf-8")
    with pytest.raises(CorpusOutputError, match="not a directory"):
        generate_corpus(existing_file, seed=SEED, profile_ids=[PROFILE])
    assert existing_file.read_text("utf-8") == "not a directory"
    assert _entries(tmp_path) == ["file.txt"]


def test_symlink_in_target_parent_is_rejected(tmp_path: Path) -> None:
    real = tmp_path / "real"
    real.mkdir()
    linked = tmp_path / "linked"
    linked.symlink_to(real, target_is_directory=True)
    target = linked / "corpus"

    with pytest.raises(CorpusOutputError, match="symlink"):
        generate_corpus(target, seed=SEED, profile_ids=[PROFILE], force=True)

    assert _entries(real) == []
    assert linked.is_symlink()


def test_profile_scope_mismatch_is_rejected(tmp_path: Path) -> None:
    target = tmp_path / "corpus"
    generate_corpus(target, seed=SEED, profile_ids=[PROFILE])
    before = _hashes(target)

    with pytest.raises(CorpusOutputError, match="profile scope"):
        generate_corpus(
            target,
            seed=SEED,
            profile_ids=[PROFILE, "P10"],
            force=True,
        )

    assert _hashes(target) == before
