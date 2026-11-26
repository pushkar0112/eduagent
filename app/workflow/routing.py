"""Conditional edge decision routing logic for LangGraph."""

from __future__ import annotations

from typing import Literal

from app.workflow.state import EduAgentWorkflowState


def route_after_retrieval(
    state: EduAgentWorkflowState,
) -> Literal["content_analysis", "escalation"]:
    """Route after RAG retrieval based on evidence sufficiency."""
    if state.get("evidence_sufficient") is False:
        return "escalation"
    return "content_analysis"


def route_after_review(
    state: EduAgentWorkflowState,
) -> Literal["human_approval", "revision", "escalation"]:
    """Decision Router Node E: Route based on reviewer verdict, conflicts, and revision limit.

    When automated agents approve, control routes to human_approval (LangGraph interrupt).
    """
    verdict = state.get("reviewer_verdict")
    revision_count = state.get("revision_count", 0)
    max_revisions = state.get("maximum_revisions", 2)
    conflict_detected = state.get("conflict_detected", False)

    # If critical contradiction or explicit ESCALATE verdict
    if verdict == "ESCALATE" or conflict_detected:
        return "escalation"

    # If automated agents approved, route to human approval interrupt (Phase 6 HITL)
    if verdict == "APPROVED":
        return "human_approval"

    # If NEEDS_REVISION, check bounded loop limit
    if verdict == "NEEDS_REVISION":
        if revision_count >= max_revisions:
            return "escalation"
        return "revision"

    # Default fallback for unknown state
    return "escalation"
