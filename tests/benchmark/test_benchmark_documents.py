"""Faithful document/chunk seeding tests for benchmark workspaces."""

from __future__ import annotations

from sqlalchemy import select

from pvcfo.benchmark.corpus import seed_profile_documents
from pvcfo.db.models import Document, DocumentChunk
from pvcfo.db.session import ensure_default_workspace
from pvcfo.ingestion.common import sha256_bytes


def test_seed_profile_documents_uses_real_sha_masking_and_chunks(settings, db_session, tmp_path):
    workspace = ensure_default_workspace(db_session, settings)
    db_session.commit()
    payload = b"%PDF-1.4 synthetic statement bytes"
    path = tmp_path / "statement.pdf"
    path.write_bytes(payload)
    digest = sha256_bytes(payload)

    class FakeCorpus:
        root = tmp_path

        @staticmethod
        def profile_documents(profile_id):
            return [
                {
                    "doc_key": "doc-P09-test",
                    "filename": "statement.pdf",
                    "sha256": digest,
                    "doc_kind": "statement",
                    "period": {"start": "2025-12-01", "end": "2025-12-31"},
                    "template": "nord_bank",
                },
                {
                    "doc_key": "doc-P09-wrong-sha",
                    "filename": "statement.pdf",
                    "sha256": "0" * 64,
                    "doc_kind": "statement",
                },
            ]

    def extractor(settings_obj, file_path, doc_kind):
        assert file_path == path
        return [
            (
                1,
                "Kontoauszug\nZeitraum: 01.12.2025 - 31.12.2025\n"
                "Wohnbau AG\nIBAN DE89 3704 0044 0532 0130 00",
                "text",
            )
        ]

    stats = seed_profile_documents(
        db_session,
        settings,
        workspace,
        "P09",
        corpus=FakeCorpus(),
        extractor=extractor,
    )
    assert stats["documents_seeded"] == 1
    assert stats["documents_skipped"] == 1
    assert stats["chunks_seeded"] >= 1
    assert stats["by_kind"] == {"statement": 1}
    assert any(item["reason"] == "sha256_mismatch" for item in stats["extraction_failures"])
    db_session.flush()

    document = db_session.scalar(select(Document).where(Document.sha256 == digest))
    assert document is not None
    assert document.workspace_id == workspace.id
    assert document.extracted_text is None
    assert "DE89 3704 0044 0532 0130 00" not in (document.extracted_text_masked or "")
    assert "Wohnbau AG" in (document.extracted_text_masked or "")
    chunks = list(
        db_session.scalars(select(DocumentChunk).where(DocumentChunk.document_id == document.id))
    )
    assert chunks
    assert all("DE89 3704 0044 0532 0130 00" not in chunk.text_masked for chunk in chunks)
    assert all(chunk.content_hash == sha256_bytes(chunk.text_masked.encode()) for chunk in chunks)

    second = seed_profile_documents(
        db_session,
        settings,
        workspace,
        "P09",
        corpus=FakeCorpus(),
        extractor=extractor,
    )
    assert second["documents_seeded"] == 0


def test_seed_profile_documents_never_fabricates_text_on_extraction_failure(
    settings, db_session, tmp_path
):
    workspace = ensure_default_workspace(db_session, settings)
    db_session.commit()
    path = tmp_path / "broken.pdf"
    path.write_bytes(b"%PDF-1.4 broken")
    digest = sha256_bytes(path.read_bytes())

    class FakeCorpus:
        root = tmp_path

        @staticmethod
        def profile_documents(profile_id):
            return [
                {
                    "doc_key": "doc-P09-broken",
                    "filename": "broken.pdf",
                    "sha256": digest,
                    "doc_kind": "statement",
                }
            ]

    def failing_extractor(settings_obj, file_path, doc_kind):
        raise ValueError("extraction failed")

    stats = seed_profile_documents(
        db_session,
        settings,
        workspace,
        "P09",
        corpus=FakeCorpus(),
        extractor=failing_extractor,
    )
    assert stats["documents_seeded"] == 0
    assert stats["chunks_seeded"] == 0
    assert stats["extraction_failures"][0]["reason"].startswith("extract:")
    assert db_session.scalar(select(Document).where(Document.sha256 == digest)) is None


def test_profile_settings_preserve_selected_embedding_provider(tmp_path):
    from pvcfo.benchmark.harness import _profile_settings
    from pvcfo.config import get_settings

    base = get_settings().model_copy(
        update={
            "embedding_provider": "ollama",
            "embedding_model": "bge-m3",
            "embedding_dim": 1024,
        }
    )
    profile_settings = _profile_settings(
        base, tmp_path, "P09", "pvcfo_chunks_bge_v1", {"risk_profile": "balanced"}
    )
    assert profile_settings.embedding_provider == "ollama"
    assert profile_settings.embedding_model == "bge-m3"
    assert profile_settings.embedding_dim == 1024
    assert profile_settings.qdrant_collection == "pvcfo_chunks_bge_v1"
