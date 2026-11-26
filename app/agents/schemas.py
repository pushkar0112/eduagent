"""Pydantic schemas for CrewAI agents and multi-agent study material generation."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------


class DifficultyLevel(StrEnum):
    EASY = "Easy"
    MEDIUM = "Medium"
    HARD = "Hard"


class QuestionType(StrEnum):
    MCQ = "MCQ"
    DESCRIPTIVE = "Descriptive"


class ReviewVerdict(StrEnum):
    APPROVED = "APPROVED"
    NEEDS_REVISION = "NEEDS_REVISION"
    ESCALATE = "ESCALATE"


class QuestionVerdict(StrEnum):
    VALID = "VALID"
    AMBIGUOUS = "AMBIGUOUS"
    UNSUPPORTED = "UNSUPPORTED"
    INCORRECT_ANSWER = "INCORRECT_ANSWER"
    DUPLICATE = "DUPLICATE"


# ---------------------------------------------------------------------------
# Content Analyst Schemas
# ---------------------------------------------------------------------------


class LearningObjective(BaseModel):
    objective: str = Field(description="Actionable learning objective statement")
    taxonomy_level: str = Field(
        default="Understand",
        description="Bloom's taxonomy level (e.g., Remember, Understand, Apply, Analyze)",
    )


class TopicExplanation(BaseModel):
    topic: str = Field(description="Topic or subtopic title")
    explanation: str = Field(description="Detailed conceptual explanation grounded in the text")
    citations: list[str] = Field(
        default_factory=list, description="List of source citations for the topic"
    )
    definitions: list[str] = Field(
        default_factory=list, description="Key definitions or terminology"
    )
    examples: list[str] = Field(
        default_factory=list, description="Examples or illustrations from the text"
    )


class StudyNotes(BaseModel):
    chapter_title: str = Field(description="Title of the chapter or topic")
    chapter_summary: str = Field(description="Comprehensive summary of the chapter content")
    learning_objectives: list[LearningObjective] = Field(description="List of learning objectives")
    topic_explanations: list[TopicExplanation] = Field(
        description="Topic-wise explanations with citations"
    )
    important_definitions: dict[str, str] = Field(
        default_factory=dict, description="Key terms and their textbook definitions"
    )
    key_points: list[str] = Field(default_factory=list, description="Key takeaway bullet points")
    citations: list[str] = Field(
        default_factory=list, description="All citations used across the notes"
    )
    unsupported_topics: list[str] = Field(
        default_factory=list,
        description="Topics/concepts with insufficient evidence in retrieved passages",
    )


# ---------------------------------------------------------------------------
# Quiz Creator Schemas
# ---------------------------------------------------------------------------


class MCQOption(BaseModel):
    identifier: Literal["A", "B", "C", "D"] = Field(description="Option letter identifier")
    text: str = Field(description="Option text")


class QuizQuestion(BaseModel):
    question_id: str = Field(description="Unique question identifier, e.g. Q-1")
    question_type: QuestionType = Field(description="MCQ or Descriptive")
    difficulty: DifficultyLevel = Field(description="Easy, Medium, or Hard")
    question_text: str = Field(description="The question prompt")
    options: list[MCQOption] | None = Field(
        default=None, description="Four options for MCQ, null for descriptive"
    )
    correct_answer: str = Field(
        description="Correct option letter for MCQ (e.g. 'A') or model answer for descriptive"
    )
    explanation: str = Field(description="Explanation of why this answer is correct")
    citations: list[str] = Field(
        default_factory=list, description="Source citations supporting the question and answer"
    )


class QuizGeneration(BaseModel):
    quiz_title: str = Field(description="Title of the quiz")
    questions: list[QuizQuestion] = Field(description="List of generated quiz questions")
    total_questions: int = Field(description="Total number of questions")
    difficulty_distribution: dict[str, int] = Field(
        default_factory=dict, description="Count of questions by difficulty"
    )
    unsupported_topics_detected: list[str] = Field(
        default_factory=list, description="Topics where questions could not be grounded in evidence"
    )


# ---------------------------------------------------------------------------
# Accuracy Reviewer Schemas
# ---------------------------------------------------------------------------


class QuestionReview(BaseModel):
    question_id: str = Field(description="ID of the question reviewed")
    verdict: QuestionVerdict = Field(description="Verdict for this question")
    is_answer_correct: bool = Field(
        description="Whether the indicated correct answer is factual per source evidence"
    )
    is_justified_by_evidence: bool = Field(
        description="Whether retrieved passages substantiate the answer"
    )
    has_valid_citations: bool = Field(
        description="Whether citations accurately point to relevant text"
    )
    feedback: str = Field(description="Detailed critique or validation comment")


class AccuracyReview(BaseModel):
    overall_verdict: ReviewVerdict = Field(description="APPROVED, NEEDS_REVISION, or ESCALATE")
    notes_accuracy_score: float = Field(
        ge=0.0, le=1.0, description="Confidence/accuracy score for study notes (0.0 to 1.0)"
    )
    quiz_accuracy_score: float = Field(
        ge=0.0, le=1.0, description="Confidence/accuracy score for quiz questions (0.0 to 1.0)"
    )
    question_reviews: list[QuestionReview] = Field(description="Per-question review verdicts")
    unsupported_claims: list[str] = Field(
        default_factory=list, description="Claims made in notes or questions lacking evidence"
    )
    missing_citations: list[str] = Field(
        default_factory=list, description="Sections or questions missing citations"
    )
    incorrect_answers: list[str] = Field(
        default_factory=list, description="Questions with faulty or ungrounded answers"
    )
    contradictions: list[str] = Field(
        default_factory=list,
        description="Contradictions detected between content and source material",
    )
    revision_instructions: list[str] = Field(
        default_factory=list, description="Specific instructions for revision if NEEDS_REVISION"
    )
    escalation_recommendations: list[str] = Field(
        default_factory=list, description="Reasons for teacher escalation if ESCALATE"
    )


# ---------------------------------------------------------------------------
# Execution and API Schemas
# ---------------------------------------------------------------------------


class AgentExecutionResult(BaseModel):
    agent_name: str
    task_name: str
    status: Literal["running", "completed", "failed"]
    started_at: datetime
    completed_at: datetime | None = None
    duration_seconds: float | None = None
    input_summary: str | None = None
    output_summary: str | None = None
    output_json: dict[str, Any] | None = None
    error_details: str | None = None


class StudyGenerationResult(BaseModel):
    request_id: str
    document_id: str
    chapter_topic: str
    status: str
    study_notes: StudyNotes | None = None
    quiz: QuizGeneration | None = None
    review: AccuracyReview | None = None
    execution_history: list[AgentExecutionResult] = Field(default_factory=list)
    created_at: datetime
    completed_at: datetime | None = None


class GenerationPreviewRequest(BaseModel):
    document_id: str
    chapter_topic: str
    mcq_count: int = Field(default=3, ge=1, le=20)
    descriptive_count: int = Field(default=2, ge=0, le=10)
    difficulty: DifficultyLevel = Field(default=DifficultyLevel.MEDIUM)


class GenerationPreviewResponse(BaseModel):
    document_id: str
    document_name: str
    chapter_topic: str
    available_evidence: bool
    evidence_count: int
    sample_passages: list[str]
    citations: list[str]
    planned_mcq_count: int
    planned_descriptive_count: int
    planned_difficulty: str


class GenerationRunRequest(BaseModel):
    document_id: str
    chapter_topic: str
    mcq_count: int = Field(default=3, ge=1, le=20)
    descriptive_count: int = Field(default=2, ge=0, le=10)
    difficulty: DifficultyLevel = Field(default=DifficultyLevel.MEDIUM)


class GenerationRunResponse(BaseModel):
    request_id: str
    document_id: str
    chapter_topic: str
    status: str
    message: str
