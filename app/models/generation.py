"""SQLAlchemy models for agent execution records and generation requests."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class GenerationRequest(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A multi-agent study material generation request."""

    __tablename__ = "generation_requests"

    document_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    chapter_topic: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="pending", index=True
    )  # pending, running, completed, needs_revision, failed
    mcq_count: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    descriptive_count: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    difficulty: Mapped[str] = mapped_column(String(20), nullable=False, default="Medium")
    notes_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    quiz_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    review_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    agent_executions: Mapped[list[AgentExecutionRecord]] = relationship(
        back_populates="generation_request",
        cascade="all, delete-orphan",
        order_by="AgentExecutionRecord.started_at",
    )

    teacher_approvals: Mapped[list[Any]] = relationship(
        "TeacherApproval",
        back_populates="generation_request",
        cascade="all, delete-orphan",
        order_by="TeacherApproval.created_at",
    )

    automation_executions: Mapped[list[Any]] = relationship(
        "AutomationExecution",
        back_populates="generation_request",
        cascade="all, delete-orphan",
        order_by="AutomationExecution.created_at",
    )


class AgentExecutionRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Audit log for each agent's execution within a generation run."""

    __tablename__ = "agent_execution_records"
    __table_args__ = (Index("ix_agent_exec_request_agent", "request_id", "agent_name"),)

    request_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("generation_requests.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    agent_name: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    task_name: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="running", index=True
    )  # running, completed, failed
    input_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    output_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    output_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    error_details: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_seconds: Mapped[float | None] = mapped_column(nullable=True)

    generation_request: Mapped[GenerationRequest] = relationship(back_populates="agent_executions")
