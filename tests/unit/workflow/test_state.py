"""Unit tests for LangGraph state definitions and reducer logic."""

from __future__ import annotations

from datetime import UTC, datetime

from app.agents.schemas import AgentExecutionResult
from app.workflow.state import append_history, append_list


def test_append_list_reducer() -> None:
    base = ["err1"]
    updated = append_list(base, ["err2", "err3"])
    assert updated == ["err1", "err2", "err3"]
    # Verify original not mutated in place
    assert len(base) == 1


def test_append_history_reducer() -> None:
    now = datetime.now(UTC)
    e1 = AgentExecutionResult(
        agent_name="Analyst",
        task_name="t1",
        status="completed",
        started_at=now,
    )
    e2 = AgentExecutionResult(
        agent_name="Creator",
        task_name="t2",
        status="completed",
        started_at=now,
    )
    combined = append_history([e1], [e2])
    assert len(combined) == 2
    assert combined[0].agent_name == "Analyst"
    assert combined[1].agent_name == "Creator"
