"""Test-only deterministic embedding providers.

These are never used by the application at runtime. They make unit tests fast,
offline, and reproducible without pretending to be Gemini.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Sequence

from app.rag.errors import EmbeddingError

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "can",
    "could",
    "describe",
    "did",
    "do",
    "does",
    "explain",
    "for",
    "from",
    "how",
    "in",
    "is",
    "it",
    "its",
    "may",
    "might",
    "no",
    "not",
    "of",
    "on",
    "or",
    "please",
    "should",
    "that",
    "the",
    "this",
    "to",
    "was",
    "were",
    "what",
    "when",
    "where",
    "which",
    "who",
    "why",
    "will",
    "with",
    "would",
    "yes",
}


class DeterministicEmbeddingProvider:
    """Lexical hashing embedder for offline unit tests only."""

    model_name = "deterministic-test-embedding"
    dimensions = 768

    def __init__(self, dimensions: int = 768) -> None:
        self.dimensions = dimensions

    def _embed_one(self, text: str) -> list[float]:
        tokens = _TOKEN_RE.findall(text.lower())
        content = [token for token in tokens if token not in _STOPWORDS and len(token) > 1]
        features: list[tuple[str, float]] = [(token, 1.0) for token in content]
        features.extend(
            (f"{left}_{right}", 0.5) for left, right in zip(content, content[1:], strict=False)
        )
        if not features:
            features = [(token, 1.0) for token in tokens] or [("empty", 1.0)]

        vector = [0.0] * self.dimensions
        for feature, weight in features:
            digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
            index = int.from_bytes(digest[:4], "big") % self.dimensions
            vector[index] += weight

        norm = math.sqrt(sum(value * value for value in vector))
        if norm == 0.0:
            vector[0] = 1.0
            return vector
        return [value / norm for value in vector]

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._embed_one(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed_one(text)


class FailingEmbeddingProvider:
    """Provider that always fails, for error-path tests."""

    model_name = "failing-test-embedding"
    dimensions = 768

    def __init__(self, message: str = "simulated embedding outage") -> None:
        self.message = message

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        raise EmbeddingError(self.message)

    def embed_query(self, text: str) -> list[float]:
        raise EmbeddingError(self.message)
