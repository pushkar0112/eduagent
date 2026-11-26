"""Live Gemini + ChromaDB integration test.

This test makes real API calls and is skipped unless ``GOOGLE_API_KEY`` (or
``GEMINI_API_KEY``) is configured. It is never part of the offline unit suite.

Run explicitly with::

    GOOGLE_API_KEY=... .venv/bin/python -m pytest tests/integration/rag -m live -v

The test does not fall back to a fake embedder. If it is skipped, no live
Gemini verification has been performed.
"""

from __future__ import annotations

import os
import shutil
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401 - registers ORM models with Base.metadata
from app.config import PROJECT_ROOT, Settings
from app.db.base import Base
from app.rag.embeddings import GeminiEmbeddingProvider
from app.rag.service import RAGService
from app.rag.vector_store import ChromaVectorStore

pytestmark = pytest.mark.live

NETWORKS_PDF = PROJECT_ROOT / "sample_documents" / "networks" / "Computer_Networks_Chapter.pdf"
DATA_STRUCTURES_PDF = (
    PROJECT_ROOT / "sample_documents" / "data_structures" / "Data_Structures_Chapter.pdf"
)


def _api_key() -> str | None:
    return os.environ.get("GOOGLE_API_KEY") or os.environ.get("GEMINI_API_KEY")


@pytest.fixture()
def live_service(tmp_path: Path) -> Iterator[Session]:
    key = _api_key()
    if not key:
        pytest.skip(
            "GOOGLE_API_KEY is not configured; live Gemini embedding verification "
            "has not been performed."
        )

    settings = Settings(
        _env_file=None,
        app_env="test",
        google_api_key=key,
        database_url=f"sqlite:///{tmp_path / 'live.db'}",
        chroma_persist_dir=tmp_path / "chroma",
        upload_dir=tmp_path / "uploads",
        teacher_api_key="live-test-teacher-key",
        chunk_size=900,
        chunk_overlap=150,
        retrieval_top_k=6,
        retrieval_min_score=0.4,
    )
    engine = create_engine(settings.database_url, future=True)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False, future=True)
    session = factory()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def _service(session: Session, tmp_path: Path, *, min_score: float = 0.4) -> RAGService:
    key = _api_key()
    assert key is not None
    settings = Settings(
        _env_file=None,
        app_env="test",
        google_api_key=key,
        database_url=f"sqlite:///{tmp_path / 'live.db'}",
        chroma_persist_dir=tmp_path / "chroma",
        upload_dir=tmp_path / "uploads",
        teacher_api_key="live-test-teacher-key",
        chunk_size=900,
        chunk_overlap=150,
        retrieval_top_k=6,
        retrieval_min_score=min_score,
    )
    provider = GeminiEmbeddingProvider(settings)
    store = ChromaVectorStore(
        settings,
        persist_dir=settings.chroma_persist_dir / "live",
        collection_name=f"live_{uuid.uuid4().hex[:12]}",
    )
    return RAGService(session, settings=settings, embedder=provider, vector_store=store)


def test_real_gemini_embeddings_have_configured_dimensions() -> None:
    key = _api_key()
    if not key:
        pytest.skip("GOOGLE_API_KEY is not configured")

    settings = Settings(
        _env_file=None,
        app_env="test",
        google_api_key=key,
        embedding_dimensions=768,
    )
    provider = GeminiEmbeddingProvider(settings)

    documents = provider.embed_documents(
        ["OSPF is a link state routing protocol.", "DNS resolves domain names."]
    )
    query = provider.embed_query("Which protocol uses Dijkstra's algorithm?")

    assert len(documents) == 2
    assert all(len(vector) == 768 for vector in documents)
    assert len(query) == 768
    assert any(value != 0.0 for value in query)


def test_real_gemini_retrieval_citations_and_insufficient_evidence(
    live_service: Session, tmp_path: Path
) -> None:
    if not NETWORKS_PDF.exists():
        pytest.skip("Sample PDFs are missing; run scripts/generate_sample_pdfs.py")

    service = _service(live_service, tmp_path, min_score=0.0)
    local_copy = tmp_path / NETWORKS_PDF.name
    shutil.copy2(NETWORKS_PDF, local_copy)

    outcome = service.ingest_pdf(
        local_copy,
        original_filename=NETWORKS_PDF.name,
        subject="Computer Networks",
    )
    assert outcome.status == "ready"
    assert outcome.page_count == 6
    assert outcome.chunk_count > 0

    relevant = service.retrieve("What algorithm does OSPF use to compute shortest paths?", top_k=4)
    irrelevant = service.retrieve("What is the boiling point of mercury?", top_k=4)

    assert relevant.sufficient_evidence is True
    assert relevant.passages
    assert relevant.passages[0].page_number == 3
    assert "OSPF" in relevant.passages[0].text
    assert relevant.passages[0].citation == (
        "[Source: Computer_Networks_Chapter.pdf, Page 3, Section: 2.3 Link State Routing]"
    )

    relevant_best = relevant.passages[0].score
    irrelevant_best = irrelevant.passages[0].score if irrelevant.passages else 0.0
    assert relevant_best > irrelevant_best, (
        "Semantic retrieval did not rank the OSPF passage above an unrelated query "
        f"(relevant={relevant_best:.3f}, irrelevant={irrelevant_best:.3f})"
    )

    # Exercise the real threshold path with a score derived from this run.
    strict = service.retrieve(
        "What is the boiling point of mercury?",
        top_k=4,
        min_score=min(0.99, irrelevant_best + 0.02),
    )
    assert strict.sufficient_evidence is False
    assert strict.passages == []
    assert strict.citations == []

    answer = service.ask("What algorithm does OSPF use to compute shortest paths?", top_k=3)
    assert answer.sufficient_evidence is True
    assert answer.answer is not None
    assert "Dijkstra" in answer.answer
    assert "[Source: Computer_Networks_Chapter.pdf, Page 3" in answer.answer


def test_real_gemini_document_isolation(live_service: Session, tmp_path: Path) -> None:
    if not NETWORKS_PDF.exists() or not DATA_STRUCTURES_PDF.exists():
        pytest.skip("Sample PDFs are missing; run scripts/generate_sample_pdfs.py")

    service = _service(live_service, tmp_path, min_score=0.0)
    networks_copy = tmp_path / NETWORKS_PDF.name
    structures_copy = tmp_path / DATA_STRUCTURES_PDF.name
    shutil.copy2(NETWORKS_PDF, networks_copy)
    shutil.copy2(DATA_STRUCTURES_PDF, structures_copy)

    networks = service.ingest_pdf(
        networks_copy, original_filename=NETWORKS_PDF.name, subject="Computer Networks"
    )
    structures = service.ingest_pdf(
        structures_copy,
        original_filename=DATA_STRUCTURES_PDF.name,
        subject="Data Structures",
    )

    networks_result = service.retrieve(
        "What is a binary search tree?",
        document_id=networks.document_id,
        top_k=5,
    )
    assert all(passage.document_id == networks.document_id for passage in networks_result.passages)
    assert all(passage.document_name == NETWORKS_PDF.name for passage in networks_result.passages)

    structures_result = service.retrieve(
        "What is a binary search tree?",
        document_id=structures.document_id,
        top_k=5,
    )
    assert structures_result.sufficient_evidence is True
    assert structures_result.passages
    assert all(
        passage.document_id == structures.document_id for passage in structures_result.passages
    )
    assert any(
        "binary search tree" in passage.text.lower() for passage in structures_result.passages
    )
