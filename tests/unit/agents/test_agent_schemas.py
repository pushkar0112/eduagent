"""Unit tests for Agent schemas and validation."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.agents.schemas import (
    AccuracyReview,
    DifficultyLevel,
    LearningObjective,
    MCQOption,
    QuestionReview,
    QuestionType,
    QuestionVerdict,
    QuizGeneration,
    QuizQuestion,
    ReviewVerdict,
    StudyNotes,
    TopicExplanation,
)


def test_study_notes_schema_valid() -> None:
    notes = StudyNotes(
        chapter_title="Computer Networks - Routing",
        chapter_summary="Detailed overview of routing algorithms including distance-vector and link-state protocols.",
        learning_objectives=[
            LearningObjective(
                objective="Understand link-state routing algorithms", taxonomy_level="Understand"
            ),
            LearningObjective(
                objective="Compare OSPF with distance vector protocols", taxonomy_level="Analyze"
            ),
        ],
        topic_explanations=[
            TopicExplanation(
                topic="Link-State Routing",
                explanation="Link-state routing algorithms like OSPF maintain an identical database describing network topology.",
                citations=[
                    "[Source: Computer_Networks_Chapter.pdf, Page 3, Section: Routing Algorithms]"
                ],
                definitions=["OSPF: Open Shortest Path First protocol"],
                examples=["OSPF convergence on a 5-node topology"],
            )
        ],
        important_definitions={"OSPF": "Open Shortest Path First link-state routing protocol"},
        key_points=[
            "Dijkstra algorithm computes shortest paths in OSPF",
            "Link-state packets flood topology info",
        ],
        citations=["[Source: Computer_Networks_Chapter.pdf, Page 3, Section: Routing Algorithms]"],
        unsupported_topics=[],
    )
    assert notes.chapter_title == "Computer Networks - Routing"
    assert len(notes.learning_objectives) == 2
    assert len(notes.topic_explanations[0].citations) == 1


def test_quiz_question_and_generation_schema() -> None:
    question = QuizQuestion(
        question_id="Q-1",
        question_type=QuestionType.MCQ,
        difficulty=DifficultyLevel.MEDIUM,
        question_text="Which algorithm is used by OSPF to compute the shortest path?",
        options=[
            MCQOption(identifier="A", text="Bellman-Ford algorithm"),
            MCQOption(identifier="B", text="Dijkstra's algorithm"),
            MCQOption(identifier="C", text="Floyd-Warshall algorithm"),
            MCQOption(identifier="D", text="Prim's algorithm"),
        ],
        correct_answer="B",
        explanation="OSPF uses Dijkstra's algorithm to independently calculate the shortest path from each node.",
        citations=["[Source: Computer_Networks_Chapter.pdf, Page 3, Section: Routing Algorithms]"],
    )

    quiz = QuizGeneration(
        quiz_title="OSPF Routing Quiz",
        questions=[question],
        total_questions=1,
        difficulty_distribution={"Medium": 1},
        unsupported_topics_detected=[],
    )
    assert quiz.total_questions == 1
    assert quiz.questions[0].options[1].identifier == "B"


def test_accuracy_reviewer_verdicts() -> None:
    q_review = QuestionReview(
        question_id="Q-1",
        verdict=QuestionVerdict.VALID,
        is_answer_correct=True,
        is_justified_by_evidence=True,
        has_valid_citations=True,
        feedback="Answer B correctly identifies Dijkstra's algorithm with valid citation.",
    )

    review = AccuracyReview(
        overall_verdict=ReviewVerdict.APPROVED,
        notes_accuracy_score=0.95,
        quiz_accuracy_score=1.0,
        question_reviews=[q_review],
        unsupported_claims=[],
        missing_citations=[],
        incorrect_answers=[],
        contradictions=[],
        revision_instructions=[],
        escalation_recommendations=[],
    )
    assert review.overall_verdict == ReviewVerdict.APPROVED
    assert review.quiz_accuracy_score == 1.0


def test_accuracy_reviewer_needs_revision_and_escalate() -> None:
    review_revision = AccuracyReview(
        overall_verdict=ReviewVerdict.NEEDS_REVISION,
        notes_accuracy_score=0.7,
        quiz_accuracy_score=0.6,
        question_reviews=[],
        unsupported_claims=["Claim about BGP path attributes"],
        missing_citations=["Section 2.1 has no citations"],
        incorrect_answers=["Q-2 marked wrong option as correct"],
        contradictions=[],
        revision_instructions=["Add citations to Section 2.1", "Correct option for Q-2"],
        escalation_recommendations=[],
    )
    assert review_revision.overall_verdict == ReviewVerdict.NEEDS_REVISION

    # Check validation constraint on scores (0.0 to 1.0)
    with pytest.raises(ValidationError):
        AccuracyReview(
            overall_verdict=ReviewVerdict.ESCALATE,
            notes_accuracy_score=1.5,  # Invalid: > 1.0
            quiz_accuracy_score=0.5,
            question_reviews=[],
        )
