"""Persistent ChromaDB storage for document chunks.

Chroma stores only chunk text and non-secret metadata. Vectors are supplied by
the embedding provider; Chroma's default embedding function is disabled so no
hidden model is downloaded or invoked.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import chromadb
from chromadb.api.models.Collection import Collection

from app.config import Settings, get_settings
from app.logging_config import get_logger
from app.rag.errors import VectorStoreError
from app.rag.types import TextChunk

logger = get_logger(__name__)

_ALLOWED_METADATA_TYPES = (str, int, float, bool)


@dataclass(frozen=True)
class VectorMatch:
    """Raw similarity match from Chroma."""

    chunk_id: str
    text: str
    metadata: dict[str, Any]
    distance: float
    score: float


def build_where_filter(
    document_id: str | None = None,
    filters: Mapping[str, str | int | float | bool] | None = None,
) -> dict[str, Any] | None:
    """Build a Chroma ``where`` clause for document isolation and metadata filters."""
    clauses: list[dict[str, Any]] = []
    cleaned: dict[str, str | int | float | bool] = {}

    for key, value in (filters or {}).items():
        if (
            not isinstance(value, _ALLOWED_METADATA_TYPES)
            or (isinstance(value, float) and not math.isfinite(value))
        ):
            raise ValueError(f"Unsupported metadata filter value for '{key}'.")
        if key == "document_id":
            continue
        cleaned[key] = value

    if document_id:
        clauses.append({"document_id": document_id})
    if cleaned:
        clauses.append(cleaned)

    if not clauses:
        return None
    if len(clauses) == 1:
        return clauses[0]
    return {"$and": clauses}


class ChromaVectorStore:
    """Persistent, cosine-similarity vector store."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        persist_dir: Path | str | None = None,
        collection_name: str | None = None,
        client: chromadb.ClientAPI | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.persist_dir = Path(persist_dir or self.settings.chroma_persist_dir)
        self.collection_name = collection_name or self.settings.chroma_collection
        self.persist_dir.mkdir(parents=True, exist_ok=True)

        try:
            self._client = client or chromadb.PersistentClient(path=str(self.persist_dir))
            self._collection: Collection = self._client.get_or_create_collection(
                name=self.collection_name,
                metadata={"hnsw:space": "cosine"},
                embedding_function=None,
            )
        except Exception as exc:
            raise VectorStoreError(
                f"Could not open the vector store collection '{self.collection_name}'."
            ) from exc

        logger.info(
            "Chroma collection '%s' ready at %s (%s vectors)",
            self.collection_name,
            self.persist_dir,
            self._collection.count(),
        )

    @property
    def collection(self) -> Collection:
        return self._collection

    def count(self) -> int:
        try:
            return int(self._collection.count())
        except Exception as exc:  # pragma: no cover - defensive
            raise VectorStoreError("Could not read the Chroma collection count.") from exc

    @staticmethod
    def _metadata_for_chunk(chunk: TextChunk) -> dict[str, str | int]:
        metadata: dict[str, str | int] = {
            "document_id": chunk.document_id,
            "document_name": chunk.document_name,
            "page_number": chunk.page_number,
            "chunk_id": chunk.chunk_id,
            "chunk_index": chunk.chunk_index,
            "citation": chunk.citation,
        }
        if chunk.section_name:
            metadata["section_name"] = chunk.section_name
        if chunk.subject:
            metadata["subject"] = chunk.subject
        if chunk.chapter:
            metadata["chapter"] = chunk.chapter
        return metadata

    def upsert_chunks(
        self,
        chunks: Sequence[TextChunk],
        embeddings: Sequence[Sequence[float]],
    ) -> int:
        """Idempotently insert or update chunks by stable chunk ID."""
        if len(chunks) != len(embeddings):
            raise VectorStoreError("Chunk and embedding counts do not match.")
        if not chunks:
            return 0
        if len({chunk.chunk_id for chunk in chunks}) != len(chunks):
            raise VectorStoreError("Duplicate chunk IDs cannot be stored.")

        ids = [chunk.chunk_id for chunk in chunks]
        documents = [chunk.chunk_text for chunk in chunks]
        metadatas = [self._metadata_for_chunk(chunk) for chunk in chunks]
        vectors = [[float(value) for value in vector] for vector in embeddings]

        try:
            self._collection.upsert(
                ids=ids,
                embeddings=vectors,
                documents=documents,
                metadatas=metadatas,
            )
        except Exception as exc:
            raise VectorStoreError("Failed to write chunks to ChromaDB.") from exc
        return len(chunks)

    def delete_stale_chunks(self, document_id: str, keep_chunk_ids: Sequence[str]) -> int:
        """Delete vectors for a document that are not part of the latest chunk set."""
        try:
            existing = self._collection.get(where={"document_id": document_id}, include=[])
        except Exception as exc:
            raise VectorStoreError("Failed to inspect existing Chroma chunks.") from exc

        existing_ids = set(existing.get("ids") or [])
        stale = sorted(existing_ids - set(keep_chunk_ids))
        if not stale:
            return 0
        try:
            self._collection.delete(ids=stale)
        except Exception as exc:
            raise VectorStoreError("Failed to delete stale Chroma chunks.") from exc
        return len(stale)

    def delete_document(self, document_id: str) -> int:
        """Remove every vector belonging to one document."""
        try:
            existing = self._collection.get(where={"document_id": document_id}, include=[])
        except Exception as exc:
            raise VectorStoreError("Failed to inspect Chroma chunks for deletion.") from exc
        ids = list(existing.get("ids") or [])
        if not ids:
            return 0
        try:
            self._collection.delete(ids=ids)
        except Exception as exc:
            raise VectorStoreError("Failed to delete document vectors from ChromaDB.") from exc
        return len(ids)

    def get_document_chunk_count(self, document_id: str) -> int:
        try:
            existing = self._collection.get(where={"document_id": document_id}, include=[])
        except Exception as exc:
            raise VectorStoreError("Failed to count Chroma chunks.") from exc
        return len(existing.get("ids") or [])

    def query(
        self,
        query_embedding: Sequence[float],
        *,
        top_k: int = 6,
        document_id: str | None = None,
        filters: Mapping[str, str | int | float | bool] | None = None,
    ) -> list[VectorMatch]:
        """Run cosine similarity search with optional metadata filters."""
        if not query_embedding:
            raise VectorStoreError("Query embedding is empty.")
        if top_k <= 0:
            raise VectorStoreError("top_k must be positive.")
        if self.count() == 0:
            return []

        where = build_where_filter(document_id, filters)
        try:
            result = self._collection.query(
                query_embeddings=[list(query_embedding)],
                n_results=top_k,
                where=where,
                include=["documents", "metadatas", "distances"],
            )
        except Exception as exc:
            raise VectorStoreError("Chroma similarity search failed.") from exc

        ids = (result.get("ids") or [[]])[0]
        documents = (result.get("documents") or [[]])[0]
        metadatas = (result.get("metadatas") or [[]])[0]
        distances = (result.get("distances") or [[]])[0]

        matches: list[VectorMatch] = []
        for chunk_id, text, metadata, distance in zip(
            ids, documents, metadatas, distances, strict=False
        ):
            if text is None or metadata is None or distance is None:
                continue
            distance_value = float(distance)
            matches.append(
                VectorMatch(
                    chunk_id=str(chunk_id),
                    text=str(text),
                    metadata=dict(metadata),
                    distance=distance_value,
                    score=1.0 - distance_value,
                )
            )
        return matches
