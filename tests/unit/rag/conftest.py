"""Fixtures for offline RAG unit tests.

All embeddings are deterministic test doubles. No Gemini call is made here.
"""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.config import PROJECT_ROOT, Settings
from app.db.session import get_session_factory, init_db
from app.rag.dependencies import get_rag_service
from app.rag.service import RAGService
from app.rag.vector_store import ChromaVectorStore
from tests.support.fakes import DeterministicEmbeddingProvider

SAMPLE_NETWORKS = PROJECT_ROOT / "sample_documents" / "networks" / "Computer_Networks_Chapter.pdf"
SAMPLE_DATA_STRUCTURES = (
    PROJECT_ROOT / "sample_documents" / "data_structures" / "Data_Structures_Chapter.pdf"
)


@pytest.fixture()
def db_session(test_settings: Settings) -> Iterator[Session]:
    init_db()
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def fake_embedder() -> DeterministicEmbeddingProvider:
    return DeterministicEmbeddingProvider()


@pytest.fixture()
def vector_store(test_settings: Settings) -> ChromaVectorStore:
    return ChromaVectorStore(
        settings=test_settings,
        persist_dir=test_settings.chroma_persist_dir / "tests",
        collection_name="test_materials",
    )


@pytest.fixture()
def rag_service(
    db_session: Session,
    test_settings: Settings,
    fake_embedder: DeterministicEmbeddingProvider,
    vector_store: ChromaVectorStore,
) -> RAGService:
    return RAGService(
        db_session,
        settings=test_settings,
        embedder=fake_embedder,
        vector_store=vector_store,
    )


@pytest.fixture()
def rag_client(
    client: TestClient,
    test_settings: Settings,
    fake_embedder: DeterministicEmbeddingProvider,
    vector_store: ChromaVectorStore,
) -> Iterator[TestClient]:
    def _override() -> Iterator[RAGService]:
        session = get_session_factory()()
        try:
            yield RAGService(
                session,
                settings=test_settings,
                embedder=fake_embedder,
                vector_store=vector_store,
            )
        finally:
            session.close()

    client.app.dependency_overrides[get_rag_service] = _override
    try:
        yield client
    finally:
        client.app.dependency_overrides.pop(get_rag_service, None)


@pytest.fixture()
def networks_pdf_copy(tmp_path: Path) -> Path:
    destination = tmp_path / SAMPLE_NETWORKS.name
    shutil.copy2(SAMPLE_NETWORKS, destination)
    return destination


@pytest.fixture()
def data_structures_pdf_copy(tmp_path: Path) -> Path:
    destination = tmp_path / SAMPLE_DATA_STRUCTURES.name
    shutil.copy2(SAMPLE_DATA_STRUCTURES, destination)
    return destination
