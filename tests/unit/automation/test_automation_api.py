"""Unit tests for n8n delivery automation, webhook triggers, content retrieval, and callbacks."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.db.base import new_uuid
from app.db.session import get_db, init_db
from app.models.approval import TeacherApproval
from app.models.document import Document
from app.models.generation import GenerationRequest


def _seed_completed_approved_request(decision: str = "APPROVE") -> tuple[str, str]:
    """Helper to create a document, generation request, and teacher approval."""
    init_db()
    db = next(get_db())
    try:
        doc_id = new_uuid()
        doc = Document(
            id=doc_id,
            original_filename="test_chapter.pdf",
            stored_path="/tmp/test_chapter.pdf",
            sha256=uuid.uuid4().hex,
            page_count=5,
            chunk_count=10,
        )
        db.add(doc)

        req_id = new_uuid()
        req = GenerationRequest(
            id=req_id,
            document_id=doc_id,
            chapter_topic="Photosynthesis & Cellular Respiration",
            status="completed" if decision == "APPROVE" else "rejected",
            mcq_count=2,
            descriptive_count=1,
            difficulty="Medium",
            notes_json={
                "summary": "Photosynthesis converts light into chemical energy.",
                "learning_objectives": ["Explain light reactions"],
            },
            quiz_json={
                "questions": [
                    {
                        "question": "What is the primary photosynthetic pigment?",
                        "options": ["Chlorophyll", "Carotenoid"],
                        "correct_answer": "Chlorophyll",
                    }
                ]
            },
            review_json={
                "citations": [
                    {"page_number": 2, "snippet": "Chlorophyll absorbs blue and red light."}
                ]
            },
            completed_at=datetime.now(UTC),
        )
        db.add(req)

        appr_id = new_uuid()
        appr = TeacherApproval(
            id=appr_id,
            request_id=req_id,
            thread_id=req_id,
            teacher_id="Prof. Sharma",
            decision=decision,
            comments="Approved for distribution."
            if decision == "APPROVE"
            else "Needs total rework.",
            decision_timestamp=datetime.now(UTC),
            revision_number=0,
        )
        db.add(appr)
        db.commit()
        return req_id, appr_id
    finally:
        db.close()


def test_approved_content_requires_n8n_secret(client: TestClient):
    req_id, _ = _seed_completed_approved_request("APPROVE")

    # Missing X-N8N-Secret
    resp = client.get(f"/api/automation/approved-content/{req_id}")
    assert resp.status_code in (401, 503)

    # Invalid secret
    resp = client.get(
        f"/api/automation/approved-content/{req_id}",
        headers={"X-N8N-Secret": "invalid-secret"},
    )
    assert resp.status_code in (401, 503)


def test_approved_content_retrieval_success(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("N8N_SHARED_SECRET", "super-secret-n8n-token")
    get_settings.cache_clear()

    req_id, _ = _seed_completed_approved_request("APPROVE")

    resp = client.get(
        f"/api/automation/approved-content/{req_id}",
        headers={"X-N8N-Secret": "super-secret-n8n-token"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["request_id"] == req_id
    assert data["approval_status"] == "approved"
    assert data["teacher_decision"] == "APPROVE"
    assert "Photosynthesis" in data["chapter_topic"]
    assert len(data["citations"]) > 0


def test_unapproved_content_retrieval_is_strictly_forbidden(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("N8N_SHARED_SECRET", "super-secret-n8n-token")
    get_settings.cache_clear()

    # Seed rejected request
    req_id, _ = _seed_completed_approved_request("REJECT")

    resp = client.get(
        f"/api/automation/approved-content/{req_id}",
        headers={"X-N8N-Secret": "super-secret-n8n-token"},
    )
    assert resp.status_code == 403
    assert (
        "rejected" in resp.json()["error"]["message"]
        or "Teacher decision is 'REJECT'" in resp.json()["error"]["message"]
    )


def test_trigger_delivery_flow_and_idempotency(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    settings = get_settings()
    teacher_key = settings.teacher_api_key.get_secret_value()
    req_id, _ = _seed_completed_approved_request("APPROVE")

    headers = {"X-Teacher-API-Key": teacher_key}
    payload = {
        "request_id": req_id,
        "recipient_email": "student1@example.com",
        "idempotency_key": f"test-key-{req_id}",
    }

    # First trigger
    resp1 = client.post("/api/automation/trigger-delivery", json=payload, headers=headers)
    assert resp1.status_code == 200
    res1_data = resp1.json()
    assert res1_data["status"] in ("PENDING", "TRIGGERED")
    execution_id = res1_data["execution_id"]

    # Duplicate call with same idempotency key
    resp2 = client.post("/api/automation/trigger-delivery", json=payload, headers=headers)
    assert resp2.status_code == 200
    res2_data = resp2.json()
    assert res2_data["execution_id"] == execution_id
    assert "already registered" in res2_data["message"]


def test_callbacks_lifecycle_transitions(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("N8N_SHARED_SECRET", "n8n-test-secret")
    get_settings.cache_clear()

    settings = get_settings()
    teacher_key = settings.teacher_api_key.get_secret_value()
    req_id, _ = _seed_completed_approved_request("APPROVE")

    # 1. Trigger delivery
    trigger_resp = client.post(
        "/api/automation/trigger-delivery",
        json={"request_id": req_id, "recipient_email": "student@school.edu"},
        headers={"X-Teacher-API-Key": teacher_key},
    )
    assert trigger_resp.status_code == 200
    execution_id = trigger_resp.json()["execution_id"]

    n8n_headers = {"X-N8N-Secret": "n8n-test-secret"}

    # 2. Callback: execution-started
    cb_start = {
        "event_type": "execution-started",
        "request_id": req_id,
        "execution_id": execution_id,
        "n8n_execution_id": "n8n-job-456",
    }
    r = client.post("/api/automation/callbacks", json=cb_start, headers=n8n_headers)
    assert r.status_code == 200
    assert r.json()["status"] == "RUNNING"

    # 3. Callback: email-sent
    cb_sent = {
        "event_type": "email-sent",
        "request_id": req_id,
        "execution_id": execution_id,
        "recipient_email": "student@school.edu",
        "correlation_token": "EDU-TOKEN-XYZ",
        "message_id": "<EDU-TOKEN-XYZ@smtp.local>",
    }
    r = client.post("/api/automation/callbacks", json=cb_sent, headers=n8n_headers)
    assert r.status_code == 200
    assert r.json()["status"] == "EMAIL_SENT"

    # 4. Callback: receipt-verified
    cb_verified = {
        "event_type": "receipt-verified",
        "request_id": req_id,
        "execution_id": execution_id,
        "correlation_token": "EDU-TOKEN-XYZ",
        "verification_method": "IMAP_SEARCH",
        "verification_details": {"mailbox": "INBOX", "subject_matched": True},
    }
    r = client.post("/api/automation/callbacks", json=cb_verified, headers=n8n_headers)
    assert r.status_code == 200
    assert r.json()["status"] == "RECEIPT_VERIFIED"

    # 5. Check status endpoint
    status_resp = client.get(
        f"/api/automation/status/{req_id}", headers={"X-Teacher-API-Key": teacher_key}
    )
    assert status_resp.status_code == 200
    status_data = status_resp.json()
    assert len(status_data) == 1
    assert status_data[0]["status"] == "RECEIPT_VERIFIED"
    assert len(status_data[0]["email_deliveries"]) == 1
    assert status_data[0]["email_deliveries"][0]["delivery_status"] == "RECEIPT_VERIFIED"
    assert status_data[0]["email_deliveries"][0]["verification_method"] == "IMAP_SEARCH"
