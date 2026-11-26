"""CrewAI tools connecting agents to the Phase 2 RAG service."""

from __future__ import annotations

from typing import Any

from crewai.tools import BaseTool
from pydantic import BaseModel, Field

from app.rag.service import RAGService


class RAGRetrievalInput(BaseModel):
    query: str = Field(description="The semantic search query to look up in the course material")
    document_id: str | None = Field(
        default=None, description="Optional document ID to restrict search to"
    )
    top_k: int = Field(default=5, ge=1, le=15, description="Number of passages to retrieve")


class RAGRetrievalTool(BaseTool):
    """CrewAI tool that queries the persistent RAG service and returns verified passages with citations."""

    name: str = "rag_retrieval_tool"
    description: str = (
        "Search course textbook materials using semantic retrieval. "
        "Returns grounded textbook passages, exact page numbers, section titles, and source citations."
    )
    args_schema: type[BaseModel] = RAGRetrievalInput
    rag_service: Any = Field(default=None, exclude=True)
    default_document_id: str | None = Field(default=None, exclude=True)

    def __init__(
        self, rag_service: RAGService, *, default_document_id: str | None = None, **kwargs: Any
    ) -> None:
        super().__init__(**kwargs)
        self.rag_service = rag_service
        self.default_document_id = default_document_id

    def _run(self, query: str, document_id: str | None = None, top_k: int = 5) -> str:
        doc_id = document_id or self.default_document_id
        try:
            result = self.rag_service.retrieve(
                query=query,
                document_id=doc_id,
                top_k=top_k,
            )
            if not result.sufficient_evidence:
                return (
                    f"INSUFFICIENT EVIDENCE for query '{query}'. "
                    f"Reason: {result.reason}. "
                    "Do NOT invent facts, citations, or answers for this query."
                )

            formatted_passages: list[str] = []
            for idx, passage in enumerate(result.passages, start=1):
                formatted_passages.append(
                    f"--- Passage {idx} ---\n"
                    f"Citation: {passage.citation}\n"
                    f"Page: {passage.page_number} | Section: {passage.section_name or 'General'}\n"
                    f"Relevance Score: {passage.score:.4f}\n"
                    f"Content:\n{passage.text.strip()}"
                )
            return "\n\n".join(formatted_passages)
        except Exception as exc:
            return f"Error retrieving passages for query '{query}': {exc}"
