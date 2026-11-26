"""SQLAlchemy model for human teacher approval decisions and audit history."""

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


class TeacherApproval(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Auditable record of a teacher's decision regarding AI-generated study material."""

    __tablename__ = "teacher_approvals"
    __table_args__ = (
        Index("ix_teacher_approvals_teacher_id", "teacher_id"),
        Index("ix_teacher_approvals_decision", "decision"),
    )

    request_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("generation_requests.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    thread_id: Mapped[str] = mapped_column(String(100), nullable=False)
    teacher_id: Mapped[str] = mapped_column(String(100), nullable=False)
    decision: Mapped[str] = mapped_column(
        String(30), nullable=False
    )  # PENDING, APPROVE, REJECT, REQUEST_REVISION, ESCALATED
    comments: Mapped[str | None] = mapped_column(Text, nullable=True)
    decision_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revision_number: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    previous_decision_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    metadata_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)

    generation_request: Mapped[Any] = relationship(
        "GenerationRequest", back_populates="teacher_approvals"
    )
