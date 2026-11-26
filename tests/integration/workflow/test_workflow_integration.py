"""Integration tests for LangGraph workflow execution service and endpoints."""

from __future__ import annotations

import sqlite3
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.sqlite import SqliteSaver
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api.deps import get_db
from app.db.base import Base
from app.main import app
from app.models.document import Document
from app.workflow.service import WorkflowExecutionService


@pytest.fixture
def workflow_test_env(test_settings, tmp_path):
    db_path = tmp_path / "test_wf.db"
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
    doc = Document(
        id="doc-wf-101",
        original_filename="Operating_Systems.pdf",
        stored_path=str(tmp_path / "Operating_Systems.pdf"),
        sha256="fakehashos101",
        page_count=10,
        chunk_count=20,
        status="ready",
    )
    session.add(doc)
    session.commit()
    session.close()

    client = TestClient(app)
    yield client, TestingSession, tmp_path

    app.dependency_overrides.clear()


def test_workflow_state_endpoint(workflow_test_env):
    client, Session, tmp_path = workflow_test_env
    # Check non-existent returns 404
    res = client.get("/api/generation/non-existent-wf/workflow")
    assert res.status_code == 404


def test_workflow_execution_service_checkpointer_persistence(workflow_test_env):
    client, Session, tmp_path = workflow_test_env
    session = Session()

    mock_rag = MagicMock()
    mock_rag.retrieve.return_value = MagicMock(
        sufficient_evidence=False, reason="No match", passages=[], citations=[]
    )

    cp_path = tmp_path / "cp.sqlite"
    conn = sqlite3.connect(str(cp_path), check_same_thread=False)
    saver = SqliteSaver(conn)
    saver.setup()

    wf_service = WorkflowExecutionService(
        session,
        rag_service=mock_rag,
        checkpointer=saver,
    )

    # Run workflow for document
    resp = wf_service.run_generation_workflow(
        document_id="doc-wf-101",
        chapter_topic="Deadlocks",
        request_id="req-wf-persistence-1",
    )
    assert resp.status == "escalated"

    # Read state back via service
    state = wf_service.get_workflow_state("req-wf-persistence-1")
    assert state.request_id == "req-wf-persistence-1"
    assert state.workflow_status == "escalated"
    assert state.evidence_sufficient is False
    assert len(state.errors) > 0

    conn.close()
    session.close()
