"""Unit and integration audit verifying LangGraph routing with A2A Specialist results."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from app.a2a.specialist_client import SpecialistClient
from app.a2a.specialist_schemas import (
    VerificationResponse,
    VerificationResult,
    VerificationVerdict,
)
from app.workflow.nodes import WorkflowNodeFactory
from app.workflow.routing import route_after_review
from app.workflow.state import EduAgentWorkflowState


def test_routing_after_review_logic():
    """Verify routing decisions strictly handle verdicts, conflicts, and limits."""
    # 1. Approved verdict routes to human_approval interrupt
    state_approved: EduAgentWorkflowState = {
        "reviewer_verdict": "APPROVED",
        "conflict_detected": False,
        "revision_count": 0,
        "maximum_revisions": 2,
    }
    assert route_after_review(state_approved) == "human_approval"

    # 2. Conflicting evidence forces escalation regardless of reviewer verdict
    state_conflict: EduAgentWorkflowState = {
        "reviewer_verdict": "APPROVED",
        "conflict_detected": True,
        "revision_count": 0,
        "maximum_revisions": 2,
    }
    assert route_after_review(state_conflict) == "escalation"

    # 3. Needs revision under limit routes to revision
    state_revision: EduAgentWorkflowState = {
        "reviewer_verdict": "NEEDS_REVISION",
        "conflict_detected": False,
        "revision_count": 1,
        "maximum_revisions": 2,
    }
    assert route_after_review(state_revision) == "revision"

    # 4. Needs revision exceeding limit routes to escalation
    state_revision_exceeded: EduAgentWorkflowState = {
        "reviewer_verdict": "NEEDS_REVISION",
        "conflict_detected": False,
        "revision_count": 2,
        "maximum_revisions": 2,
    }
    assert route_after_review(state_revision_exceeded) == "escalation"

    # 5. Explicit ESCALATE routes to escalation
    state_escalate: EduAgentWorkflowState = {
        "reviewer_verdict": "ESCALATE",
        "conflict_detected": False,
    }
    assert route_after_review(state_escalate) == "escalation"


@pytest.mark.asyncio
async def test_specialist_verification_node_failsafe_escalation():
    """Verify that specialist connection failure automatically marks the workflow for escalation."""
    mock_client = AsyncMock(spec=SpecialistClient)
    # Simulate network error or connection refused
    mock_client.get_agent_card.side_effect = ConnectionRefusedError("Connection refused on 9000")

    factory = WorkflowNodeFactory(rag_service=AsyncMock(), specialist_client=mock_client)

    initial_state: EduAgentWorkflowState = {
        "request_id": "test-failsafe-01",
        "reviewer_verdict": "APPROVED",  # Even if accuracy reviewer approved
        "retrieved_passages": [],
        "quiz_generation": None,
    }

    updates = await factory.specialist_verification_node(initial_state)

    # Must change reviewer_verdict to ESCALATE
    assert updates["reviewer_verdict"] == "ESCALATE"
    assert updates["specialist_verification_status"] == "INSUFFICIENT_EVIDENCE"
    assert "specialist_verification" in updates
    assert updates["a2a_task_id"] == "test-failsafe-01"
    assert any("Specialist unavailable" in e for e in updates["errors"])


@pytest.mark.asyncio
async def test_specialist_verification_unsupported_downgrades_to_revision():
    """Verify that if reviewer approved but specialist finds unsupported, verdict becomes NEEDS_REVISION."""
    mock_client = AsyncMock(spec=SpecialistClient)
    mock_client.get_agent_card.return_value = {"name": "Question Verification Specialist"}

    mock_resp = VerificationResponse(
        request_id="test-unsupported-02",
        overall_verdict=VerificationVerdict.UNSUPPORTED,
        results=[
            VerificationResult(
                question_id="Q1",
                verdict=VerificationVerdict.UNSUPPORTED,
                confidence_score=0.8,
                is_supported=False,
                findings=["Evidence does not mention quantum vacuum tubes."],
                recommended_action="revise",
            )
        ],
        summary="Question is unsupported by retrieved passages.",
        requires_escalation=False,
    )
    mock_client.verify_question.return_value = mock_resp

    factory = WorkflowNodeFactory(rag_service=AsyncMock(), specialist_client=mock_client)

    initial_state: EduAgentWorkflowState = {
        "request_id": "test-unsupported-02",
        "reviewer_verdict": "APPROVED",  # Accuracy reviewer had approved
        "revision_instructions": ["Initial prompt"],
        "retrieved_passages": [{"chunk_id": "c1", "text": "classical computing", "page_number": 1}],
    }

    updates = await factory.specialist_verification_node(initial_state)

    # Must downgrade to NEEDS_REVISION so it loops to revision node
    assert updates["reviewer_verdict"] == "NEEDS_REVISION"
    assert any(
        "A2A Specialist found question unsupported" in inst
        for inst in updates["revision_instructions"]
    )
    assert updates["specialist_verification_status"] == "UNSUPPORTED"
