"""RAG service orchestration tests: ingest, persist, duplicate, delete, retry."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import PROJECT_ROOT, Settings
from app.models.document import Document, DocumentChunk
from app.rag.citations import format_citation
from app.rag.errors import DocumentNotFoundError, EmbeddingError, RetrievalError
from app.rag.service import RAGService
from app.rag.vector_store import ChromaVectorStore
from tests.support.fakes import FailingEmbeddingProvider

SAMPLE_NETWORKS = PROJECT_ROOT / "sample_documents" / "networks" / "Computer_Networks_Chapter.pdf"


def _copy_sample(tmp_path: Path, name: str = "networks.pdf") -> Path:
    destination = tmp_path / name
    shutil.copy2(SAMPLE_NETWORKS, destination)
    return destination


def test_ingestion_persists_document_and_chunks(
    tmp_path: Path,
    db_session: Session,
    test_settings: Settings,
    rag_service: RAGService,
    vector_store: ChromaVectorStore,
) -> None:
    outcome = rag_service.ingest_pdf(
        _copy_sample(tmp_path),
        original_filename="Computer_Networks_Chapter.pdf",
        subject="Computer Networks",
    )

    assert outcome.duplicate is False
    assert outcome.status == "ready"
    assert outcome.page_count == 6
    assert outcome.chunk_count > 0
    assert outcome.sections
    assert "2.3 Link State Routing" in outcome.sections

    document = db_session.get(Document, outcome.document_id)
    assert document is not None
    assert document.status == "ready"
    assert document.chunk_count == outcome.chunk_count
    assert document.page_count == 6
    assert document.subject == "Computer Networks"
    assert document.processed_at is not None
    assert document.metadata_json["embedding_model"] == "deterministic-test-embedding"

    chunks = list(
        db_session.scalars(
            select(DocumentChunk)
            .where(DocumentChunk.document_id == outcome.document_id)
            .order_by(DocumentChunk.chunk_index)
        )
    )
    assert len(chunks) == outcome.chunk_count
    assert {chunk.page_number for chunk in chunks} == {1, 2, 3, 4, 5, 6}
    assert all(
        chunk.citation
        == format_citation(document.original_filename, chunk.page_number, chunk.section_name)
        for chunk in chunks
    )
    assert all(chunk.chunk_id.startswith(outcome.document_id) for chunk in chunks)
    assert vector_store.get_document_chunk_count(outcome.document_id) == outcome.chunk_count


def test_duplicate_upload_reuses_existing_document_without_reindexing(
    tmp_path: Path,
    db_session: Session,
    rag_service: RAGService,
    vector_store: ChromaVectorStore,
) -> None:
    first = rag_service.ingest_pdf(
        _copy_sample(tmp_path, "first.pdf"),
        original_filename="Computer_Networks_Chapter.pdf",
    )
    count_after_first = vector_store.count()
    stored_file = Path(db_session.get(Document, first.document_id).stored_path)  # type: ignore[union-attr]
    assert stored_file.exists()

    second = rag_service.ingest_pdf(
        _copy_sample(tmp_path, "second.pdf"),
        original_filename="Computer_Networks_Chapter.pdf",
    )

    assert second.duplicate is True
    assert second.document_id == first.document_id
    assert second.chunk_count == first.chunk_count
    assert vector_store.count() == count_after_first
    assert len(list(db_session.scalars(select(Document)))) == 1
    assert not (tmp_path / "second.pdf").exists()
    assert stored_file.exists()


def test_delete_removes_document_chunks_vectors_and_file(
    tmp_path: Path,
    db_session: Session,
    rag_service: RAGService,
    vector_store: ChromaVectorStore,
) -> None:
    outcome = rag_service.ingest_pdf(
        _copy_sample(tmp_path), original_filename="Computer_Networks_Chapter.pdf"
    )
    stored_file = Path(db_session.get(Document, outcome.document_id).stored_path)  # type: ignore[union-attr]
    assert stored_file.exists()

    result = rag_service.delete_document(outcome.document_id)

    assert result["deleted"] is True
    assert result["vectors_deleted"] == outcome.chunk_count
    assert vector_store.get_document_chunk_count(outcome.document_id) == 0
    assert db_session.get(Document, outcome.document_id) is None
    assert not list(
        db_session.scalars(
            select(DocumentChunk).where(DocumentChunk.document_id == outcome.document_id)
        )
    )
    assert not stored_file.exists()
    with pytest.raises(DocumentNotFoundError):
        rag_service.get_document(outcome.document_id)


def test_failed_ingestion_is_recorded_and_can_be_retried(
    tmp_path: Path,
    db_session: Session,
    test_settings: Settings,
    rag_service: RAGService,
    vector_store: ChromaVectorStore,
) -> None:
    failing_service = RAGService(
        db_session,
        settings=test_settings,
        embedder=FailingEmbeddingProvider(),
        vector_store=vector_store,
    )
    with pytest.raises(EmbeddingError):
        failing_service.ingest_pdf(
            _copy_sample(tmp_path, "failed.pdf"),
            original_filename="Computer_Networks_Chapter.pdf",
        )

    db_session.expire_all()
    failed = list(db_session.scalars(select(Document)))
    assert len(failed) == 1
    assert failed[0].status == "failed"
    assert failed[0].error_message

    retried = rag_service.ingest_pdf(
        _copy_sample(tmp_path, "retry.pdf"),
        original_filename="Computer_Networks_Chapter.pdf",
    )

    assert retried.duplicate is False
    assert retried.status == "ready"
    assert retried.document_id != failed[0].id
    assert len(list(db_session.scalars(select(Document)))) == 1
    assert vector_store.get_document_chunk_count(retried.document_id) == retried.chunk_count


def test_retrieval_and_grounded_answer_from_ingested_document(
    tmp_path: Path, rag_service: RAGService
) -> None:
    rag_service.ingest_pdf(
        _copy_sample(tmp_path), original_filename="Computer_Networks_Chapter.pdf"
    )

    result = rag_service.retrieve(
        "What algorithm does OSPF use to compute shortest paths?",
        top_k=4,
        min_score=0.1,
    )
    assert result.sufficient_evidence is True
    assert result.passages[0].page_number == 3
    assert "Dijkstra" in result.passages[0].text
    assert result.citations[0].citation.startswith("[Source: Computer_Networks_Chapter.pdf, Page 3")

    answer = rag_service.ask(
        "What algorithm does OSPF use to compute shortest paths?",
        top_k=4,
        min_score=0.1,
    )
    assert answer.sufficient_evidence is True
    assert answer.answer is not None
    assert "Dijkstra" in answer.answer
    assert "[Source:" in answer.answer


def test_insufficient_evidence_returns_no_answer_or_citations(
    tmp_path: Path, rag_service: RAGService
) -> None:
    rag_service.ingest_pdf(
        _copy_sample(tmp_path), original_filename="Computer_Networks_Chapter.pdf"
    )

    answer = rag_service.ask("What is the boiling point of mercury?", min_score=0.2)

    assert answer.sufficient_evidence is False
    assert answer.answer is None
    assert answer.citations == []
    assert answer.passages == []
    assert "does not support" in answer.reason


def test_retrieval_without_documents_is_explicitly_insufficient(
    rag_service: RAGService,
) -> None:
    result = rag_service.retrieve("What is OSPF?")
    assert result.sufficient_evidence is False
    assert result.passages == []
    assert "No indexed documents" in result.reason


def test_retrieval_rejects_document_that_is_not_ready(
    db_session: Session, rag_service: RAGService
) -> None:
    document = Document(
        id="pending-doc",
        original_filename="pending.pdf",
        stored_path="/tmp/pending.pdf",
        content_type="application/pdf",
        sha256="0" * 64,
        file_size_bytes=10,
        status="processing",
    )
    db_session.add(document)
    db_session.commit()

    with pytest.raises(RetrievalError, match="not ready"):
        rag_service.retrieve("What is OSPF?", document_id="pending-doc")


def test_list_documents_orders_newest_first(tmp_path: Path, rag_service: RAGService) -> None:
    first = rag_service.ingest_pdf(
        _copy_sample(tmp_path, "a.pdf"), original_filename="Computer_Networks_Chapter.pdf"
    )
    documents = rag_service.list_documents()
    assert [document.id for document in documents] == [first.document_id]


def test_grounded_context_has_insufficient_marker_without_evidence(
    rag_service: RAGService,
) -> None:
    context = rag_service.grounded_context("What is quantum gravity?")
    assert context.sufficient_evidence is False
    assert context.context_text.startswith("INSUFFICIENT_EVIDENCE")
