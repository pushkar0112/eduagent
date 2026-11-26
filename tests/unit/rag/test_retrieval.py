"""Retrieval accuracy, thresholds, multi-page evidence, and isolation tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.rag.chunking import chunk_document
from app.rag.ingestion import extract_pdf
from app.rag.retrieval import Retriever, build_grounded_context
from app.rag.vector_store import ChromaVectorStore
from tests.support.fakes import DeterministicEmbeddingProvider


def _index(
    path: Path,
    *,
    document_id: str,
    store: ChromaVectorStore,
    embedder: DeterministicEmbeddingProvider,
) -> None:
    extracted = extract_pdf(path, document_id=document_id, document_name=path.name)
    chunks = chunk_document(extracted, chunk_size=500, chunk_overlap=80).chunks
    store.upsert_chunks(chunks, embedder.embed_documents([chunk.chunk_text for chunk in chunks]))


@pytest.fixture()
def indexed_store(
    networks_pdf_copy: Path,
    data_structures_pdf_copy: Path,
    vector_store: ChromaVectorStore,
    fake_embedder: DeterministicEmbeddingProvider,
) -> ChromaVectorStore:
    _index(networks_pdf_copy, document_id="doc-net", store=vector_store, embedder=fake_embedder)
    _index(
        data_structures_pdf_copy,
        document_id="doc-ds",
        store=vector_store,
        embedder=fake_embedder,
    )
    return vector_store


def test_relevant_question_returns_correct_page_and_citation(
    indexed_store: ChromaVectorStore, fake_embedder: DeterministicEmbeddingProvider
) -> None:
    retriever = Retriever(fake_embedder, indexed_store)
    result = retriever.retrieve(
        "What algorithm does OSPF use to compute shortest paths?",
        top_k=4,
        min_score=0.1,
    )

    assert result.sufficient_evidence is True
    assert result.passages
    best = result.passages[0]
    assert best.page_number == 3
    assert "OSPF" in best.text
    assert "Dijkstra" in best.text
    assert (
        best.citation
        == "[Source: Computer_Networks_Chapter.pdf, Page 3, Section: 2.3 Link State Routing]"
    )
    assert result.citations


def test_irrelevant_question_reports_insufficient_evidence(
    indexed_store: ChromaVectorStore, fake_embedder: DeterministicEmbeddingProvider
) -> None:
    retriever = Retriever(fake_embedder, indexed_store)
    result = retriever.retrieve("What is the boiling point of mercury?", top_k=5, min_score=0.15)

    assert result.sufficient_evidence is False
    assert result.passages == []
    assert result.citations == []
    assert "threshold" in result.reason
    context = build_grounded_context(result)
    assert context.context_text.startswith("INSUFFICIENT_EVIDENCE")
    assert "Source:" not in context.context_text


def test_multiple_pages_are_retrieved_for_cross_page_question(
    indexed_store: ChromaVectorStore, fake_embedder: DeterministicEmbeddingProvider
) -> None:
    retriever = Retriever(fake_embedder, indexed_store)
    result = retriever.retrieve(
        "How does OSPF routing choose paths, and what port does DNS use?",
        top_k=6,
        min_score=0.1,
    )

    assert result.sufficient_evidence is True
    pages = {passage.page_number for passage in result.passages}
    assert {3, 5} <= pages
    citations = {citation.citation for citation in result.citations}
    assert any("Page 3" in citation for citation in citations)
    assert any("Page 5" in citation for citation in citations)


def test_document_filter_prevents_cross_document_mixing(
    indexed_store: ChromaVectorStore, fake_embedder: DeterministicEmbeddingProvider
) -> None:
    retriever = Retriever(fake_embedder, indexed_store)

    wrong = retriever.retrieve(
        "What is a binary search tree?", document_id="doc-net", top_k=5, min_score=0.15
    )
    assert wrong.sufficient_evidence is False
    assert wrong.passages == []

    right = retriever.retrieve(
        "What is a binary search tree?", document_id="doc-ds", top_k=5, min_score=0.1
    )
    assert right.sufficient_evidence is True
    assert right.passages[0].document_name == "Data_Structures_Chapter.pdf"
    assert all(passage.document_id == "doc-ds" for passage in right.passages)


def test_top_k_is_not_padded_beyond_relevant_results(
    indexed_store: ChromaVectorStore, fake_embedder: DeterministicEmbeddingProvider
) -> None:
    retriever = Retriever(fake_embedder, indexed_store)
    result = retriever.retrieve("OSPF Dijkstra", top_k=2, min_score=0.1)
    assert len(result.passages) <= 2


def test_high_threshold_rejects_everything(
    indexed_store: ChromaVectorStore, fake_embedder: DeterministicEmbeddingProvider
) -> None:
    retriever = Retriever(fake_embedder, indexed_store)
    result = retriever.retrieve("OSPF Dijkstra", top_k=5, min_score=0.99)
    assert result.sufficient_evidence is False
    assert result.passages == []


def test_grounded_context_contains_verbatim_text_and_citation(
    indexed_store: ChromaVectorStore, fake_embedder: DeterministicEmbeddingProvider
) -> None:
    retriever = Retriever(fake_embedder, indexed_store)
    result = retriever.retrieve("OSPF Dijkstra", top_k=2, min_score=0.1)
    context = build_grounded_context(result, max_chars=500)
    assert result.passages[0].text[:60] in context.context_text
    assert result.passages[0].citation in context.context_text
    assert len(context.context_text) <= 520
