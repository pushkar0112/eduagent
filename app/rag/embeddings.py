"""Gemini embedding provider with batching, retries, and dimension checks.

Uses the installed ``google-genai`` SDK. The embedding model and dimensions are
taken from application settings; credentials are never hardcoded.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

from google import genai
from google.genai import types
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from app.config import Settings, get_settings
from app.logging_config import get_logger
from app.rag.errors import (
    EmbeddingConfigurationError,
    EmbeddingDimensionError,
    EmbeddingError,
)

logger = get_logger(__name__)

DEFAULT_BATCH_SIZE = 32
_RETRYABLE_CODES = {429, 500, 502, 503, 504}
_RETRYABLE_MARKERS = (
    "429",
    "500",
    "502",
    "503",
    "504",
    "RESOURCE_EXHAUSTED",
    "UNAVAILABLE",
    "DEADLINE_EXCEEDED",
    "INTERNAL",
)


@runtime_checkable
class EmbeddingProvider(Protocol):
    """Interface used by ingestion, retrieval, and tests."""

    model_name: str
    dimensions: int

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


def _is_retryable(exc: BaseException) -> bool:
    code = getattr(exc, "code", None)
    if callable(code):  # pragma: no cover - SDK-dependent
        try:
            code = code()
        except Exception:
            code = None
    status = getattr(exc, "status_code", None)
    for value in (code, status):
        try:
            if int(value) in _RETRYABLE_CODES:  # type: ignore[arg-type]
                return True
        except (TypeError, ValueError):
            pass
    text = str(exc).upper()
    return any(marker in text for marker in _RETRYABLE_MARKERS)


class GeminiEmbeddingProvider:
    """Embedding provider backed by the Gemini embedding API."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        client: genai.Client | None = None,
        batch_size: int = DEFAULT_BATCH_SIZE,
    ) -> None:
        self.settings = settings or get_settings()
        self.model_name = self.settings.gemini_embedding_model
        self.dimensions = self.settings.embedding_dimensions
        self.batch_size = max(1, batch_size)

        if client is not None:
            self._client = client
            return

        api_key = (
            self.settings.google_api_key.get_secret_value() if self.settings.google_api_key else ""
        )
        if not api_key:
            raise EmbeddingConfigurationError(
                "GOOGLE_API_KEY is not configured. Set it in .env before ingesting "
                "documents or running semantic retrieval."
            )
        self._client = genai.Client(api_key=api_key)

    @retry(
        retry=retry_if_exception(_is_retryable),
        stop=stop_after_attempt(4),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        reraise=True,
    )
    def _request(self, contents: list[str], task_type: str) -> types.EmbedContentResponse:
        return self._client.models.embed_content(
            model=self.model_name,
            contents=contents,
            config=types.EmbedContentConfig(
                task_type=task_type,
                output_dimensionality=self.dimensions,
            ),
        )

    def _embed_batch(self, batch: list[str], task_type: str) -> list[list[float]]:
        try:
            response = self._request(batch, task_type)
        except EmbeddingError:
            raise
        except Exception as exc:
            raise EmbeddingError(
                f"Gemini embedding request failed for model '{self.model_name}'. "
                "Check API credentials, quota, and network connectivity."
            ) from exc

        embeddings = response.embeddings or []
        if len(embeddings) != len(batch):
            raise EmbeddingError(
                f"Gemini returned {len(embeddings)} embeddings for {len(batch)} inputs."
            )

        vectors: list[list[float]] = []
        for index, embedding in enumerate(embeddings):
            values = list(embedding.values or [])
            if len(values) != self.dimensions:
                raise EmbeddingDimensionError(
                    f"Embedding {index} has dimension {len(values)}; expected "
                    f"{self.dimensions}. Check EMBEDDING_DIMENSIONS and "
                    f"GEMINI_EMBEDDING_MODEL."
                )
            vectors.append([float(value) for value in values])
        return vectors

    def _embed(self, texts: Sequence[str], task_type: str) -> list[list[float]]:
        if not texts:
            return []
        if any(not text or not text.strip() for text in texts):
            raise ValueError("Cannot embed empty text.")

        vectors: list[list[float]] = []
        total = len(texts)
        for offset in range(0, total, self.batch_size):
            batch = list(texts[offset : offset + self.batch_size])
            logger.debug(
                "Embedding batch %s-%s of %s with %s",
                offset + 1,
                min(offset + len(batch), total),
                total,
                self.model_name,
            )
            vectors.extend(self._embed_batch(batch, task_type))
        return vectors

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return self._embed(texts, task_type="RETRIEVAL_DOCUMENT")

    def embed_query(self, text: str) -> list[float]:
        if not text or not text.strip():
            raise ValueError("Query text must not be empty.")
        return self._embed([text], task_type="RETRIEVAL_QUERY")[0]
