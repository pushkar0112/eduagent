"""Service orchestrating n8n automation triggers, webhook delivery, callbacks, and status tracking."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.base import new_uuid
from app.logging_config import get_logger
from app.models.approval import TeacherApproval
from app.models.automation import AutomationExecution, EmailDelivery
from app.models.generation import GenerationRequest
from app.schemas.automation import (
    ApprovedContentResponse,
    AutomationCallbackEventType,
    AutomationCallbackRequest,
    AutomationStatus,
    DeliveryStatus,
    TriggerDeliveryResponse,
)
from app.services.email_service import EmailService, generate_correlation_token

logger = get_logger(__name__)


class AutomationService:
    """Manages the full lifecycle of teacher-approved content delivery via n8n and email."""

    def __init__(
        self,
        session: Session,
        *,
        settings: Settings | None = None,
        email_service: EmailService | None = None,
    ) -> None:
        self.session = session
        self.settings = settings or get_settings()
        self.email_service = email_service or EmailService(self.settings)

    def get_approved_content(self, request_id: str) -> ApprovedContentResponse:
        """Fetch strictly approved content for delivery.

        CORE POLICY: Content that is not human approved with 'APPROVE' will raise ValueError
        (translating to 403/422 at the API layer).
        """
        req = self.session.get(GenerationRequest, request_id)
        if not req:
            raise ValueError(f"Generation request '{request_id}' not found.")

        # Check generation request status
        if req.status != "completed":
            raise ValueError(
                f"Generation request '{request_id}' is in status '{req.status}', not completed."
            )

        # Check latest teacher approval
        stmt = (
            select(TeacherApproval)
            .where(TeacherApproval.request_id == request_id)
            .order_by(TeacherApproval.created_at.desc())
        )
        latest_approval = self.session.scalars(stmt).first()

        if not latest_approval:
            raise ValueError(
                f"Request '{request_id}' has no teacher approval record. Automated delivery is forbidden."
            )

        if latest_approval.decision != "APPROVE":
            raise ValueError(
                f"Content cannot be retrieved for delivery: Teacher decision is '{latest_approval.decision}', not 'APPROVE'."
            )

        # Extract citations from review_json, notes_json, or quiz_json and normalize to list[dict]
        raw_citations: list[Any] = []
        if req.review_json and isinstance(req.review_json, dict):
            raw_citations = (
                req.review_json.get("citations") or req.review_json.get("verified_citations") or []
            )
        if not raw_citations and req.notes_json and isinstance(req.notes_json, dict):
            raw_citations = list(req.notes_json.get("citations", []))
            if not raw_citations:
                for topic in req.notes_json.get("topic_explanations", []):
                    if isinstance(topic, dict):
                        raw_citations.extend(topic.get("citations", []))
        if not raw_citations and req.quiz_json and isinstance(req.quiz_json, dict):
            for q in req.quiz_json.get("questions", []):
                if isinstance(q, dict):
                    raw_citations.extend(q.get("citations", []))

        citations: list[dict[str, Any]] = []
        seen_citations: set[str] = set()
        for item in raw_citations:
            if isinstance(item, dict):
                key = str(item.get("citation") or item)
                if key not in seen_citations:
                    seen_citations.add(key)
                    citations.append(item)
            elif isinstance(item, str) and item.strip():
                text_val = item.strip()
                if text_val not in seen_citations:
                    seen_citations.add(text_val)
                    citations.append({"citation": text_val})

        return ApprovedContentResponse(
            request_id=req.id,
            document_id=req.document_id,
            chapter_topic=req.chapter_topic,
            approval_status="approved",
            teacher_decision=latest_approval.decision,
            teacher_id=latest_approval.teacher_id,
            approved_at=latest_approval.decision_timestamp,
            teacher_comments=latest_approval.comments,
            study_notes=req.notes_json or {},
            quiz=req.quiz_json or {},
            citations=citations,
            metadata={
                "mcq_count": req.mcq_count,
                "descriptive_count": req.descriptive_count,
                "difficulty": req.difficulty,
                "approval_id": latest_approval.id,
            },
        )

    def trigger_delivery(
        self,
        request_id: str,
        recipient_email: str,
        idempotency_key: str | None = None,
    ) -> TriggerDeliveryResponse:
        """Initiate delivery automation for an approved request.

        Enforces idempotency, verifies approval, creates an AutomationExecution,
        and posts to the n8n webhook (or prepares background delivery).
        """
        # Validate recipient email explicitly (never allow missing or unsafe fallback address)
        clean_recipient = (recipient_email or "").strip()
        if not clean_recipient or clean_recipient.lower() == "student@example.com":
            raise ValueError(
                "Missing or unsafe recipient email configuration; automated delivery blocked."
            )

        # Validate approved content existence first
        approved_content = self.get_approved_content(request_id)

        key = idempotency_key or f"{request_id}:{clean_recipient}"

        # Check existing execution with this idempotency key
        stmt = select(AutomationExecution).where(AutomationExecution.idempotency_key == key)
        existing = self.session.scalars(stmt).first()
        if existing:
            logger.info(
                "Idempotent request: execution %s already exists for key %s", existing.id, key
            )
            return TriggerDeliveryResponse(
                execution_id=existing.id,
                request_id=existing.request_id,
                status=AutomationStatus(existing.status),
                recipient_email=existing.recipient_email or recipient_email,
                idempotency_key=existing.idempotency_key,
                triggered_at=existing.triggered_at or existing.created_at,
                message=f"Delivery already registered (status: {existing.status}).",
            )

        latest_approval_stmt = (
            select(TeacherApproval)
            .where(TeacherApproval.request_id == request_id)
            .order_by(TeacherApproval.created_at.desc())
        )
        latest_approval = self.session.scalars(latest_approval_stmt).first()

        now = datetime.now(UTC)
        execution = AutomationExecution(
            id=new_uuid(),
            request_id=request_id,
            approval_id=latest_approval.id if latest_approval else None,
            idempotency_key=key,
            status=AutomationStatus.PENDING.value,
            recipient_email=recipient_email,
            triggered_at=now,
        )
        self.session.add(execution)
        self.session.commit()

        # If n8n webhook URL is configured, trigger it asynchronously / via HTTP POST
        if self.settings.n8n_webhook_url:
            headers = {"Content-Type": "application/json"}
            if self.settings.n8n_shared_secret:
                headers["X-N8N-Secret"] = self.settings.n8n_shared_secret.get_secret_value()

            payload = {
                "request_id": request_id,
                "execution_id": execution.id,
                "recipient_email": recipient_email,
                "chapter_topic": approved_content.chapter_topic,
                "approval_id": latest_approval.id if latest_approval else "",
                "timestamp": now.isoformat(),
            }

            try:
                with httpx.Client(timeout=10.0) as client:
                    resp = client.post(self.settings.n8n_webhook_url, json=payload, headers=headers)
                    if resp.status_code in (200, 201, 202):
                        execution.status = AutomationStatus.TRIGGERED.value
                        logger.info(
                            "Successfully posted to n8n webhook: %s", self.settings.n8n_webhook_url
                        )
                    else:
                        msg = f"n8n webhook returned HTTP {resp.status_code}: {resp.text[:300]}"
                        logger.warning(msg)
                        execution.status = AutomationStatus.FAILED.value
                        execution.error_message = msg
                        execution.completed_at = datetime.now(UTC)
            except Exception as e:
                msg = f"Could not reach n8n webhook ({self.settings.n8n_webhook_url}): {e}"
                logger.warning(msg)
                execution.status = AutomationStatus.FAILED.value
                execution.error_message = msg
                execution.completed_at = datetime.now(UTC)
        else:
            # Direct internal delivery trigger
            execution.status = AutomationStatus.TRIGGERED.value

        self.session.commit()

        return TriggerDeliveryResponse(
            execution_id=execution.id,
            request_id=execution.request_id,
            status=AutomationStatus(execution.status),
            recipient_email=clean_recipient,
            idempotency_key=key,
            triggered_at=now,
            message=(
                "Automation delivery triggered successfully."
                if execution.status != AutomationStatus.FAILED.value
                else f"Automation webhook failed: {execution.error_message}"
            ),
        )

    def handle_callback(self, payload: AutomationCallbackRequest) -> AutomationStatus:
        """Process lifecycle callbacks from n8n or background delivery workers."""
        execution = self.session.get(AutomationExecution, payload.execution_id)
        if not execution:
            raise ValueError(f"Automation execution '{payload.execution_id}' not found.")

        now = datetime.now(UTC)

        if payload.event_type == AutomationCallbackEventType.EXECUTION_STARTED:
            execution.status = AutomationStatus.RUNNING.value
            if payload.n8n_execution_id:
                execution.n8n_execution_id = payload.n8n_execution_id

        elif payload.event_type == AutomationCallbackEventType.EMAIL_SENT:
            execution.status = AutomationStatus.EMAIL_SENT.value
            if payload.n8n_execution_id:
                execution.n8n_execution_id = payload.n8n_execution_id

            # Create or update EmailDelivery record
            recipient = payload.recipient_email or execution.recipient_email
            if not recipient or recipient.lower() == "student@example.com":
                raise ValueError("Missing or unsafe recipient email in callback payload.")
            corr_token = payload.correlation_token or generate_correlation_token(
                execution.request_id
            )
            delivery = EmailDelivery(
                id=new_uuid(),
                execution_id=execution.id,
                recipient_email=recipient,
                subject=f"EduAgent Study Materials: {execution.request_id}",
                correlation_token=corr_token,
                message_id=payload.message_id,
                delivery_status=DeliveryStatus.SENT.value,
                sent_at=now,
            )
            self.session.add(delivery)

        if payload.event_type == AutomationCallbackEventType.RECEIPT_VERIFIED:
            execution.status = AutomationStatus.RECEIPT_VERIFIED.value
            execution.completed_at = now

            # Find matching delivery record
            stmt = (
                select(EmailDelivery)
                .where(EmailDelivery.execution_id == execution.id)
                .order_by(EmailDelivery.created_at.desc())
            )
            delivery = self.session.scalars(stmt).first()
            if delivery:
                delivery.delivery_status = DeliveryStatus.RECEIPT_VERIFIED.value
                delivery.received_at = now
                if payload.message_id:
                    delivery.message_id = payload.message_id
                delivery.verification_method = payload.verification_method or "IMAP_SEARCH"
                delivery.verification_details = payload.verification_details or {}

        elif payload.event_type == AutomationCallbackEventType.EXECUTION_FAILED:
            execution.status = AutomationStatus.FAILED.value
            execution.completed_at = now
            execution.error_message = payload.error_message or "Execution failed without detail."

        self.session.commit()
        return AutomationStatus(execution.status)

    def verify_inbox_receipt(
        self,
        execution_id: str,
        correlation_token: str,
        timeout_seconds: int = 5,
    ) -> dict[str, Any]:
        """Search the mailbox for correlation token and recipient, verifying true receipt."""
        clean_token = (correlation_token or "").strip()
        if not clean_token:
            raise ValueError("Correlation token is required for receipt verification.")

        execution = self.session.get(AutomationExecution, execution_id)
        if not execution:
            raise ValueError(f"Automation execution '{execution_id}' not found.")

        recipient = execution.recipient_email

        # Call real email service IMAP search
        res = self.email_service.verify_inbox_receipt(
            correlation_token=clean_token,
            expected_recipient=recipient,
            timeout_seconds=timeout_seconds,
        )

        verified = bool(res.get("verified"))
        now = datetime.now(UTC)

        # Retrieve latest delivery record
        stmt = (
            select(EmailDelivery)
            .where(EmailDelivery.execution_id == execution.id)
            .order_by(EmailDelivery.created_at.desc())
        )
        delivery = self.session.scalars(stmt).first()

        if verified:
            execution.status = AutomationStatus.RECEIPT_VERIFIED.value
            execution.completed_at = now
            if delivery:
                delivery.delivery_status = DeliveryStatus.RECEIPT_VERIFIED.value
                delivery.received_at = res.get("received_at", now)
                delivery.verification_method = res.get("verification_method", "IMAP_SEARCH")
                delivery.verification_details = res.get("details", {})
                if res.get("details", {}).get("message_id"):
                    delivery.message_id = res["details"]["message_id"]
        else:
            if delivery:
                delivery.verification_details = res.get("details", {})

        self.session.commit()

        details = res.get("details", {})
        return {
            "verified": verified,
            "execution_id": execution.id,
            "correlation_token": correlation_token,
            "recipient_email": recipient,
            "message_id": details.get("message_id") if isinstance(details, dict) else None,
            "subject": details.get("subject") if isinstance(details, dict) else None,
            "received_at": res.get("received_at"),
            "verification_method": res.get("verification_method", "IMAP_SEARCH"),
            "verification_details": details if isinstance(details, dict) else {},
            "message": "Mailbox receipt verified successfully."
            if verified
            else f"Receipt not verified: {details.get('error', 'Message not found in inbox')}",
        }

    def execute_direct_delivery_and_verification(
        self,
        execution_id: str,
        timeout_seconds: int = 10,
    ) -> dict[str, Any]:
        """Perform end-to-end send + receipt verification for an execution directly in Python."""
        execution = self.session.get(AutomationExecution, execution_id)
        if not execution:
            raise ValueError(f"Execution '{execution_id}' not found.")

        approved_content = self.get_approved_content(execution.request_id)
        recipient = (execution.recipient_email or "").strip()
        if not recipient or recipient.lower() == "student@example.com":
            raise ValueError(
                "Missing or unsafe recipient email configuration; direct delivery blocked."
            )
        corr_token = generate_correlation_token(execution.request_id)

        # 1. Update status to RUNNING
        execution.status = AutomationStatus.RUNNING.value
        self.session.commit()

        # 2. Send Email
        send_result = self.email_service.send_study_materials(
            recipient_email=recipient,
            chapter_topic=approved_content.chapter_topic,
            notes_json=approved_content.study_notes,
            quiz_json=approved_content.quiz,
            citations=approved_content.citations,
            correlation_token=corr_token,
        )

        delivery = EmailDelivery(
            id=new_uuid(),
            execution_id=execution.id,
            recipient_email=recipient,
            subject=f"[EduAgent] Study Materials & Quiz: {approved_content.chapter_topic} [{corr_token}]",
            correlation_token=corr_token,
            message_id=send_result.get("message_id"),
            delivery_status=DeliveryStatus.SENT.value,
            sent_at=send_result.get("sent_at", datetime.now(UTC)),
        )
        self.session.add(delivery)
        execution.status = AutomationStatus.EMAIL_SENT.value
        self.session.commit()

        # 3. Verify Receipt
        verify_result = self.email_service.verify_inbox_receipt(
            correlation_token=corr_token,
            timeout_seconds=timeout_seconds,
        )

        if verify_result.get("verified"):
            delivery.delivery_status = DeliveryStatus.RECEIPT_VERIFIED.value
            delivery.received_at = verify_result.get("received_at")
            delivery.verification_method = verify_result.get("verification_method")
            delivery.verification_details = verify_result.get("details")

            execution.status = AutomationStatus.RECEIPT_VERIFIED.value
            execution.completed_at = datetime.now(UTC)
        else:
            delivery.delivery_status = DeliveryStatus.RECEIPT_TIMEOUT.value
            delivery.verification_details = verify_result.get("details")

            execution.status = AutomationStatus.FAILED.value
            execution.completed_at = datetime.now(UTC)
            execution.error_message = "Inbox receipt verification timed out."

        self.session.commit()

        return {
            "execution_id": execution.id,
            "status": execution.status,
            "send_result": send_result,
            "verification_result": verify_result,
        }

    def get_execution_status(self, request_id: str) -> list[AutomationExecution]:
        """Fetch all automation executions for a generation request."""
        stmt = (
            select(AutomationExecution)
            .where(AutomationExecution.request_id == request_id)
            .order_by(AutomationExecution.created_at.desc())
        )
        return list(self.session.scalars(stmt).all())
