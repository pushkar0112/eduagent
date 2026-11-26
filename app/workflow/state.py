"""LangGraph shared workflow state definition for EduAgent."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from typing_extensions import TypedDict

from app.agents.schemas import (
    AccuracyReview,
    AgentExecutionResult,
    QuizGeneration,
    StudyNotes,
)


def append_list(existing: list[Any] | None, new_items: list[Any] | None) -> list[Any]:
    """Reducer that appends new items to an existing list."""
    current = list(existing or [])
    if new_items:
        current.extend(new_items)
    return current


def append_history(
    existing: list[AgentExecutionResult] | None,
    new_items: list[AgentExecutionResult] | None,
) -> list[AgentExecutionResult]:
    """Reducer that appends execution history events."""
    current = list(existing or [])
    if new_items:
        current.extend(new_items)
    return current


class EduAgentWorkflowState(TypedDict, total=False):
    """Strongly typed shared state across all LangGraph nodes in the workflow.

    State fields track the lifecycle of a generation run:
    - Initial request metadata & targets
    - Retrieved RAG passages and citations
    - Generated study notes, quiz, and reviewer evaluation
    - Revision loop counters and limits
    - Execution audit trail and terminal status
    """

    # Request identification & parameters
    request_id: str
    document_id: str
    document_name: str
    chapter_name: str
    user_request: str
    question_count: int
    mcq_count: int
    descriptive_count: int
    difficulty_distribution: str

    # RAG Retrieval
    retrieved_passages: list[dict[str, Any]]
    citations: list[str]
    evidence_sufficient: bool

    # Agent outputs
    study_notes: StudyNotes | None
    quiz_generation: QuizGeneration | None
    accuracy_review: AccuracyReview | None
    reviewer_verdict: Literal["APPROVED", "NEEDS_REVISION", "ESCALATE"] | None

    # Bounded revision tracking
    revision_instructions: list[str]
    revision_count: int
    maximum_revisions: int

    # Conflict and A2A specialist verification (Phase 5)
    conflict_detected: bool
    conflict_details: str | None
    specialist_verification: dict[str, Any] | None
    specialist_verification_status: (
        Literal[
            "SUPPORTED",
            "UNSUPPORTED",
            "AMBIGUOUS",
            "CONFLICTING_EVIDENCE",
            "INSUFFICIENT_EVIDENCE",
            "FAILED",
        ]
        | None
    )
    a2a_task_id: str | None
    a2a_agent_card: dict[str, Any] | None

    # Approval and completion (Phase 6 HITL)
    approval_status: Literal["pending", "approved", "rejected", "revision_requested", "escalated"]
    approval_request_id: str | None
    approval_thread_id: str | None
    approval_required: bool
    teacher_id: str | None
    teacher_decision: Literal["APPROVE", "REJECT", "REQUEST_REVISION"] | None
    teacher_comments: str | None
    teacher_decision_timestamp: str | None
    approval_history: list[dict[str, Any]]
    final_approval_status: str | None
    human_feedback: str | None
    final_output: dict[str, Any] | None

    # Workflow lifecycle and audit
    workflow_status: Literal[
        "initialized",
        "retrieving",
        "analyzing",
        "generating_quiz",
        "reviewing",
        "waiting_for_approval",
        "revising",
        "ready_for_completion",
        "completed",
        "rejected",
        "escalated",
        "failed",
    ]
    execution_history: Annotated[list[AgentExecutionResult], append_history]
    errors: Annotated[list[str], append_list]
