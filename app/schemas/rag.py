"""Pydantic schemas for RAG retrieval and grounded answers."""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.rag.types import (
    Citation,
    GroundedAnswer,
    GroundedContext,
    RetrievalResult,
    RetrievedPassage,
)


class RetrievalRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    document_id: str | None = None
    top_k: int | None = Field(default=None, ge=1, le=20)
    min_score: float | None = Field(default=None, ge=0.0, le=1.0)
    filters: dict[str, str | int | float | bool] | None = None


class CitationResponse(BaseModel):
    citation: str
    document_id: str
    document_name: str
    page_number: int
    section_name: str | None = None
    chunk_id: str


class PassageResponse(BaseModel):
    chunk_id: str
    document_id: str
    document_name: str
    page_number: int
    section_name: str | None = None
    text: str
    score: float
    distance: float
    citation: str


class RetrievalResponse(BaseModel):
    query: str
    sufficient_evidence: bool
    reason: str
    document_id: str | None = None
    filters: dict[str, str | int | float | bool] = Field(default_factory=dict)
    top_k: int
    min_score: float
    passages: list[PassageResponse] = Field(default_factory=list)
    citations: list[CitationResponse] = Field(default_factory=list)
    citation_strings: list[str] = Field(default_factory=list)


class AskResponse(BaseModel):
    query: str
    answer: str | None
    answer_type: str = "extractive_grounded_extract"
    sufficient_evidence: bool
    reason: str
    citations: list[CitationResponse] = Field(default_factory=list)
    citation_strings: list[str] = Field(default_factory=list)
    passages: list[PassageResponse] = Field(default_factory=list)
    context: str


def citation_response(citation: Citation) -> CitationResponse:
    return CitationResponse(
        citation=citation.citation,
        document_id=citation.document_id,
        document_name=citation.document_name,
        page_number=citation.page_number,
        section_name=citation.section_name,
        chunk_id=citation.chunk_id,
    )


def passage_response(passage: RetrievedPassage) -> PassageResponse:
    return PassageResponse(
        chunk_id=passage.chunk_id,
        document_id=passage.document_id,
        document_name=passage.document_name,
        page_number=passage.page_number,
        section_name=passage.section_name,
        text=passage.text,
        score=passage.score,
        distance=passage.distance,
        citation=passage.citation,
    )


def retrieval_response(result: RetrievalResult) -> RetrievalResponse:
    return RetrievalResponse(
        query=result.query,
        sufficient_evidence=result.sufficient_evidence,
        reason=result.reason,
        document_id=result.document_id,
        filters=result.filters,
        top_k=result.top_k,
        min_score=result.min_score,
        passages=[passage_response(passage) for passage in result.passages],
        citations=[citation_response(citation) for citation in result.citations],
        citation_strings=result.citation_strings,
    )


def ask_response(answer: GroundedAnswer, *, context: GroundedContext) -> AskResponse:
    return AskResponse(
        query=answer.query,
        answer=answer.answer,
        answer_type=answer.answer_type,
        sufficient_evidence=answer.sufficient_evidence,
        reason=answer.reason,
        citations=[citation_response(citation) for citation in answer.citations],
        citation_strings=[citation.citation for citation in answer.citations],
        passages=[passage_response(passage) for passage in answer.passages],
        context=context.context_text,
    )
