"""Pydantic schemas for n8n delivery automation, webhook payloads, and email receipt verification."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class AutomationStatus(StrEnum):
    PENDING = "PENDING"
    TRIGGERED = "TRIGGERED"
    RUNNING = "RUNNING"
    EMAIL_SENT = "EMAIL_SENT"
    RECEIPT_VERIFIED = "RECEIPT_VERIFIED"
    FAILED = "FAILED"
    RETRY_PENDING = "RETRY_PENDING"


class DeliveryStatus(StrEnum):
    PENDING = "PENDING"
    SENT = "SENT"
    FAILED = "FAILED"
    RECEIPT_VERIFIED = "RECEIPT_VERIFIED"
    RECEIPT_TIMEOUT = "RECEIPT_TIMEOUT"


class TriggerDeliveryRequest(BaseModel):
    """Payload to trigger n8n delivery automation for approved content."""

    request_id: str = Field(..., description="ID of the approved generation request")
    recipient_email: EmailStr = Field(..., description="Target email recipient for delivery")
    idempotency_key: str | None = Field(
        default=None,
        description="Optional unique key to prevent duplicate deliveries. Defaults to request_id.",
    )


class TriggerDeliveryResponse(BaseModel):
    """Response returned when delivery is triggered."""

    execution_id: str
    request_id: str
    status: AutomationStatus
    recipient_email: str
    idempotency_key: str
    triggered_at: datetime
    message: str


class ApprovedContentResponse(BaseModel):
    """Structure of strictly approved content returned to n8n for delivery."""

    request_id: str
    document_id: str
    chapter_topic: str
    approval_status: str
    teacher_decision: str
    teacher_id: str
    approved_at: datetime
    teacher_comments: str | None = None
    study_notes: dict[str, Any]
    quiz: dict[str, Any]
    citations: list[dict[str, Any]]
    metadata: dict[str, Any] = Field(default_factory=dict)


class AutomationCallbackEventType(StrEnum):
    EXECUTION_STARTED = "execution-started"
    EMAIL_SENT = "email-sent"
    RECEIPT_VERIFIED = "receipt-verified"
    EXECUTION_FAILED = "execution-failed"


class AutomationCallbackRequest(BaseModel):
    """Callback payload sent by n8n or background delivery task."""

    event_type: AutomationCallbackEventType
    request_id: str
    execution_id: str
    n8n_execution_id: str | None = None
    recipient_email: str | None = None
    message_id: str | None = None
    correlation_token: str | None = None
    verification_method: str | None = None
    verification_details: dict[str, Any] | None = None
    error_message: str | None = None
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class AutomationCallbackResponse(BaseModel):
    success: bool
    status: AutomationStatus
    message: str


class VerifyReceiptRequest(BaseModel):
    """Payload to trigger actual mailbox search and verify receipt."""

    execution_id: str = Field(..., min_length=1, description="Automation execution ID")
    correlation_token: str = Field(
        ..., min_length=1, description="Unique correlation token embedded in email"
    )
    timeout_seconds: int = Field(
        default=5, ge=1, le=120, description="Max polling timeout in seconds"
    )


class VerifyReceiptResponse(BaseModel):
    """Result of searching the mailbox."""

    verified: bool
    execution_id: str
    correlation_token: str
    recipient_email: str | None = None
    message_id: str | None = None
    subject: str | None = None
    received_at: datetime | None = None
    verification_method: str
    verification_details: dict[str, Any] = Field(default_factory=dict)
    message: str


class AutomationStatusResponse(BaseModel):
    """Status details of delivery execution for a generation request."""

    execution_id: str
    request_id: str
    status: AutomationStatus
    idempotency_key: str
    recipient_email: str | None
    n8n_execution_id: str | None
    triggered_at: datetime | None
    completed_at: datetime | None
    error_message: str | None
    email_deliveries: list[dict[str, Any]] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)
