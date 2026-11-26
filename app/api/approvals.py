"""API endpoints for Human-in-the-Loop teacher approval."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_teacher
from app.logging_config import get_logger
from app.schemas.approval import (
    ApprovalDecisionResponse,
    ApprovalDetailsResponse,
    ApprovalHistoryItem,
    ApprovalItemResponse,
    TeacherDecisionRequest,
)
from app.schemas.common import TeacherIdentity
from app.services.approval_service import ApprovalService

logger = get_logger(__name__)

router = APIRouter(prefix="/approvals", tags=["Teacher Approvals"])

TeacherDep = Annotated[TeacherIdentity, Depends(require_teacher)]
DbDep = Annotated[Session, Depends(get_db)]


@router.get("/pending", response_model=list[ApprovalItemResponse])
def get_pending_approvals(
    teacher: TeacherDep,
    db: DbDep,
) -> list[ApprovalItemResponse]:
    """Retrieve all study generation runs paused and awaiting teacher approval."""
    service = ApprovalService(db)
    return service.list_pending_approvals(teacher_id=teacher.name)


@router.get("/{approval_id}", response_model=ApprovalDetailsResponse)
def get_approval_details(
    approval_id: str,
    teacher: TeacherDep,
    db: DbDep,
) -> ApprovalDetailsResponse:
    """Retrieve full details of an approval item for teacher review."""
    service = ApprovalService(db)
    try:
        return service.get_approval_details(approval_id)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc


@router.post("/{approval_id}/decision", response_model=ApprovalDecisionResponse)
def submit_teacher_decision(
    approval_id: str,
    payload: TeacherDecisionRequest,
    teacher: TeacherDep,
    db: DbDep,
) -> ApprovalDecisionResponse:
    """Submit a teacher's decision (APPROVE, REJECT, or REQUEST_REVISION) and resume the LangGraph workflow."""
    if payload.decision == "REJECT" and not payload.comments:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="A rejection reason/comment is required when rejecting generated materials.",
        )
    if payload.decision == "REQUEST_REVISION" and not payload.comments:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Revision instructions are required when requesting a revision.",
        )

    service = ApprovalService(db)
    try:
        return service.submit_decision(
            approval_id=approval_id,
            teacher_id=teacher.name,
            decision_req=payload,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.get("/{approval_id}/history", response_model=list[ApprovalHistoryItem])
def get_approval_history(
    approval_id: str,
    teacher: TeacherDep,
    db: DbDep,
) -> list[ApprovalHistoryItem]:
    """Retrieve auditable decision and revision history for a generation request."""
    service = ApprovalService(db)
    return service.get_approval_history(approval_id)
