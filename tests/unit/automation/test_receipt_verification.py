"""Unit tests for mailbox receipt verification endpoint, recipient matching, and timeout handling."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.db.base import new_uuid
from app.db.session import get_db, init_db
from app.models.approval import TeacherApproval
from app.models.automation import AutomationExecution, EmailDelivery
from app.models.document import Document
from app.models.generation import GenerationRequest
from app.services.automation_service import AutomationService
from app.services.email_service import EmailService


def _setup_seeded_delivery(recipient_email: str = "student@school.edu") -> tuple[str, str, str]:
    """Helper to set up execution and delivery record."""
    init_db()
    db = next(get_db())
    try:
        doc_id = new_uuid()
        doc = Document(
            id=doc_id,
            original_filename="receipt_test.pdf",
            stored_path="/tmp/receipt_test.pdf",
            sha256=uuid.uuid4().hex,
            page_count=2,
            chunk_count=4,
        )
        db.add(doc)

        req_id = new_uuid()
        req = GenerationRequest(
            id=req_id,
            document_id=doc_id,
            chapter_topic="Photosynthesis",
            status="completed",
            mcq_count=2,
            descriptive_count=1,
            difficulty="Medium",
            notes_json={"summary": "Notes"},
            quiz_json={"questions": []},
            review_json={"citations": []},
            completed_at=datetime.now(UTC),
        )
        db.add(req)

        appr_id = new_uuid()
        appr = TeacherApproval(
            id=appr_id,
            request_id=req_id,
            thread_id=req_id,
            teacher_id="Prof. Patil",
            decision="APPROVE",
            comments="Approved",
            decision_timestamp=datetime.now(UTC),
            revision_number=0,
        )
        db.add(appr)

        exec_id = new_uuid()
        corr_token = f"EDU-{req_id[:8]}-TESTCORR"
        execution = AutomationExecution(
            id=exec_id,
            request_id=req_id,
            approval_id=appr_id,
            idempotency_key=f"{req_id}:{recipient_email}",
            status="EMAIL_SENT",
            recipient_email=recipient_email,
            triggered_at=datetime.now(UTC),
        )
        db.add(execution)

        delivery = EmailDelivery(
            id=new_uuid(),
            execution_id=exec_id,
            recipient_email=recipient_email,
            subject=f"EduAgent Study Materials [{corr_token}]",
            correlation_token=corr_token,
            message_id=f"<{corr_token}@test.local>",
            delivery_status="SENT",
            sent_at=datetime.now(UTC),
        )
        db.add(delivery)
        db.commit()
        return req_id, exec_id, corr_token
    finally:
        db.close()


def test_verify_receipt_not_found_returns_false_and_does_not_mark_verified(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("N8N_SHARED_SECRET", "test-secret")
    get_settings.cache_clear()

    _, exec_id, corr_token = _setup_seeded_delivery("student@school.edu")

    # Mock EmailService.verify_inbox_receipt to return not found
    mock_email = MagicMock(spec=EmailService)
    mock_email.verify_inbox_receipt.return_value = {
        "verified": False,
        "verification_method": "IMAP_SEARCH",
        "received_at": None,
        "details": {"error": "Message with correlation token not found"},
    }

    from app.services.automation_service import AutomationService

    orig_init = AutomationService.__init__

    def patched_init(self, session, **kwargs):
        orig_init(self, session, **kwargs)
        self.email_service = mock_email

    monkeypatch.setattr(AutomationService, "__init__", patched_init)

    resp = client.post(
        "/api/automation/verify-receipt",
        json={"execution_id": exec_id, "correlation_token": corr_token, "timeout_seconds": 2},
        headers={"X-N8N-Secret": "test-secret"},
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["verified"] is False
    assert "not verified" in data["message"].lower()

    # Verify database state remains unverified
    db = next(get_db())
    try:
        exc = db.get(AutomationExecution, exec_id)
        assert exc is not None
        assert exc.status != "RECEIPT_VERIFIED"
    finally:
        db.close()


def test_verify_receipt_success_marks_database_verified(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("N8N_SHARED_SECRET", "test-secret")
    get_settings.cache_clear()

    _, exec_id, corr_token = _setup_seeded_delivery("student@school.edu")

    mock_email = MagicMock(spec=EmailService)
    now = datetime.now(UTC)
    real_msg_id = f"<{corr_token}@mail.google.com>"
    mock_email.verify_inbox_receipt.return_value = {
        "verified": True,
        "verification_method": "IMAP_SEARCH",
        "received_at": now,
        "details": {
            "subject": f"EduAgent [ {corr_token} ]",
            "message_id": real_msg_id,
            "recipient": "student@school.edu",
        },
    }

    orig_init = AutomationService.__init__

    def patched_init(self, session, **kwargs):
        orig_init(self, session, **kwargs)
        self.email_service = mock_email

    monkeypatch.setattr(AutomationService, "__init__", patched_init)

    resp = client.post(
        "/api/automation/verify-receipt",
        json={"execution_id": exec_id, "correlation_token": corr_token, "timeout_seconds": 2},
        headers={"X-N8N-Secret": "test-secret"},
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["verified"] is True
    assert data["message_id"] == real_msg_id
    assert data["recipient_email"] == "student@school.edu"

    # Confirm database transition
    db = next(get_db())
    try:
        exc = db.get(AutomationExecution, exec_id)
        assert exc is not None
        assert exc.status == "RECEIPT_VERIFIED"
        assert exc.completed_at is not None
        delivery = exc.email_deliveries[0]
        assert delivery.delivery_status == "RECEIPT_VERIFIED"
        assert delivery.message_id == real_msg_id
    finally:
        db.close()


def test_verify_receipt_mismatched_recipient_is_rejected(
    test_settings, monkeypatch: pytest.MonkeyPatch
):
    email_service = EmailService(settings=test_settings)

    # 1. When imap is unconfigured, verify_inbox_receipt returns verified=false with IMAP_NOT_CONFIGURED
    res = email_service.verify_inbox_receipt(
        correlation_token="TOKEN123",
        expected_recipient="expected@school.edu",
    )
    assert res["verified"] is False
    assert res["verification_method"] == "IMAP_NOT_CONFIGURED"

    # 2. When IMAP is configured and finds token but recipient mismatches, reject with verified=False
    monkeypatch.setenv("IMAP_USERNAME", "inbox@school.edu")
    monkeypatch.setenv("IMAP_PASSWORD", "app-pass")
    from app.config import reset_settings_cache

    reset_settings_cache()
    configured_service = EmailService(settings=get_settings())

    raw_email = (
        b"From: sender@school.edu\r\n"
        b"To: someone-else@school.edu\r\n"
        b"Subject: [EduAgent] Study Materials [TOKEN123]\r\n"
        b"Message-ID: <real-123@mail.gmail.com>\r\n"
        b"\r\nBody"
    )
    from unittest.mock import MagicMock

    fake_imap = MagicMock()
    fake_imap.login.return_value = ("OK", [b"Logged in"])
    fake_imap.select.return_value = ("OK", [b"1"])
    fake_imap.search.return_value = ("OK", [b"1"])
    fake_imap.fetch.return_value = ("OK", [(b"1 (RFC822)", raw_email)])

    monkeypatch.setattr("imaplib.IMAP4_SSL", lambda *args, **kwargs: fake_imap)
    mismatch_res = configured_service.verify_inbox_receipt(
        correlation_token="TOKEN123",
        expected_recipient="expected@school.edu",
        timeout_seconds=2,
    )
    assert mismatch_res["verified"] is False
    assert "mismatch" in mismatch_res["details"]["error"].lower()


def test_duplicate_verification_does_not_send_duplicate_emails(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("N8N_SHARED_SECRET", "test-secret")
    get_settings.cache_clear()

    _, exec_id, corr_token = _setup_seeded_delivery("student@school.edu")

    mock_send = MagicMock()
    mock_email = MagicMock(spec=EmailService)
    mock_email.send_study_materials = mock_send
    mock_email.verify_inbox_receipt.return_value = {
        "verified": True,
        "verification_method": "IMAP_SEARCH",
        "received_at": datetime.now(UTC),
        "details": {"subject": "Test", "message_id": "<123@mail>"},
    }

    orig_init = AutomationService.__init__

    def patched_init(self, session, **kwargs):
        orig_init(self, session, **kwargs)
        self.email_service = mock_email

    monkeypatch.setattr(AutomationService, "__init__", patched_init)

    # Call verify-receipt twice
    client.post(
        "/api/automation/verify-receipt",
        json={"execution_id": exec_id, "correlation_token": corr_token},
        headers={"X-N8N-Secret": "test-secret"},
    )
    client.post(
        "/api/automation/verify-receipt",
        json={"execution_id": exec_id, "correlation_token": corr_token},
        headers={"X-N8N-Secret": "test-secret"},
    )

    # Assert that verification NEVER calls send_study_materials
    mock_send.assert_not_called()
