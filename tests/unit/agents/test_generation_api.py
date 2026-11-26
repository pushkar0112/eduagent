"""Unit tests for Generation API endpoints."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api.deps import get_db
from app.db.base import Base
from app.main import app
from app.models.document import Document
from app.models.generation import AgentExecutionRecord, GenerationRequest


@pytest.fixture
def test_client_and_db(test_settings, tmp_path):
    db_path = tmp_path / "test_gen.db"
    engine = create_engine(f"sqlite:///{db_path}")
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine)

    def override_get_db():
        session = TestingSession()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db

    session = TestingSession()
    # Insert a ready test document
    doc = Document(
        id="doc-test-456",
        original_filename="Networks_Chapter.pdf",
        stored_path=str(tmp_path / "Networks_Chapter.pdf"),
        sha256="fakehash123",
        page_count=5,
        chunk_count=10,
        status="ready",
    )
    session.add(doc)
    session.commit()
    session.close()

    client = TestClient(app)
    yield client, TestingSession

    app.dependency_overrides.clear()


def test_generation_preview_endpoint(test_client_and_db):
    client, Session = test_client_and_db
    res = client.post(
        "/api/generation/preview",
        json={
            "document_id": "doc-test-456",
            "chapter_topic": "Routing Algorithms",
            "mcq_count": 3,
            "descriptive_count": 2,
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["document_id"] == "doc-test-456"
    assert data["document_name"] == "Networks_Chapter.pdf"
    assert data["planned_mcq_count"] == 3


def test_generation_preview_document_not_found(test_client_and_db):
    client, _ = test_client_and_db
    res = client.post(
        "/api/generation/preview",
        json={
            "document_id": "non-existent-doc",
            "chapter_topic": "Routing Algorithms",
        },
    )
    assert res.status_code == 404


def test_get_generation_endpoints(test_client_and_db):
    client, Session = test_client_and_db
    session = Session()

    req = GenerationRequest(
        id="gen-req-123",
        document_id="doc-test-456",
        chapter_topic="Routing Algorithms",
        status="completed",
        notes_json={
            "chapter_title": "Routing",
            "chapter_summary": "Summary",
            "learning_objectives": [{"objective": "Learn OSPF", "taxonomy_level": "Understand"}],
            "topic_explanations": [],
            "important_definitions": {},
            "key_points": [],
            "citations": [],
            "unsupported_topics": [],
        },
        quiz_json={
            "quiz_title": "Routing Quiz",
            "questions": [],
            "total_questions": 0,
            "difficulty_distribution": {},
            "unsupported_topics_detected": [],
        },
        review_json={
            "overall_verdict": "APPROVED",
            "notes_accuracy_score": 1.0,
            "quiz_accuracy_score": 1.0,
            "question_reviews": [],
            "unsupported_claims": [],
            "missing_citations": [],
            "incorrect_answers": [],
            "contradictions": [],
            "revision_instructions": [],
            "escalation_recommendations": [],
        },
    )
    session.add(req)

    exec_record = AgentExecutionRecord(
        id="exec-1",
        request_id="gen-req-123",
        agent_name="Educational Content Analyst",
        task_name="analysis_task",
        status="completed",
        started_at=datetime.now(UTC),
        completed_at=datetime.now(UTC),
        duration_seconds=1.2,
    )
    session.add(exec_record)
    session.commit()
    session.close()

    # GET /api/generation/{request_id}
    res1 = client.get("/api/generation/gen-req-123")
    assert res1.status_code == 200
    assert res1.json()["status"] == "completed"
    assert res1.json()["study_notes"]["chapter_title"] == "Routing"

    # GET /api/generation/{request_id}/agents
    res2 = client.get("/api/generation/gen-req-123/agents")
    assert res2.status_code == 200
    assert len(res2.json()) == 1
    assert res2.json()[0]["agent_name"] == "Educational Content Analyst"

    # GET /api/generation/{request_id}/result
    res3 = client.get("/api/generation/gen-req-123/result")
    assert res3.status_code == 200
    assert res3.json()["review"]["overall_verdict"] == "APPROVED"
