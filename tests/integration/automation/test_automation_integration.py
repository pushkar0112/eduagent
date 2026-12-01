"""Integration test for full end-to-end automation delivery and receipt verification."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from app.db.base import new_uuid
from app.db.session import get_db, init_db
from app.models.approval import TeacherApproval
from app.models.document import Document
from app.models.generation import GenerationRequest
from app.services.automation_service import AutomationService
from app.services.email_service import EmailService


def test_direct_delivery_and_receipt_verification_lifecycle(test_settings):
    init_db()
    db = next(get_db())
    try:
        doc_id = new_uuid()
        doc = Document(
            id=doc_id,
            original_filename="photosynthesis.pdf",
            stored_path="/tmp/photosynthesis.pdf",
            sha256=uuid.uuid4().hex,
            page_count=4,
            chunk_count=8,
        )
        db.add(doc)

        req_id = new_uuid()
        req = GenerationRequest(
            id=req_id,
            document_id=doc_id,
            chapter_topic="Plant Physiology & Calvin Cycle",
            status="completed",
            mcq_count=3,
            descriptive_count=2,
            difficulty="Medium",
            notes_json={
                "summary": "The Calvin cycle synthesizes hexose sugars from CO2 and water.",
                "learning_objectives": [
                    "Identify RuBisCO enzyme role",
                    "Trace carbon fixation phases",
                ],
            },
            quiz_json={
                "questions": [
                    {
                        "question": "Which enzyme fixes atmospheric carbon dioxide in the Calvin cycle?",
                        "options": ["RuBisCO", "PEP carboxylase", "ATP synthase", "Hexokinase"],
                        "correct_answer": "RuBisCO",
                        "explanation": "Ribulose-1,5-bisphosphate carboxylase-oxygenase catalyzes CO2 fixation.",
                    }
                ]
            },
            review_json={
                "citations": [
                    {"page_number": 3, "snippet": "RuBisCO is the world's most abundant enzyme."}
                ]
            },
            completed_at=datetime.now(UTC),
        )
        db.add(req)

        appr = TeacherApproval(
            id=new_uuid(),
            request_id=req_id,
            thread_id=req_id,
            teacher_id="Prof. Patil",
            decision="APPROVE",
            comments="Clear questions and accurate citations. Approved.",
            decision_timestamp=datetime.now(UTC),
            revision_number=0,
        )
        db.add(appr)
        db.commit()

        # Create service with simulated inbox mailbox verification for test environment
        email_service = EmailService()
        email_service.verify_inbox_receipt = (
            lambda correlation_token, expected_recipient=None, timeout_seconds=None, poll_interval=None: {  # type: ignore[method-assign]
                "verified": True,
                "verification_method": "IMAP_SEARCH",
                "received_at": datetime.now(UTC),
                "details": {
                    "subject": f"[EduAgent] Study Materials & Quiz: Plant Physiology & Calvin Cycle [{correlation_token}]",
                    "message_id": f"<{correlation_token}@smtp.gmail.com>",
                    "recipient": expected_recipient or "biology-class@eduagent.internal",
                },
            }
        )
        email_service.verify_inbox_receipt = (
            lambda correlation_token, expected_recipient=None, timeout_seconds=None, poll_interval=None: {  # type: ignore[method-assign]
                "verified": True,
                "verification_method": "IMAP_SEARCH",
                "received_at": datetime.now(UTC),
                "details": {
                    "subject": f"[EduAgent] Study Materials & Quiz: Plant Physiology & Calvin Cycle [{correlation_token}]",
                    "message_id": f"<{correlation_token}@smtp.gmail.com>",
                    "recipient": expected_recipient or "biology-class@eduagent.internal",
                },
            }
        )
        auto_service = AutomationService(db, email_service=email_service)

        # 1. Trigger delivery
        trigger_res = auto_service.trigger_delivery(
            request_id=req_id,
            recipient_email="biology-class@eduagent.internal",
        )
        assert trigger_res.status in ("PENDING", "TRIGGERED")
        execution_id = trigger_res.execution_id

        # 2. Run direct delivery and receipt verification
        delivery_report = auto_service.execute_direct_delivery_and_verification(
            execution_id=execution_id,
            timeout_seconds=5,
        )

        assert delivery_report["status"] == "RECEIPT_VERIFIED"
        assert delivery_report["send_result"]["status"] == "SENT"
        assert delivery_report["verification_result"]["verified"] is True

        # 3. Verify database records
        executions = auto_service.get_execution_status(req_id)
        assert len(executions) == 1
        exc = executions[0]
        assert exc.status == "RECEIPT_VERIFIED"
        assert exc.completed_at is not None
        assert len(exc.email_deliveries) == 1

        delivery_row = exc.email_deliveries[0]
        assert delivery_row.delivery_status == "RECEIPT_VERIFIED"
        assert delivery_row.received_at is not None
        assert "EDU-" in delivery_row.correlation_token
    finally:
        db.close()
