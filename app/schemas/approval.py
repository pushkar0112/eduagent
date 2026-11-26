"""Pydantic schemas for Human-in-the-Loop teacher approval."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class ApprovalDecisionType(StrEnum):
    """Permitted teacher decisions."""

    APPROVE = "APPROVE"
    REJECT = "REJECT"
    REQUEST_REVISION = "REQUEST_REVISION"


class TeacherDecisionRequest(BaseModel):
    """Payload submitted by an authenticated teacher for an approval request."""

    decision: ApprovalDecisionType = Field(
        description="Decision: APPROVE, REJECT, or REQUEST_REVISION"
    )
    comments: str | None = Field(default=None, description="Teacher feedback or justification")


class ApprovalItemResponse(BaseModel):
    """Summary of an approval awaiting teacher review."""

    approval_id: str = Field(description="Unique approval request ID (same as request_id)")
    request_id: str
    thread_id: str
    document_name: str
    chapter_name: str
    workflow_status: str
    revision_count: int
    created_at: datetime
    can_decide: bool = True


class ApprovalDetailsResponse(BaseModel):
    """Detailed view for a teacher to inspect before deciding."""

    approval_id: str
    request_id: str
    thread_id: str
    document_name: str
    chapter_name: str
    workflow_status: str
    revision_count: int
    maximum_revisions: int
    study_notes: dict[str, Any] | None = None
    quiz: dict[str, Any] | None = None
    accuracy_review: dict[str, Any] | None = None
    specialist_verification: dict[str, Any] | None = None
    citations: list[str] = Field(default_factory=list)
    conflict_detected: bool = False
    conflict_details: str | None = None
    approval_history: list[dict[str, Any]] = Field(default_factory=list)
    created_at: datetime


class ApprovalDecisionResponse(BaseModel):
    """Result of submitting a teacher approval decision."""

    approval_id: str
    request_id: str
    decision: str
    teacher_id: str
    comments: str | None
    decision_timestamp: datetime
    workflow_status: str
    approval_status: str
    revisions_performed: int
    message: str


class ApprovalHistoryItem(BaseModel):
    """Single decision record in the approval audit history."""

    id: str
    request_id: str
    teacher_id: str
    decision: str
    comments: str | None
    decision_timestamp: datetime
    revision_number: int
    created_at: datetime
