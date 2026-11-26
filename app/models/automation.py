"""SQLAlchemy models for n8n automation executions and verified email deliveries."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class AutomationExecution(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Tracks an n8n delivery orchestration for teacher-approved materials."""

    __tablename__ = "automation_executions"
    __table_args__ = (
        Index("ix_automation_executions_request_id", "request_id"),
        Index("ix_automation_executions_status", "status"),
        Index("ix_automation_executions_idempotency_key", "idempotency_key", unique=True),
    )

    request_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("generation_requests.id", ondelete="CASCADE"),
        nullable=False,
    )
    approval_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("teacher_approvals.id", ondelete="SET NULL"),
        nullable=True,
    )
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    n8n_execution_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="PENDING",
    )  # PENDING, TRIGGERED, RUNNING, EMAIL_SENT, RECEIPT_VERIFIED, FAILED, RETRY_PENDING
    recipient_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    triggered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    metadata_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)

    generation_request: Mapped[Any] = relationship(
        "GenerationRequest", back_populates="automation_executions"
    )
    teacher_approval: Mapped[Any] = relationship("TeacherApproval")
    email_deliveries: Mapped[list[EmailDelivery]] = relationship(
        "EmailDelivery",
        back_populates="automation_execution",
        cascade="all, delete-orphan",
        order_by="EmailDelivery.created_at",
    )


class EmailDelivery(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Tracks email transmission and independent inbox receipt verification."""

    __tablename__ = "email_deliveries"
    __table_args__ = (
        Index("ix_email_deliveries_execution_id", "execution_id"),
        Index("ix_email_deliveries_correlation_token", "correlation_token"),
    )

    execution_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("automation_executions.id", ondelete="CASCADE"),
        nullable=False,
    )
    recipient_email: Mapped[str] = mapped_column(String(255), nullable=False)
    subject: Mapped[str] = mapped_column(String(500), nullable=False)
    correlation_token: Mapped[str] = mapped_column(String(128), nullable=False)
    message_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    delivery_status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="PENDING",
    )  # PENDING, SENT, FAILED, RECEIPT_VERIFIED, RECEIPT_TIMEOUT
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    verification_method: Mapped[str | None] = mapped_column(
        String(50), nullable=True
    )  # IMAP_SEARCH, GMAIL_API, MANUAL, MOCK
    verification_details: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)

    automation_execution: Mapped[AutomationExecution] = relationship(
        "AutomationExecution", back_populates="email_deliveries"
    )
