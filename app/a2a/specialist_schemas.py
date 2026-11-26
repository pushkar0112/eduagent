"""Pydantic schemas for the A2A Question Verification Specialist."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field


class VerificationVerdict(StrEnum):
    """Verdict returned by the Question Verification Specialist."""

    SUPPORTED = "SUPPORTED"
    UNSUPPORTED = "UNSUPPORTED"
    AMBIGUOUS = "AMBIGUOUS"
    CONFLICTING_EVIDENCE = "CONFLICTING_EVIDENCE"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"


class EvidenceItem(BaseModel):
    """A supporting passage with citation metadata."""

    chunk_id: str = Field(default="", description="Identifier of the chunk")
    text: str = Field(description="Verbatim or summarized passage text")
    page_number: int = Field(default=1, description="Source page number")
    section_name: str | None = Field(default=None, description="Section heading")
    citation: str = Field(default="", description="Citation string e.g. [Doc Page 1]")


class VerificationRequest(BaseModel):
    """Input payload sent to the A2A specialist for question verification."""

    request_id: str = Field(description="Unique correlation ID for this verification request")
    question_id: str = Field(default="Q1", description="Identifier of the question being verified")
    question_text: str = Field(description="Question prompt")
    question_type: str = Field(
        default="multiple_choice", description="multiple_choice or descriptive"
    )
    options: list[str] = Field(
        default_factory=list, description="Answer options for multiple choice questions"
    )
    correct_answer: str = Field(description="Proposed correct answer or key points")
    explanation: str | None = Field(
        default=None, description="Explanation or reasoning for the answer"
    )
    passages: list[EvidenceItem] = Field(
        default_factory=list, description="Passages retrieved from RAG"
    )
    citations: list[str] = Field(
        default_factory=list, description="Citations attached to the question"
    )


class VerificationResult(BaseModel):
    """Verification outcome for an individual question."""

    question_id: str
    verdict: VerificationVerdict
    confidence_score: float = Field(
        ge=0.0, le=1.0, description="Verification confidence score (0.0 to 1.0)"
    )
    is_supported: bool = Field(description="True if supported by the evidence, False otherwise")
    conflict_detected: bool = Field(
        default=False, description="True if evidence contains contradictory claims"
    )
    findings: list[str] = Field(
        default_factory=list, description="Specific analytical findings and observations"
    )
    supporting_citations: list[str] = Field(
        default_factory=list, description="Citations that support the question"
    )
    conflicting_citations: list[str] = Field(
        default_factory=list, description="Citations that contain conflicting statements"
    )
    recommended_action: str = Field(
        default="", description="Recommended action (e.g. approve, revise, escalate)"
    )


class VerificationResponse(BaseModel):
    """Top-level verification response from the A2A specialist."""

    request_id: str
    specialist_name: str = "Question Verification Specialist"
    overall_verdict: VerificationVerdict
    results: list[VerificationResult] = Field(default_factory=list)
    summary: str = Field(description="Summary of findings and verification reasoning")
    evidence_analyzed_count: int = Field(default=0)
    requires_escalation: bool = Field(default=False)
