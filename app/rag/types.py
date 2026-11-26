"""Shared RAG data types.

These models are the contract between ingestion, chunking, embeddings, vector
storage, retrieval, citations, and the future CrewAI agents.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class TextChunk(BaseModel):
    """A page-bounded, citation-ready chunk of document text."""

    model_config = ConfigDict(frozen=True)

    document_id: str
    document_name: str
    page_number: int = Field(ge=1)
    chunk_id: str
    chunk_text: str
    section_name: str | None = None
    chunk_index: int = Field(ge=0)
    char_start: int = Field(ge=0)
    char_end: int = Field(ge=0)
    subject: str | None = None
    chapter: str | None = None
    citation: str


class Citation(BaseModel):
    """A citation tied to the exact chunk it came from."""

    model_config = ConfigDict(frozen=True)

    citation: str
    document_id: str
    document_name: str
    page_number: int = Field(ge=1)
    section_name: str | None = None
    chunk_id: str


class RetrievedPassage(BaseModel):
    """A passage returned by semantic retrieval."""

    chunk_id: str
    document_id: str
    document_name: str
    page_number: int = Field(ge=1)
    section_name: str | None = None
    text: str
    score: float
    distance: float
    citation: str


class RetrievalResult(BaseModel):
    """Outcome of a retrieval request, including the evidence decision."""

    query: str
    passages: list[RetrievedPassage] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)
    sufficient_evidence: bool
    reason: str
    top_k: int
    min_score: float
    document_id: str | None = None
    filters: dict[str, str | int | float | bool] = Field(default_factory=dict)

    @property
    def citation_strings(self) -> list[str]:
        return [citation.citation for citation in self.citations]


class GroundedContext(BaseModel):
    """Grounded context ready for an agent prompt."""

    query: str
    context_text: str
    passages: list[RetrievedPassage]
    citations: list[Citation]
    sufficient_evidence: bool
    reason: str


class GroundedAnswer(BaseModel):
    """Extractive, citation-backed answer.

    Phase 2 does not synthesize new prose with an LLM; it returns verbatim
    grounded extracts. Phase 3 agents may build richer answers on top of the
    same context.
    """

    query: str
    answer: str | None
    answer_type: str = "extractive_grounded_extract"
    sufficient_evidence: bool
    reason: str
    citations: list[Citation] = Field(default_factory=list)
    passages: list[RetrievedPassage] = Field(default_factory=list)


class IngestionOutcome(BaseModel):
    """Result of ingesting a PDF."""

    document_id: str
    document_name: str
    duplicate: bool
    status: str
    page_count: int
    chunk_count: int
    empty_pages: list[int] = Field(default_factory=list)
    image_only_pages: list[int] = Field(default_factory=list)
    sections: list[str] = Field(default_factory=list)
    message: str
