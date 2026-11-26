"""Audit test script verifying security gates, authorization policies, and state transitions."""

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


def _seed_request_with_state(
    status: str,
    decision: str | None = None,
    review_verdict: str | None = None,
) -> tuple[str, str]:
    init_db()
    db = next(get_db())
    try:
        doc_id = new_uuid()
        doc = Document(
            id=doc_id,
            original_filename="security_audit.pdf",
            stored_path="/tmp/security_audit.pdf",
            sha256=uuid.uuid4().hex,
            page_count=2,
            chunk_count=4,
        )
        db.add(doc)

        req_id = new_uuid()
        req = GenerationRequest(
            id=req_id,
            document_id=doc_id,
            chapter_topic="Information Security & Gateways",
            status=status,
            mcq_count=2,
            descriptive_count=1,
            difficulty="Medium",
            notes_json={"summary": "Security gate evaluation."},
            quiz_json={
                "questions": [
                    {"question": "Is unapproved delivery allowed?", "correct_answer": "No"}
                ]
            },
            review_json={
                "verdict": review_verdict or "APPROVED",
                "citations": [{"page_number": 1, "snippet": "Gate check."}],
            },
            completed_at=datetime.now(UTC) if status == "completed" else None,
        )
        db.add(req)

        appr_id = ""
        if decision:
            appr_id = new_uuid()
            appr = TeacherApproval(
                id=appr_id,
                request_id=req_id,
                thread_id=req_id,
                teacher_id="Prof. Auditor",
                decision=decision,
                comments=f"Decision {decision}",
                decision_timestamp=datetime.now(UTC),
                revision_number=0,
            )
            db.add(appr)

        db.commit()
        return req_id, appr_id
    finally:
        db.close()


def test_audit_all_security_gate_variants(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("N8N_SHARED_SECRET", "audit-n8n-secret")
    get_settings.cache_clear()
    headers = {"X-N8N-Secret": "audit-n8n-secret"}

    # 1. APPROVED and completed content: ALLOWED (200)
    req_approved, _ = _seed_request_with_state("completed", decision="APPROVE")
    r = client.get(f"/api/automation/approved-content/{req_approved}", headers=headers)
    assert r.status_code == 200
    assert r.json()["teacher_decision"] == "APPROVE"

    # 2. PENDING approval: REJECTED (403)
    req_pending, _ = _seed_request_with_state("waiting_for_approval", decision=None)
    r = client.get(f"/api/automation/approved-content/{req_pending}", headers=headers)
    assert r.status_code == 403

    # 3. REJECTED approval: REJECTED (403)
    req_rejected, _ = _seed_request_with_state("completed", decision="REJECT")
    r = client.get(f"/api/automation/approved-content/{req_rejected}", headers=headers)
    assert r.status_code == 403

    # 4. REQUEST_REVISION: REJECTED (403)
    req_revision, _ = _seed_request_with_state("completed", decision="REQUEST_REVISION")
    r = client.get(f"/api/automation/approved-content/{req_revision}", headers=headers)
    assert r.status_code == 403

    # 5. ESCALATED: REJECTED (403)
    req_escalated, _ = _seed_request_with_state("completed", decision="ESCALATED")
    r = client.get(f"/api/automation/approved-content/{req_escalated}", headers=headers)
    assert r.status_code == 403

    # 6. Invalid n8n secret: REJECTED (401)
    r = client.get(
        f"/api/automation/approved-content/{req_approved}", headers={"X-N8N-Secret": "wrong-secret"}
    )
    assert r.status_code == 401

    # 7. Missing secret: REJECTED (401)
    r = client.get(f"/api/automation/approved-content/{req_approved}")
    assert r.status_code == 401
