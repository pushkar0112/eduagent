"""FastAPI routes for multi-agent study material and quiz generation."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.agents.schemas import (
    AgentExecutionResult,
    GenerationPreviewRequest,
    GenerationPreviewResponse,
    GenerationRunRequest,
    GenerationRunResponse,
    StudyGenerationResult,
)
from app.api.deps import get_db, require_teacher
from app.rag.errors import DocumentNotFoundError, RAGError
from app.services.generation_service import GenerationService
from app.workflow.schemas import WorkflowStateResponse

router = APIRouter(prefix="/generation", tags=["generation"])


def get_generation_service(session: Annotated[Session, Depends(get_db)]) -> GenerationService:
    return GenerationService(session)


GenerationServiceDep = Annotated[GenerationService, Depends(get_generation_service)]
TeacherDep = Annotated[object, Depends(require_teacher)]


@router.post(
    "/preview",
    response_model=GenerationPreviewResponse,
    summary="Preview RAG evidence before running generation",
)
def preview_generation(
    payload: GenerationPreviewRequest,
    service: GenerationServiceDep,
) -> GenerationPreviewResponse:
    try:
        return service.preview(
            document_id=payload.document_id,
            chapter_topic=payload.chapter_topic,
            mcq_count=payload.mcq_count,
            descriptive_count=payload.descriptive_count,
            difficulty=payload.difficulty.value,
        )
    except DocumentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except RAGError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post(
    "/run",
    response_model=GenerationRunResponse,
    summary="Launch CrewAI study material and quiz generation",
)
def run_generation(
    payload: GenerationRunRequest,
    service: GenerationServiceDep,
    _teacher: TeacherDep,
) -> GenerationRunResponse:
    try:
        return service.start_generation(
            document_id=payload.document_id,
            chapter_topic=payload.chapter_topic,
            mcq_count=payload.mcq_count,
            descriptive_count=payload.descriptive_count,
            difficulty=payload.difficulty.value,
        )
    except DocumentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except RAGError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get(
    "/{request_id}",
    response_model=StudyGenerationResult,
    summary="Get generation request status and result",
)
def get_generation(
    request_id: str,
    service: GenerationServiceDep,
) -> StudyGenerationResult:
    try:
        return service.get_generation_result(request_id)
    except DocumentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get(
    "/{request_id}/agents",
    response_model=list[AgentExecutionResult],
    summary="Get agent execution audit history for a request",
)
def get_generation_agents(
    request_id: str,
    service: GenerationServiceDep,
) -> list[AgentExecutionResult]:
    try:
        # Check request exists
        service.get_generation_result(request_id)
        return service.get_agent_executions(request_id)
    except DocumentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get(
    "/{request_id}/workflow",
    response_model=WorkflowStateResponse,
    summary="Get full LangGraph checkpoint state for a request",
)
def get_generation_workflow_state(
    request_id: str,
    service: GenerationServiceDep,
) -> WorkflowStateResponse:
    try:
        return service.workflow_service.get_workflow_state(request_id)
    except DocumentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get(
    "/{request_id}/result",
    response_model=StudyGenerationResult,
    summary="Get full study generation results and review",
)
def get_generation_full_result(
    request_id: str,
    service: GenerationServiceDep,
) -> StudyGenerationResult:
    try:
        return service.get_generation_result(request_id)
    except DocumentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
