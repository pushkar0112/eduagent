"""Unit tests for StudyGenerationCrew structure and task definitions."""

from __future__ import annotations

from unittest.mock import MagicMock

from app.agents.schemas import AccuracyReview, QuizGeneration, StudyNotes
from app.crew.study_crew import StudyGenerationCrew


def test_study_crew_creation() -> None:
    mock_rag = MagicMock()
    crew_orchestrator = StudyGenerationCrew(mock_rag)

    crew, tasks = crew_orchestrator.create_crew(
        document_id="doc-test-123",
        chapter_topic="Routing Algorithms",
        mcq_count=4,
        descriptive_count=2,
        difficulty="Hard",
    )

    assert len(crew.agents) == 3
    assert len(crew.tasks) == 3
    assert "analysis" in tasks
    assert "quiz" in tasks
    assert "review" in tasks

    # Check task schemas
    assert tasks["analysis"].output_pydantic == StudyNotes
    assert tasks["quiz"].output_pydantic == QuizGeneration
    assert tasks["review"].output_pydantic == AccuracyReview

    # Check context dependencies
    assert tasks["quiz"].context == [tasks["analysis"]]
    assert tasks["review"].context == [tasks["analysis"], tasks["quiz"]]
