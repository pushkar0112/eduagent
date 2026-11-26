"""FastAPI endpoints for n8n delivery automation, webhook triggers, and status tracking."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_n8n_secret, require_teacher
from app.logging_config import get_logger
from app.schemas.automation import (
    ApprovedContentResponse,
    AutomationCallbackRequest,
    AutomationCallbackResponse,
    AutomationStatusResponse,
    TriggerDeliveryRequest,
    TriggerDeliveryResponse,
    VerifyReceiptRequest,
    VerifyReceiptResponse,
)
from app.schemas.common import TeacherIdentity
from app.services.automation_service import AutomationService

logger = get_logger(__name__)

router = APIRouter(prefix="/automation", tags=["automation"])


@router.get(
    "/approved-content/{request_id}",
    response_model=ApprovedContentResponse,
    summary="Retrieve teacher-approved content for delivery",
)
def get_approved_content(
    request_id: str,
    _: Annotated[None, Depends(require_n8n_secret)],
    db: Annotated[Session, Depends(get_db)],
) -> ApprovedContentResponse:
    """Retrieve verified and approved study materials and quiz.

    Only callable with valid n8n shared secret.
    Enforces strict policy: unapproved, rejected, or pending content will be rejected with 403/422.
    """
    service = AutomationService(db)
    try:
        return service.get_approved_content(request_id)
    except ValueError as e:
        logger.warning("Forbidden approved-content retrieval: %s", e)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(e),
        ) from e


@router.post(
    "/trigger-delivery",
    response_model=TriggerDeliveryResponse,
    summary="Trigger n8n delivery automation for approved content",
)
def trigger_delivery(
    payload: TriggerDeliveryRequest,
    teacher: Annotated[TeacherIdentity, Depends(require_teacher)],
    db: Annotated[Session, Depends(get_db)],
) -> TriggerDeliveryResponse:
    """Trigger the delivery workflow in n8n for an approved request.

    Authorized teachers only. Ensures idempotency and validates approval.
    """
    service = AutomationService(db)
    try:
        return service.trigger_delivery(
            request_id=payload.request_id,
            recipient_email=payload.recipient_email,
            idempotency_key=payload.idempotency_key,
        )
    except ValueError as e:
        logger.warning("Delivery trigger failed validation: %s", e)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(e),
        ) from e


@router.post(
    "/verify-receipt",
    response_model=VerifyReceiptResponse,
    summary="Search mailbox to verify actual receipt of sent study materials",
)
def verify_receipt(
    payload: VerifyReceiptRequest,
    _: Annotated[None, Depends(require_n8n_secret)],
    db: Annotated[Session, Depends(get_db)],
) -> VerifyReceiptResponse:
    """Inspect actual mailbox via IMAP to verify delivery by correlation token.

    Returns verified=true only when the email with matching correlation token and recipient is found.
    Never manufactures receipt evidence.
    """
    service = AutomationService(db)
    try:
        res = service.verify_inbox_receipt(
            execution_id=payload.execution_id,
            correlation_token=payload.correlation_token,
            timeout_seconds=payload.timeout_seconds,
        )
        return VerifyReceiptResponse(**res)
    except ValueError as e:
        logger.warning("Verify receipt failed: %s", e)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        ) from e


@router.post(
    "/callbacks",
    response_model=AutomationCallbackResponse,
    summary="Receive execution callbacks from n8n automation",
)
def handle_n8n_callback(
    payload: AutomationCallbackRequest,
    _: Annotated[None, Depends(require_n8n_secret)],
    db: Annotated[Session, Depends(get_db)],
) -> AutomationCallbackResponse:
    """Process execution status updates sent by n8n workflow nodes."""
    service = AutomationService(db)
    try:
        new_status = service.handle_callback(payload)
        return AutomationCallbackResponse(
            success=True,
            status=new_status,
            message=f"Callback '{payload.event_type}' processed successfully.",
        )
    except ValueError as e:
        logger.warning("Callback processing error: %s", e)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        ) from e


@router.get(
    "/status/{request_id}",
    response_model=list[AutomationStatusResponse],
    summary="Get automation delivery history and status for a request",
)
def get_automation_status(
    request_id: str,
    teacher: Annotated[TeacherIdentity, Depends(require_teacher)],
    db: Annotated[Session, Depends(get_db)],
) -> list[AutomationStatusResponse]:
    """Inspect delivery records and verification results for a study material request."""
    service = AutomationService(db)
    executions = service.get_execution_status(request_id)
    responses = []
    for exc in executions:
        deliveries = [
            {
                "id": d.id,
                "recipient_email": d.recipient_email,
                "subject": d.subject,
                "correlation_token": d.correlation_token,
                "message_id": d.message_id,
                "delivery_status": d.delivery_status,
                "sent_at": d.sent_at,
                "received_at": d.received_at,
                "verification_method": d.verification_method,
                "verification_details": d.verification_details,
            }
            for d in exc.email_deliveries
        ]
        responses.append(
            AutomationStatusResponse(
                execution_id=exc.id,
                request_id=exc.request_id,
                status=exc.status,  # type: ignore[arg-type]
                idempotency_key=exc.idempotency_key,
                recipient_email=exc.recipient_email,
                n8n_execution_id=exc.n8n_execution_id,
                triggered_at=exc.triggered_at,
                completed_at=exc.completed_at,
                error_message=exc.error_message,
                email_deliveries=deliveries,
            )
        )
    return responses
