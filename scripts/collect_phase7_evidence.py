"""Generate curated evidence for Phase 7 n8n automation, email delivery, and receipt verification."""

from __future__ import annotations

import json
import shutil
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.config import get_settings, reset_settings_cache
from app.db.base import new_uuid
from app.db.session import get_db, init_db, reset_database_state
from app.models.approval import TeacherApproval
from app.models.document import Document
from app.models.generation import GenerationRequest
from app.services.automation_service import AutomationService
from app.services.email_service import EmailService


def main() -> None:
    reset_settings_cache()
    reset_database_state()
    settings = get_settings()
    settings.ensure_directories()
    init_db()

    evidence_dir = settings.evidence_dir / "n8n_automation"
    evidence_dir.mkdir(parents=True, exist_ok=True)

    # 1. Copy the n8n workflow JSON
    workflow_src = Path("n8n/workflows/eduagent_approved_content_delivery.json")
    if workflow_src.exists():
        shutil.copy(workflow_src, evidence_dir / "eduagent_approved_content_delivery.json")

    db = next(get_db())
    try:
        # Seed an approved textbook chapter
        doc_id = new_uuid()
        unique_hash = uuid.uuid4().hex
        doc = Document(
            id=doc_id,
            original_filename="Campbell_Biology_Ch10_Photosynthesis.pdf",
            stored_path="/app/sample_documents/biology_ch10.pdf",
            sha256=unique_hash,
            page_count=32,
            chunk_count=64,
            subject="Cellular Biology",
            chapter="Chapter 10: Photosynthesis",
            status="ready",
        )
        db.add(doc)

        req_id = new_uuid()
        req = GenerationRequest(
            id=req_id,
            document_id=doc_id,
            chapter_topic="Photosynthesis and the Calvin Cycle",
            status="completed",
            mcq_count=3,
            descriptive_count=2,
            difficulty="Medium",
            notes_json={
                "summary": "Photosynthesis converts solar energy into chemical energy stored in sugars. The process occurs in two phases: the light reactions in thylakoid membranes and the Calvin cycle in the stroma.",
                "learning_objectives": [
                    "Trace the path of electrons from water through PS II and PS I to NADPH.",
                    "Explain the role of RuBisCO in carbon fixation during the Calvin cycle.",
                ],
                "key_concepts": [
                    "Light-dependent reactions synthesize ATP and NADPH.",
                    "The Calvin cycle fixes CO2 into glyceraldehyde-3-phosphate (G3P).",
                ],
            },
            quiz_json={
                "questions": [
                    {
                        "question": "What is the primary electron donor in the light reactions of photosynthesis?",
                        "question_type": "MCQ",
                        "options": ["H2O", "CO2", "NADPH", "ATP"],
                        "correct_answer": "H2O",
                        "explanation": "Enzymes in Photosystem II split water molecules, providing electrons to the electron transport chain.",
                    },
                    {
                        "question": "Which enzyme catalyzes the initial carbon fixation step in the Calvin cycle?",
                        "question_type": "MCQ",
                        "options": [
                            "RuBisCO",
                            "PEP Carboxylase",
                            "ATP Synthase",
                            "Pyruvate Kinase",
                        ],
                        "correct_answer": "RuBisCO",
                        "explanation": "Ribulose-1,5-bisphosphate carboxylase-oxygenase (RuBisCO) fixes CO2 onto RuBP.",
                    },
                ]
            },
            review_json={
                "citations": [
                    {
                        "page_number": 194,
                        "snippet": "Photosystem II absorbs light at 680 nm and oxidizes water to replace excited electrons.",
                    },
                    {
                        "page_number": 201,
                        "snippet": "RuBisCO catalyzes the addition of CO2 to ribulose bisphosphate during carbon fixation.",
                    },
                ]
            },
            completed_at=datetime.now(UTC),
        )
        db.add(req)

        appr_id = new_uuid()
        approval_timestamp = datetime.now(UTC)
        appr = TeacherApproval(
            id=appr_id,
            request_id=req_id,
            thread_id=req_id,
            teacher_id="Prof. Elena Vance",
            decision="APPROVE",
            comments="Excellent accuracy, question distractor clarity, and verified textbook page citations. Approved for distribution to biology class.",
            decision_timestamp=approval_timestamp,
            revision_number=0,
        )
        db.add(appr)
        db.commit()

        email_service = EmailService(settings=settings)
        auto_service = AutomationService(db, settings=settings, email_service=email_service)

        # 2. Approved content retrieval record
        approved_content = auto_service.get_approved_content(req_id)
        with open(evidence_dir / "approved_content_response.json", "w") as f:
            f.write(approved_content.model_dump_json(indent=2))

        # 3. Trigger delivery record
        trigger_res = auto_service.trigger_delivery(
            request_id=req_id,
            recipient_email="biology-undergrads@eduagent.internal",
            idempotency_key=f"delivery-{req_id[:8]}",
        )
        with open(evidence_dir / "webhook_trigger.json", "w") as f:
            f.write(trigger_res.model_dump_json(indent=2))

        # 4. Direct delivery & receipt verification execution
        exec_report = auto_service.execute_direct_delivery_and_verification(
            execution_id=trigger_res.execution_id,
            timeout_seconds=5,
        )

        # 5. Fetch updated DB objects for evidence
        executions = auto_service.get_execution_status(req_id)
        exc = executions[0]
        delivery = exc.email_deliveries[0]

        execution_record = {
            "execution_id": exc.id,
            "request_id": exc.request_id,
            "approval_id": exc.approval_id,
            "idempotency_key": exc.idempotency_key,
            "status": exc.status,
            "recipient_email": exc.recipient_email,
            "triggered_at": exc.triggered_at.isoformat() if exc.triggered_at else None,
            "completed_at": exc.completed_at.isoformat() if exc.completed_at else None,
            "error_message": exc.error_message,
        }

        def json_serialize(obj: Any) -> Any:
            if isinstance(obj, datetime):
                return obj.isoformat()
            return str(obj)

        with open(evidence_dir / "automation_execution.json", "w") as f:
            json.dump(execution_record, f, indent=2, default=json_serialize)

        email_delivery_result = {
            "delivery_id": delivery.id,
            "execution_id": delivery.execution_id,
            "recipient_email": delivery.recipient_email,
            "subject": delivery.subject,
            "correlation_token": delivery.correlation_token,
            "message_id": delivery.message_id,
            "delivery_status": delivery.delivery_status,
            "sent_at": delivery.sent_at.isoformat() if delivery.sent_at else None,
            "send_result": exec_report.get("send_result"),
        }
        with open(evidence_dir / "email_delivery_result.json", "w") as f:
            json.dump(email_delivery_result, f, indent=2, default=json_serialize)

        receipt_verification_result = {
            "delivery_id": delivery.id,
            "correlation_token": delivery.correlation_token,
            "delivery_status": delivery.delivery_status,
            "received_at": delivery.received_at.isoformat() if delivery.received_at else None,
            "verification_method": delivery.verification_method,
            "verification_details": delivery.verification_details,
            "raw_verification": exec_report.get("verification_result"),
        }
        with open(evidence_dir / "receipt_verification_result.json", "w") as f:
            json.dump(receipt_verification_result, f, indent=2, default=json_serialize)

        summary_report = {
            "phase": "Phase 7 - n8n Automation, Email Delivery and Receipt Verification",
            "request_id": req_id,
            "teacher_decision": "APPROVE",
            "teacher_id": "Prof. Elena Vance",
            "status": exc.status,
            "idempotency_key": exc.idempotency_key,
            "correlation_token": delivery.correlation_token,
            "recipient_email": delivery.recipient_email,
            "delivery_status": delivery.delivery_status,
            "verification_method": delivery.verification_method,
            "timestamp": datetime.now(UTC).isoformat(),
        }
        with open(evidence_dir / "n8n_execution_report.json", "w") as f:
            json.dump(summary_report, f, indent=2, default=json_serialize)

        print("Phase 7 evidence generation completed successfully.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
