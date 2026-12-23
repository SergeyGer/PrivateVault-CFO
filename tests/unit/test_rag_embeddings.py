"""Unit tests for deterministic local embeddings and index masking."""

from __future__ import annotations

import numpy as np
import pytest

from pvcfo.config import get_settings
from pvcfo.rag.embeddings import (
    FastEmbedEmbedder,
    HashingEmbedder,
    OllamaEmbedder,
    embedding_info,
    get_embedder,
    local_mask_text,
    mask_text_for_index,
)
from pvcfo.rag.errors import RagConfigError, RagUnavailableError

RAW_IBAN = "DE89 3704 0044 0532 0130 00"
RAW_IBAN_COMPACT = "DE89370400440532013000"
RAW_EMAIL = "max.mustermann@example.com"
RAW_CARD = "4111 1111 1111 1111"


def _settings(**updates):
    base = get_settings()
    defaults = {
        "embedding_provider": "hashing",
        "embedding_dim": 384,
        "masking_salt": "unit-test-salt",
        "local_llm_provider": "none",
    }
    defaults.update(updates)
    return base.model_copy(update=defaults)


def test_hashing_embedder_is_deterministic_normalised_and_case_insensitive():
    first = HashingEmbedder(dim=384)
    second = HashingEmbedder(dim=384)
    text = "Rheinmarkt Lastschrift groceries 2026-01-05"
    vector = first.embed(text)
    assert vector.shape == (384,)
    assert vector.dtype == np.float32
    assert np.isclose(np.linalg.norm(vector), 1.0, atol=1e-5)
    assert np.allclose(vector, first.embed(text))
    assert np.allclose(vector, second.embed(text))
    assert np.allclose(vector, first.embed(text.lower()))
    assert first.provider == "hashing"
    assert first.dim == 384
    assert first.model
    batch = first.embed_batch([text, "Autokredit monatliche Rate"])
    assert batch.shape == (2, 384)
    assert np.allclose(batch[0], vector)


def test_hashing_embedder_empty_batch_and_custom_dimension():
    embedder = HashingEmbedder(dim=64)
    assert embedder.embed("").shape == (64,)
    assert np.allclose(embedder.embed(""), np.zeros(64))
    empty = embedder.embed_batch([])
    assert empty.shape == (0, 64)
    with pytest.raises(RagConfigError):
        HashingEmbedder(dim=0)


def test_hashing_embedder_similarity_sanity():
    embedder = HashingEmbedder(dim=384)
    query = embedder.embed("Rheinmarkt groceries supermarket")
    related = embedder.embed("Wochenmarkt groceries supermarket Rheinmarkt")
    unrelated = embedder.embed("Autokredit monthly car loan instalment")
    assert float(query @ related) > float(query @ unrelated)
    assert float(query @ query) > 0.99


def test_get_embedder_defaults_to_hashing_and_reports_info():
    settings = _settings()
    embedder = get_embedder(settings)
    assert isinstance(embedder, HashingEmbedder)
    assert embedder.provider == "hashing"
    assert embedder.dim == settings.embedding_dim
    info = embedding_info(embedder)
    assert info == {"provider": "hashing", "dim": 384, "model": embedder.model}
    # Hashing never touches the network.
    assert isinstance(embedder.embed("offline"), np.ndarray)


def test_get_embedder_invalid_provider_raises_typed_error():
    settings = _settings(embedding_provider="not-a-provider")
    with pytest.raises(RagConfigError):
        get_embedder(settings)


def test_fastembed_without_dependency_is_a_typed_config_error():
    try:
        import fastembed  # noqa: F401
    except Exception:
        with pytest.raises(RagConfigError):
            FastEmbedEmbedder(model_name="BAAI/bge-small-en-v1.5", dim=384)
        with pytest.raises(RagConfigError):
            get_embedder(_settings(embedding_provider="fastembed"))
    else:  # pragma: no cover - optional dependency may be installed
        pytest.skip("fastembed is installed; optional live model loading is covered manually")


def test_ollama_embedder_posts_to_local_endpoint_and_normalises(monkeypatch):
    calls = []

    class Response:
        status_code = 200

        def json(self):
            return {"embedding": [3.0, 4.0, 0.0, 0.0]}

    def fake_post(url, json=None, timeout=None):
        calls.append({"url": url, "json": json, "timeout": timeout})
        return Response()

    monkeypatch.setattr("pvcfo.rag.embeddings.httpx.post", fake_post)
    embedder = OllamaEmbedder(
        base_url="http://127.0.0.1:11434/", model="nomic-embed-text", dim=4, timeout=7.5
    )
    vector = embedder.embed("hello")
    assert embedder.provider == "ollama"
    assert embedder.model == "nomic-embed-text"
    assert np.allclose(vector, np.array([0.6, 0.8, 0.0, 0.0], dtype=np.float32))
    assert calls[0]["url"] == "http://127.0.0.1:11434/api/embeddings"
    assert calls[0]["json"] == {"model": "nomic-embed-text", "prompt": "hello"}
    assert calls[0]["timeout"] == 7.5


def test_ollama_embedder_dimension_mismatch_and_unavailable(monkeypatch):
    class Response:
        status_code = 200

        def json(self):
            return {"embedding": [1.0, 2.0, 3.0]}

    monkeypatch.setattr("pvcfo.rag.embeddings.httpx.post", lambda *a, **k: Response())
    embedder = OllamaEmbedder(base_url="http://localhost:11434", model="m", dim=4)
    with pytest.raises(RagConfigError):
        embedder.embed("x")

    def boom(*args, **kwargs):
        raise OSError("connection refused")

    monkeypatch.setattr("pvcfo.rag.embeddings.httpx.post", boom)
    with pytest.raises(RagUnavailableError):
        embedder.embed("x")


def test_mask_text_removes_raw_identifier_pii():
    settings = _settings()
    text = (
        f"Zahlung an {RAW_EMAIL} IBAN {RAW_IBAN} Karte {RAW_CARD} "
        "Referenz 2026-01-05"
    )
    masked = mask_text_for_index(text, settings=settings)
    assert RAW_EMAIL not in masked
    assert RAW_IBAN not in masked
    assert RAW_IBAN_COMPACT not in masked
    assert RAW_CARD not in masked
    assert "4111111111111111" not in masked
    assert "Zahlung an" in masked
    assert "Referenz 2026-01-05" in masked
    # Tokens are deterministic for the same deployment salt.
    assert masked == mask_text_for_index(text, settings=settings)


def test_mask_text_preserves_ordinary_merchant_text():
    settings = _settings()
    text = "Rheinmarkt Lastschrift groceries 2026-01-05 EUR"
    assert mask_text_for_index(text, settings=settings) == text


def test_local_fallback_scrubber_is_deterministic_and_idempotent():
    text = f"mail {RAW_EMAIL} iban {RAW_IBAN} card {RAW_CARD}"
    first = local_mask_text(text, salt="unit-test-salt")
    second = local_mask_text(text, salt="unit-test-salt")
    assert first == second
    assert first != local_mask_text(text, salt="different-salt")
    for raw in (RAW_EMAIL, RAW_IBAN, RAW_CARD, "4111111111111111"):
        assert raw not in first
    assert first.startswith("mail [EMAIL_")
    assert "[IBAN_" in first
    assert "[CARD_" in first
    assert local_mask_text(first, salt="unit-test-salt") == first


def test_mask_text_uses_library_when_available(monkeypatch):
    class Result:
        masked_text = "LIBRARY_MASKED"

    calls = {}

    import pvcfo.masking as masking_pkg

    module = type("FakeMasking", (), {"mask_text": staticmethod(lambda text, salt: calls.setdefault("args", (text, salt)) and Result())})
    monkeypatch.setattr(masking_pkg, "masking", module, raising=False)
    import sys

    monkeypatch.setitem(sys.modules, "pvcfo.masking.masking", module)
    settings = _settings(masking_salt="salt-123")
    assert mask_text_for_index("some raw text", settings=settings) == "LIBRARY_MASKED"
    assert calls["args"] == ("some raw text", "salt-123")


def test_ollama_embedder_batch_uses_api_embed_and_normalises(monkeypatch):
    calls = []

    class Response:
        status_code = 200

        def json(self):
            return {"embeddings": [[3.0, 4.0, 0.0, 0.0], [0.0, 0.0, 0.0, 5.0]]}

    def fake_post(url, json=None, timeout=None):
        calls.append({"url": url, "json": json, "timeout": timeout})
        return Response()

    monkeypatch.setattr("pvcfo.rag.embeddings.httpx.post", fake_post)
    embedder = OllamaEmbedder(base_url="http://127.0.0.1:11434", model="bge-m3", dim=4)
    batch = embedder.embed_batch(["hello", "world"])
    assert batch.shape == (2, 4)
    assert np.allclose(batch[0], np.array([0.6, 0.8, 0.0, 0.0], dtype=np.float32))
    assert np.allclose(batch[1], np.array([0.0, 0.0, 0.0, 1.0], dtype=np.float32))
    assert calls[0]["url"] == "http://127.0.0.1:11434/api/embed"
    assert calls[0]["json"] == {"model": "bge-m3", "input": ["hello", "world"]}


def test_ollama_embedder_batch_falls_back_to_legacy_endpoint(monkeypatch):
    calls = []

    class Response:
        def __init__(self, status_code, body):
            self.status_code = status_code
            self._body = body

        def json(self):
            return self._body

    def fake_post(url, json=None, timeout=None):
        calls.append(url)
        if url.endswith("/api/embed"):
            return Response(404, {"error": "not found"})
        return Response(200, {"embedding": [3.0, 4.0, 0.0, 0.0]})

    monkeypatch.setattr("pvcfo.rag.embeddings.httpx.post", fake_post)
    embedder = OllamaEmbedder(base_url="http://localhost:11434", model="m", dim=4)
    batch = embedder.embed_batch(["a", "b"])
    assert batch.shape == (2, 4)
    assert calls == [
        "http://localhost:11434/api/embed",
        "http://localhost:11434/api/embeddings",
        "http://localhost:11434/api/embeddings",
    ]


def test_ollama_embedder_batch_dimension_mismatch_is_typed(monkeypatch):
    class Response:
        status_code = 200

        def json(self):
            return {"embeddings": [[1.0, 2.0, 3.0]]}

    monkeypatch.setattr("pvcfo.rag.embeddings.httpx.post", lambda *a, **k: Response())
    embedder = OllamaEmbedder(base_url="http://localhost:11434", model="m", dim=4)
    with pytest.raises(RagConfigError):
        embedder.embed_batch(["x"])


def test_ollama_embedder_sends_optional_request_options(monkeypatch):
    calls = []

    class Response:
        status_code = 200

        def json(self):
            return {"embeddings": [[3.0, 4.0, 0.0, 0.0]]}

    def fake_post(url, json=None, timeout=None):
        calls.append({"url": url, "json": json})
        return Response()

    monkeypatch.setattr("pvcfo.rag.embeddings.httpx.post", fake_post)
    embedder = OllamaEmbedder(
        base_url="http://127.0.0.1:11434",
        model="bge-m3",
        dim=4,
        options={"num_thread": 2, "num_ctx": 1024, "num_batch": 384},
    )
    assert embedder.embed_batch(["hello"]).shape == (1, 4)
    assert calls[0]["json"]["options"] == {
        "num_thread": 2,
        "num_ctx": 1024,
        "num_batch": 384,
    }
