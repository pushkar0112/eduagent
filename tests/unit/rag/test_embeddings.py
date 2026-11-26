"""Gemini embedding provider tests using a fake client (no network)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from app.config import Settings
from app.rag.embeddings import GeminiEmbeddingProvider
from app.rag.errors import (
    EmbeddingConfigurationError,
    EmbeddingDimensionError,
    EmbeddingError,
)


class _FakeModels:
    def __init__(self, vectors: list[list[float]], calls: list[dict[str, Any]]) -> None:
        self._vectors = vectors
        self._calls = calls

    def embed_content(self, *, model: str, contents: list[str], config: Any) -> Any:
        self._calls.append({"model": model, "contents": list(contents), "config": config})
        return SimpleNamespace(
            embeddings=[SimpleNamespace(values=vector) for vector in self._vectors[: len(contents)]]
        )


class _FakeClient:
    def __init__(self, vectors: list[list[float]], calls: list[dict[str, Any]]) -> None:
        self.models = _FakeModels(vectors, calls)


def _settings(dimensions: int = 4) -> Settings:
    return Settings(
        _env_file=None,
        google_api_key="fake-key-for-tests",
        embedding_dimensions=dimensions,
        gemini_embedding_model="gemini-embedding-001",
    )


def test_missing_api_key_raises_clear_error() -> None:
    settings = Settings(_env_file=None, google_api_key=None)
    with pytest.raises(EmbeddingConfigurationError, match="GOOGLE_API_KEY"):
        GeminiEmbeddingProvider(settings)


def test_document_and_query_embeddings_use_task_types() -> None:
    calls: list[dict[str, Any]] = []
    client = _FakeClient([[0.1, 0.2, 0.3, 0.4], [0.2, 0.3, 0.4, 0.5]], calls)
    provider = GeminiEmbeddingProvider(_settings(), client=client)

    documents = provider.embed_documents(["first chunk", "second chunk"])
    query = provider.embed_query("what is OSPF?")

    assert documents == [[0.1, 0.2, 0.3, 0.4], [0.2, 0.3, 0.4, 0.5]]
    assert query == [0.1, 0.2, 0.3, 0.4]
    assert calls[0]["config"].task_type == "RETRIEVAL_DOCUMENT"
    assert calls[-1]["config"].task_type == "RETRIEVAL_QUERY"
    assert calls[0]["config"].output_dimensionality == 4


def test_batching_respects_batch_size() -> None:
    calls: list[dict[str, Any]] = []
    client = _FakeClient(
        [[0.1, 0.1, 0.1, 0.1], [0.2, 0.2, 0.2, 0.2], [0.3, 0.3, 0.3, 0.3]],
        calls,
    )
    provider = GeminiEmbeddingProvider(_settings(), client=client, batch_size=2)
    vectors = provider.embed_documents(["a", "b", "c"])
    assert len(vectors) == 3
    assert [len(call["contents"]) for call in calls] == [2, 1]


def test_dimension_mismatch_is_rejected() -> None:
    client = _FakeClient([[0.1, 0.2, 0.3]], [])
    provider = GeminiEmbeddingProvider(_settings(dimensions=4), client=client)
    with pytest.raises(EmbeddingDimensionError, match="expected 4"):
        provider.embed_documents(["text"])


def test_embedding_count_mismatch_is_rejected() -> None:
    client = _FakeClient([[0.1, 0.2, 0.3, 0.4]], [])
    provider = GeminiEmbeddingProvider(_settings(), client=client)
    with pytest.raises(EmbeddingError, match="1 embeddings for 2 inputs"):
        provider.embed_documents(["a", "b"])


def test_empty_inputs_are_rejected_or_returned_empty() -> None:
    provider = GeminiEmbeddingProvider(_settings(), client=_FakeClient([], []))
    assert provider.embed_documents([]) == []
    with pytest.raises(ValueError):
        provider.embed_query("   ")
    with pytest.raises(ValueError):
        provider.embed_documents([""])
