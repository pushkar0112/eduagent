"""Unit tests for human approval schemas, database models, and service logic."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.db.base import Base
from app.models.approval import TeacherApproval
from app.models.document import Document
from app.models.generation import GenerationRequest
from app.schemas.approval import (
    ApprovalDecisionType,
    TeacherDecisionRequest,
)
from app.services.approval_service import ApprovalService


@pytest.fixture
def db_session() -> Session:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = session_factory()
    yield session
    session.close()
    engine.dispose()


def test_approval_decision_request_schema():
    """Verify strict validation of teacher decisions."""
    req_approve = TeacherDecisionRequest(decision=ApprovalDecisionType.APPROVE)
    assert req_approve.decision == "APPROVE"
    assert req_approve.comments is None

    req_reject = TeacherDecisionRequest(
        decision=ApprovalDecisionType.REJECT, comments="Inaccurate questions"
    )
    assert req_reject.decision == "REJECT"
    assert req_reject.comments == "Inaccurate questions"

    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        TeacherDecisionRequest(decision="UNKNOWN_CHOICE")  # type: ignore[arg-type]


def test_teacher_approval_model_persistence(db_session: Session):
    """Verify persisting TeacherApproval records with timestamps and relationships."""
    doc = Document(
        id="doc-1",
        original_filename="sample.pdf",
        stored_path="sample.pdf",
        sha256="hash123",
    )
    db_session.add(doc)

    gen_req = GenerationRequest(
        id="req-1",
        document_id="doc-1",
        chapter_topic="Networking",
        status="waiting_for_approval",
    )
    db_session.add(gen_req)
    db_session.commit()

    approval = TeacherApproval(
        id="appr-1",
        request_id="req-1",
        thread_id="req-1",
        teacher_id="teacher_smith",
        decision="APPROVE",
        comments="Looks good",
        decision_timestamp=datetime.now(UTC),
        revision_number=0,
    )
    db_session.add(approval)
    db_session.commit()

    saved = db_session.get(TeacherApproval, "appr-1")
    assert saved is not None
    assert saved.decision == "APPROVE"
    assert saved.teacher_id == "teacher_smith"
    assert saved.generation_request.chapter_topic == "Networking"


def test_approval_service_not_found(db_session: Session):
    """Verify service raises ValueError on nonexistent approval IDs."""
    service = ApprovalService(db_session)
    with pytest.raises(ValueError, match="not found"):
        service.get_approval_details("nonexistent-id")

    with pytest.raises(ValueError, match="not found"):
        service.submit_decision(
            "nonexistent-id",
            "teacher-1",
            TeacherDecisionRequest(decision=ApprovalDecisionType.APPROVE),
        )


def test_submit_decision_prevents_duplicate_when_not_waiting(db_session: Session):
    """Verify submitting decision raises ValueError if graph is not waiting for approval."""
    doc = Document(
        id="doc-2",
        original_filename="sample2.pdf",
        stored_path="sample2.pdf",
        sha256="hash456",
    )
    db_session.add(doc)

    gen_req = GenerationRequest(
        id="req-completed",
        document_id="doc-2",
        chapter_topic="Networking",
        status="completed",
    )
    db_session.add(gen_req)
    db_session.commit()

    service = ApprovalService(db_session)
    # Mock graph snapshot to return next = ()
    mock_snapshot = MagicMock()
    mock_snapshot.next = ()
    service.graph.get_state = MagicMock(return_value=mock_snapshot)

    with pytest.raises(ValueError, match="not awaiting teacher approval"):
        service.submit_decision(
            "req-completed",
            "teacher-1",
            TeacherDecisionRequest(decision=ApprovalDecisionType.APPROVE),
        )
