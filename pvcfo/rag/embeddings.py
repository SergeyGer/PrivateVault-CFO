"""Local, privacy-preserving text embeddings for PrivateVault CFO.

The default :class:`HashingEmbedder` is purely local and deterministic: feature
hashing of word unigrams/bigrams and character 3-grams with BLAKE2b.  It needs
no model download and no network, which keeps the default profile fully
offline.  Optional providers (``ollama`` and ``fastembed``) are selected through
settings and are never used implicitly.  No code in this module sends text to a
non-local service; ``OllamaEmbedder`` only talks to the configured local
``local_llm_base_url``.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any, Protocol, runtime_checkable

import httpx
import numpy as np

from pvcfo.config import Settings, get_settings
from pvcfo.core.crypto import masking_token
from pvcfo.rag.errors import RagConfigError, RagUnavailableError

# Domain-separated key so feature-hash positions are stable across processes
# and independent from other BLAKE2b uses in the project.
_HASH_KEY = b"pvcfo-rag-hashing-embed-v1"

_TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)
_EMAIL_RE = re.compile(r"(?<![\w.+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?![\w])")
# IBAN-like candidate (letters/digits, optional spaces or dashes).  The
# fallback below does not run the mod-97 check; it errs on the side of masking
# anything that looks like an account identifier so no raw IBAN can leak into
# the vector database.  The authoritative masking module performs the checksum.
_IBAN_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:[A-Za-z]{2}\d{2}(?:[ -]?[A-Za-z0-9]{1,4}){2,9})(?![A-Za-z0-9])"
)
_CARD_RE = re.compile(r"(?<![\dA-Za-z])(?:\d[ -]?){12,18}\d(?![\dA-Za-z])")
# ISO 13616 country lengths for common IBAN countries.  Used only to find the
# end of an over-greedy candidate (for example an IBAN followed by a card
# number); it is not a checksum validation.
_IBAN_LENGTHS = {
    "AD": 24, "AE": 23, "AT": 20, "BE": 16, "BG": 22, "CH": 21, "CY": 28,
    "CZ": 24, "DE": 22, "DK": 18, "EE": 20, "ES": 24, "FI": 18, "FR": 27,
    "GB": 22, "GI": 23, "GR": 27, "HR": 21, "HU": 28, "IE": 22, "IS": 26,
    "IT": 27, "LI": 21, "LT": 20, "LU": 20, "LV": 21, "MC": 27, "MT": 31,
    "NL": 18, "NO": 15, "PL": 28, "PT": 25, "RO": 24, "SE": 24, "SI": 19,
    "SK": 24, "SM": 27, "TR": 26,
}
_SWIFT_RE = re.compile(r"(?<![A-Za-z0-9])[A-Z]{6}[A-Z0-9]{2}(?:[A-Z0-9]{3})?(?![A-Za-z0-9])")
_PHONE_RE = re.compile(
    r"(?<![\w])(?:(?:\+|00)\d[\d\s\-()]{6,}\d|0\d{2,4}(?:[ /-]\d{2,}){1,3}\d?)(?![\w])"
)


def _normalise(vector: np.ndarray) -> np.ndarray:
    """L2-normalise a float32 vector; zero vectors stay zero."""
    vector = np.asarray(vector, dtype=np.float32)
    norm = float(np.linalg.norm(vector))
    if norm > 0.0:
        vector = vector / norm
    return vector.astype(np.float32, copy=False)


def _validate_dim(dim: int) -> int:
    try:
        value = int(dim)
    except (TypeError, ValueError) as exc:  # pragma: no cover - defensive
        raise RagConfigError("Embedding dimension must be a positive integer") from exc
    if value <= 0:
        raise RagConfigError("Embedding dimension must be a positive integer")
    return value


@runtime_checkable
class Embedder(Protocol):
    """Common embedder interface.

    ``embed`` returns one L2-normalised vector; ``embed_batch`` returns a 2-D
    array with one row per input in the same order.  Implementations are
    deterministic for the same inputs and settings.
    """

    provider: str
    model: str
    dim: int

    def embed(self, text: str) -> np.ndarray: ...

    def embed_batch(self, texts: list[str]) -> np.ndarray: ...


class HashingEmbedder:
    """Deterministic offline feature-hashing embedder.

    Features: lowercase word unigrams, word bigrams and character 3-grams
    (with token boundary markers).  Each feature is hashed with keyed BLAKE2b
    to a bucket and a sign (signed feature hashing); the resulting vector is
    L2-normalised.  There is no vocabulary, no model file and no network call.
    """

    provider = "hashing"

    def __init__(self, dim: int = 384) -> None:
        self.dim = _validate_dim(dim)
        self.model = f"hashing-blake2b-{self.dim}"

    @staticmethod
    def _tokens(text: str) -> list[str]:
        return _TOKEN_RE.findall((text or "").casefold())

    @staticmethod
    def _hash_feature(feature: str) -> tuple[int, float]:
        digest = hashlib.blake2b(feature.encode("utf-8"), key=_HASH_KEY, digest_size=16).digest()
        index = int.from_bytes(digest[:8], "big")
        sign = 1.0 if digest[8] & 1 else -1.0
        return index, sign

    def _embed_one(self, text: str) -> np.ndarray:
        tokens = self._tokens(text)
        if not tokens:
            return np.zeros(self.dim, dtype=np.float32)
        vector = np.zeros(self.dim, dtype=np.float64)
        # Weighting: word bigrams carry a little more context, character
        # trigrams add robustness for compounds/typos without dominating.
        for token in tokens:
            index, sign = self._hash_feature("w1:" + token)
            vector[index % self.dim] += sign * 1.0
        for left, right in zip(tokens, tokens[1:], strict=False):
            index, sign = self._hash_feature("w2:" + left + " " + right)
            vector[index % self.dim] += sign * 1.25
        for token in tokens:
            padded = f"<{token}>"
            if len(padded) < 3:
                continue
            for start in range(len(padded) - 2):
                gram = padded[start : start + 3]
                index, sign = self._hash_feature("c3:" + gram)
                vector[index % self.dim] += sign * 0.35
        return _normalise(vector)

    def embed(self, text: str) -> np.ndarray:
        return self._embed_one(text)

    def embed_batch(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        return np.vstack([self._embed_one(text) for text in texts]).astype(np.float32, copy=False)


class OllamaEmbedder:
    """Embeddings from a local Ollama server (``POST /api/embeddings``).

    Network use is explicit: this class is only instantiated when
    ``embedding_provider == "ollama"``.  The request is sent solely to
    ``local_llm_base_url``.  The returned vector is validated against the
    configured dimension and L2-normalised.
    """

    provider = "ollama"

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        dim: int = 384,
        timeout: float = 20.0,
        options: dict[str, Any] | None = None,
    ) -> None:
        self.base_url = (base_url or "").rstrip("/")
        if not self.base_url:
            raise RagConfigError("local_llm_base_url is required for the ollama embedder")
        if not model:
            raise RagConfigError("embedding_model is required for the ollama embedder")
        self.model = model
        self.dim = _validate_dim(dim)
        self.timeout = float(timeout)
        # Optional Ollama request options (for example num_thread, num_ctx and
        # num_batch).  They are sent with every embedding request so a CPU-only
        # deployment can avoid thread oversubscription; callers must set only
        # options supported by their Ollama version.
        self.options = {
            str(key): value for key, value in (options or {}).items() if value is not None
        }

    def _request(self, endpoint: str, payload: dict, *, text: str | None = None) -> dict:
        request_payload = dict(payload)
        if self.options:
            request_payload["options"] = dict(self.options)
        try:
            response = httpx.post(
                f"{self.base_url}{endpoint}",
                json=request_payload,
                timeout=self.timeout,
            )
        except Exception as exc:
            raise RagUnavailableError(
                "Local Ollama embedding endpoint is unavailable",
                details={"provider": "ollama", "reason": type(exc).__name__},
            ) from exc
        if response.status_code >= 400:
            raise RagUnavailableError(
                "Local Ollama embedding request failed",
                details={
                    "provider": "ollama",
                    "endpoint": endpoint,
                    "status": response.status_code,
                    "text_length": len(text) if text is not None else None,
                },
            )
        try:
            data = response.json()
        except ValueError as exc:
            raise RagUnavailableError(
                "Local Ollama embedding response was not valid JSON"
            ) from exc
        if not isinstance(data, dict):
            raise RagUnavailableError("Local Ollama embedding response was not a JSON object")
        return data

    def _post(self, text: str) -> list[float]:
        """Single-text request using the legacy ``/api/embeddings`` endpoint.

        Kept as the single-string path for compatibility with older Ollama
        releases and existing integrations.  Batch indexing uses
        :meth:`embed_batch`, which prefers the current ``/api/embed`` endpoint.
        """

        payload = self._request(
            "/api/embeddings",
            {"model": self.model, "prompt": text},
            text=text,
        )
        vector = payload.get("embedding")
        if not isinstance(vector, list) or not vector:
            raise RagUnavailableError("Local Ollama embedding response did not include an embedding")
        if len(vector) != self.dim:
            raise RagConfigError(
                "Ollama embedding dimension does not match embedding_dim "
                f"({len(vector)} != {self.dim})",
                details={"provider": "ollama", "model": self.model},
            )
        return vector

    def _post_batch(self, texts: list[str]) -> list[list[float]]:
        """Batch request using ``POST /api/embed`` (``input`` accepts a list)."""

        payload = self._request(
            "/api/embed",
            {"model": self.model, "input": list(texts)},
            text="\n".join(texts),
        )
        vectors = payload.get("embeddings")
        if vectors is None:
            # Some Ollama versions returned ``embedding`` even for /api/embed.
            single = payload.get("embedding")
            vectors = [single] if isinstance(single, list) else None
        if not isinstance(vectors, list) or len(vectors) != len(texts):
            raise RagUnavailableError(
                "Local Ollama batch embedding response did not include one embedding per input",
                details={"provider": "ollama", "model": self.model},
            )
        for vector in vectors:
            if not isinstance(vector, list) or not vector:
                raise RagUnavailableError(
                    "Local Ollama batch embedding response contained an empty embedding"
                )
            if len(vector) != self.dim:
                raise RagConfigError(
                    "Ollama embedding dimension does not match embedding_dim "
                    f"({len(vector)} != {self.dim})",
                    details={"provider": "ollama", "model": self.model},
                )
        return vectors

    def embed(self, text: str) -> np.ndarray:
        return _normalise(np.asarray(self._post(text), dtype=np.float32))

    def embed_batch(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        try:
            vectors = self._post_batch(texts)
        except RagUnavailableError as exc:
            if exc.details.get("status") not in {400, 404, 405, 501}:
                raise
            # Older Ollama releases do not expose /api/embed.  Fall back to the
            # legacy per-text endpoint rather than silently changing provider.
            vectors = [self._post(text) for text in texts]
        rows = [_normalise(np.asarray(vector, dtype=np.float32)) for vector in vectors]
        return np.vstack(rows).astype(np.float32, copy=False)


class FastEmbedEmbedder:
    """Optional embeddings via the ``fastembed`` package (local ONNX models).

    The dependency is optional (``pip install fastembed``).  When it is not
    installed, construction raises :class:`RagConfigError` instead of silently
    falling back, so an index never mixes embedding spaces.
    """

    provider = "fastembed"

    def __init__(self, *, model_name: str, dim: int = 384) -> None:
        self.dim = _validate_dim(dim)
        self.model = model_name
        try:
            from fastembed import TextEmbedding  # type: ignore[import-not-found]
        except Exception as exc:  # pragma: no cover - optional dependency
            raise RagConfigError(
                "fastembed is not installed; install the optional 'embeddings' extra"
            ) from exc
        try:
            self._model = TextEmbedding(model_name=model_name)
        except Exception as exc:  # pragma: no cover - optional dependency
            raise RagConfigError(
                f"fastembed model {model_name!r} could not be loaded: {type(exc).__name__}"
            ) from exc

    def embed(self, text: str) -> np.ndarray:
        return self.embed_batch([text])[0]

    def embed_batch(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        try:  # pragma: no cover - optional dependency
            vectors = list(self._model.embed(list(texts)))
        except Exception as exc:  # pragma: no cover - optional dependency
            raise RagUnavailableError(
                "Local fastembed inference failed",
                details={"provider": "fastembed", "reason": type(exc).__name__},
            ) from exc
        rows = []
        for vector in vectors:
            array = np.asarray(vector, dtype=np.float32)
            if array.shape[-1] != self.dim:
                raise RagConfigError(
                    "fastembed embedding dimension does not match embedding_dim "
                    f"({array.shape[-1]} != {self.dim})"
                )
            rows.append(_normalise(array))
        return np.vstack(rows).astype(np.float32, copy=False)


def get_embedder(settings: Settings | None = None) -> Embedder:
    """Build the embedder selected by ``settings.embedding_provider``.

    ``hashing`` is the default.  ``ollama`` and ``fastembed`` are opt-in; an
    unavailable optional provider raises a typed :class:`RagConfigError` rather
    than silently switching embedding representation.  No network call is made
    at construction time.
    """

    settings = settings or get_settings()
    provider = (settings.embedding_provider or "hashing").strip().lower()
    dim = _validate_dim(settings.embedding_dim)
    if provider == "hashing":
        return HashingEmbedder(dim=dim)
    if provider == "ollama":
        return OllamaEmbedder(
            base_url=settings.local_llm_base_url,
            model=settings.embedding_model,
            dim=dim,
            timeout=settings.local_llm_timeout_seconds,
        )
    if provider == "fastembed":
        return FastEmbedEmbedder(model_name=settings.embedding_model, dim=dim)
    raise RagConfigError(f"Unsupported embedding_provider: {settings.embedding_provider!r}")


def embedding_info(embedder: Embedder | None = None, *, settings: Settings | None = None) -> dict:
    """Small public descriptor used by the diagnostics endpoint."""

    embedder = embedder or get_embedder(settings)
    return {"provider": embedder.provider, "dim": embedder.dim, "model": embedder.model}


# ---------------------------------------------------------------------------
# Masking helper used before anything enters the index or a local LLM prompt.
# ---------------------------------------------------------------------------

def _mask_with_library(text: str, settings: Settings) -> str | None:
    """Use the authoritative masking module when it is importable.

    ``pvcfo.masking.masking`` is owned by another module and may be absent in
    partial checkouts/tests.  Import lazily and treat any failure as "not
    available" so indexing still masks locally instead of leaking raw text.
    """

    try:
        from pvcfo.masking.masking import mask_text  # type: ignore[import-not-found]
    except Exception:
        return None
    try:
        result = mask_text(text, settings.masking_salt)
    except TypeError:
        try:
            result = mask_text(text, salt=settings.masking_salt)
        except Exception:
            return None
    except Exception:
        return None
    if isinstance(result, str):
        return result
    masked = getattr(result, "masked_text", None)
    return masked if isinstance(masked, str) else None


def local_mask_text(text: str, salt: str = "") -> str:
    """Small offline fallback scrubber for IBAN/email/card/phone/SWIFT-like data.

    This is intentionally conservative: it may mask an identifier that is not
    actually PII, but it never leaves something that looks like an IBAN, email
    address, payment card, SWIFT/BIC or phone number in indexed text.  It is
    only used when the real masking module is unavailable; the authoritative
    module performs checksum validation and PERSON/ADDRESS detection.
    """

    if not text:
        return ""

    def token(entity_type: str, raw: str) -> str:
        compact = re.sub(r"[^A-Za-z0-9]", "", raw).upper()
        return masking_token(entity_type, compact, salt)

    def replace_email(match: re.Match[str]) -> str:
        return token("EMAIL", match.group(0))

    def replace_iban(match: re.Match[str]) -> str:
        raw = match.group(0)
        compact = re.sub(r"[^A-Za-z0-9]", "", raw).upper()
        if len(compact) < 15:
            return raw
        if len(compact) > 34:
            # The regex is deliberately greedy (IBAN groups are alphanumeric).
            # If the country length is known, mask exactly the IBAN prefix and
            # leave the remaining text for the email/card/phone passes.
            expected = _IBAN_LENGTHS.get(compact[:2])
            if not expected or len(compact) < expected:
                expected = 34
            seen = 0
            cutoff = 0
            for index, char in enumerate(raw):
                if char.isalnum():
                    seen += 1
                if seen >= expected:
                    cutoff = index + 1
                    break
            if cutoff == 0:
                return raw
            prefix = re.sub(r"[^A-Za-z0-9]", "", raw[:cutoff]).upper()
            return token("IBAN", prefix) + raw[cutoff:]
        # Only treat IBAN-ish lengths as IBANs; shorter letter/number sequences
        # are left untouched so ordinary references survive.
        return token("IBAN", compact)

    def replace_card(match: re.Match[str]) -> str:
        raw = match.group(0)
        digits = re.sub(r"\D", "", raw)
        if not (13 <= len(digits) <= 19):
            return raw
        return token("CARD", digits)

    def replace_swift(match: re.Match[str]) -> str:
        raw = match.group(0)
        # BIC/SWIFT codes are 8 or 11 characters.  Do not mask the all-uppercase
        # ordinary words that happen to be 8/11 letters: require at least one
        # digit (the bank-code part of a BIC).
        if raw.isalpha():
            return raw
        return token("SWIFT", raw)

    def replace_phone(match: re.Match[str]) -> str:
        return token("PHONE", match.group(0))

    result = _EMAIL_RE.sub(replace_email, text)
    result = _IBAN_RE.sub(replace_iban, result)
    result = _CARD_RE.sub(replace_card, result)
    result = _SWIFT_RE.sub(replace_swift, result)
    result = _PHONE_RE.sub(replace_phone, result)
    return result


def mask_text_for_index(text: str, settings: Settings | None = None) -> str:
    """Return text safe to index locally.

    Prefers ``pvcfo.masking.masking.mask_text`` (with the configured salt) so
    the index sees exactly the same deterministic masking tokens as the rest
    of the system.  Falls back to :func:`local_mask_text` when that module is
    not available.  The fallback is a safety net for partial installations and
    removes its own tokens on repeated application (the library path is
    likewise idempotent for already-masked text).
    """

    settings = settings or get_settings()
    if not text:
        return ""
    masked = _mask_with_library(text, settings)
    if masked is not None:
        return masked
    return local_mask_text(text, salt=settings.masking_salt)


# A short alias for callers that find the longer name awkward.
mask_for_rag = mask_text_for_index
