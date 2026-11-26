"""RAG retrieval and grounded-extract endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import require_teacher
from app.rag.dependencies import RAGServiceDep
from app.rag.errors import RAGError
from app.rag.retrieval import build_grounded_context
from app.schemas.rag import (
    AskResponse,
    RetrievalRequest,
    RetrievalResponse,
    ask_response,
    retrieval_response,
)

router = APIRouter(
    prefix="/rag",
    tags=["rag"],
    dependencies=[Depends(require_teacher)],
)


@router.post("/retrieve", response_model=RetrievalResponse)
def retrieve(payload: RetrievalRequest, service: RAGServiceDep) -> RetrievalResponse:
    """Return grounded passages and citations, or an explicit insufficient-evidence result."""
    try:
        result = service.retrieve(
            payload.query,
            document_id=payload.document_id,
            top_k=payload.top_k,
            filters=payload.filters,
            min_score=payload.min_score,
        )
    except RAGError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return retrieval_response(result)


@router.post("/ask", response_model=AskResponse)
def ask(payload: RetrievalRequest, service: RAGServiceDep) -> AskResponse:
    """Return a verbatim, citation-backed extract from retrieved passages.

    Phase 2 deliberately does not synthesize prose with an LLM. This endpoint
    proves grounding, citation generation, and insufficient-evidence handling.
    """
    try:
        result = service.retrieve(
            payload.query,
            document_id=payload.document_id,
            top_k=payload.top_k,
            filters=payload.filters,
            min_score=payload.min_score,
        )
        answer = service.answer_from_result(result)
        context = build_grounded_context(result)
    except RAGError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return ask_response(answer, context=context)
