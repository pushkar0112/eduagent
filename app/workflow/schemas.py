"""Pydantic schemas for workflow state queries and responses."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.agents.schemas import (
    AccuracyReview,
    AgentExecutionResult,
    QuizGeneration,
    StudyNotes,
)


class WorkflowNodeEvent(BaseModel):
    node_name: str
    status: Literal["started", "completed", "failed", "escalated"]
    timestamp: datetime
    input_summary: str | None = None
    output_summary: str | None = None
    error_message: str | None = None


class WorkflowStateResponse(BaseModel):
    request_id: str
    document_id: str
    document_name: str
    chapter_name: str
    workflow_status: str
    evidence_sufficient: bool
    revision_count: int
    maximum_revisions: int
    reviewer_verdict: str | None = None
    study_notes: StudyNotes | None = None
    quiz_generation: QuizGeneration | None = None
    accuracy_review: AccuracyReview | None = None
    final_output: dict[str, Any] | None = None
    execution_history: list[AgentExecutionResult] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


class WorkflowResumeRequest(BaseModel):
    feedback: str | None = None
    proceed_to_completion: bool = False
