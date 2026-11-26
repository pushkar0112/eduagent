"""ChromaDB storage, filtering, idempotency, and deletion tests."""

from __future__ import annotations

import pytest

from app.rag.errors import VectorStoreError
from app.rag.vector_store import ChromaVectorStore, build_where_filter
from tests.support.factories import make_chunk
from tests.support.fakes import DeterministicEmbeddingProvider


def test_add_query_and_metadata_filter(
    vector_store: ChromaVectorStore, fake_embedder: DeterministicEmbeddingProvider
) -> None:
    chunks = [
        make_chunk(
            document_id="doc-net",
            document_name="networks.pdf",
            chunk_index=0,
            page_number=3,
            text="OSPF uses Dijkstra's shortest path first algorithm for routing.",
            section_name="Link State Routing",
        ),
        make_chunk(
            document_id="doc-net",
            document_name="networks.pdf",
            chunk_index=1,
            page_number=5,
            text="DNS uses UDP port 53 to resolve domain names.",
            section_name="DNS",
        ),
        make_chunk(
            document_id="doc-ds",
            document_name="data_structures.pdf",
            chunk_index=2,
            page_number=3,
            text="A binary search tree stores smaller values on the left.",
            section_name="Trees",
        ),
    ]
    vectors = fake_embedder.embed_documents([chunk.chunk_text for chunk in chunks])
    assert vector_store.upsert_chunks(chunks, vectors) == 3
    assert vector_store.count() == 3

    matches = vector_store.query(fake_embedder.embed_query("OSPF Dijkstra routing"), top_k=3)
    assert matches
    assert matches[0].chunk_id == chunks[0].chunk_id
    assert matches[0].score > 0

    filtered = vector_store.query(
        fake_embedder.embed_query("port 53 DNS"), top_k=3, filters={"section_name": "DNS"}
    )
    assert len(filtered) == 1
    assert filtered[0].metadata["page_number"] == 5


def test_document_isolation(
    vector_store: ChromaVectorStore, fake_embedder: DeterministicEmbeddingProvider
) -> None:
    chunks = [
        make_chunk(
            document_id="doc-a",
            document_name="a.pdf",
            text="OSPF routing with Dijkstra shortest path.",
            section_name="Routing",
        ),
        make_chunk(
            document_id="doc-b",
            document_name="b.pdf",
            text="Binary search tree ordering and traversal.",
            section_name="Trees",
            chunk_index=1,
        ),
    ]
    vector_store.upsert_chunks(
        chunks, fake_embedder.embed_documents([chunk.chunk_text for chunk in chunks])
    )

    matches = vector_store.query(
        fake_embedder.embed_query("binary search tree"), top_k=5, document_id="doc-a"
    )
    assert all(match.metadata["document_id"] == "doc-a" for match in matches)
    assert vector_store.get_document_chunk_count("doc-b") == 1


def test_upsert_does_not_duplicate_and_stale_chunks_are_removed(
    vector_store: ChromaVectorStore, fake_embedder: DeterministicEmbeddingProvider
) -> None:
    first = make_chunk(chunk_index=0, text="first chunk about routing")
    second = make_chunk(chunk_index=1, text="second chunk about DNS")
    vectors = fake_embedder.embed_documents([first.chunk_text, second.chunk_text])

    vector_store.upsert_chunks([first, second], vectors)
    vector_store.upsert_chunks([first], [vectors[0]])
    assert vector_store.count() == 2

    removed = vector_store.delete_stale_chunks("doc-1", [first.chunk_id])
    assert removed == 1
    assert vector_store.count() == 1


def test_delete_document_removes_only_that_document(
    vector_store: ChromaVectorStore, fake_embedder: DeterministicEmbeddingProvider
) -> None:
    chunks = [
        make_chunk(document_id="doc-a", chunk_index=0),
        make_chunk(document_id="doc-b", chunk_index=1),
    ]
    vector_store.upsert_chunks(
        chunks, fake_embedder.embed_documents([chunk.chunk_text for chunk in chunks])
    )

    assert vector_store.delete_document("doc-a") == 1
    assert vector_store.get_document_chunk_count("doc-a") == 0
    assert vector_store.get_document_chunk_count("doc-b") == 1


def test_duplicate_chunk_ids_are_rejected(
    vector_store: ChromaVectorStore, fake_embedder: DeterministicEmbeddingProvider
) -> None:
    chunk = make_chunk()
    with pytest.raises(VectorStoreError, match="Duplicate chunk IDs"):
        vector_store.upsert_chunks([chunk, chunk], fake_embedder.embed_documents(["a", "b"]))


def test_empty_collection_query_returns_no_matches(
    vector_store: ChromaVectorStore, fake_embedder: DeterministicEmbeddingProvider
) -> None:
    assert vector_store.query(fake_embedder.embed_query("anything"), top_k=3) == []


def test_where_filter_combines_document_and_metadata() -> None:
    where = build_where_filter("doc-1", {"subject": "Networks"})
    assert where == {"$and": [{"document_id": "doc-1"}, {"subject": "Networks"}]}
    assert build_where_filter(None, None) is None
    assert build_where_filter("doc-1", None) == {"document_id": "doc-1"}
    assert build_where_filter(None, {"subject": "Networks"}) == {"subject": "Networks"}
