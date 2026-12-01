"""Service managing human teacher approval workflows and LangGraph interrupt resumption."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from langgraph.types import Command
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.base import new_uuid
from app.logging_config import get_logger
from app.models.approval import TeacherApproval
from app.models.generation import GenerationRequest
from app.rag.service import RAGService
from app.schemas.approval import (
    ApprovalDecisionResponse,
    ApprovalDetailsResponse,
    ApprovalHistoryItem,
    ApprovalItemResponse,
    TeacherDecisionRequest,
)
from app.workflow.checkpointer import get_checkpointer
from app.workflow.graph import build_study_generation_graph

logger = get_logger(__name__)


class ApprovalService:
    """Business logic for querying, inspecting, and resuming interrupted human approvals."""

    def __init__(
        self,
        session: Session,
        *,
        settings: Settings | None = None,
        rag_service: RAGService | None = None,
        llm: Any | None = None,
        checkpointer: Any | None = None,
        specialist_client: Any | None = None,
    ) -> None:
        self.session = session
        self.settings = settings or get_settings()
        self.rag_service = rag_service or RAGService(session, settings=self.settings)
        self.llm = llm
        self.checkpointer = checkpointer or get_checkpointer(self.settings)
        self.graph = build_study_generation_graph(
            self.rag_service,
            llm=self.llm,
            checkpointer=self.checkpointer,
            specialist_client=specialist_client,
        )

    def list_pending_approvals(self, teacher_id: str) -> list[ApprovalItemResponse]:
        """Return all generation requests currently waiting at the human_approval interrupt."""
        stmt = (
            select(GenerationRequest)
            .where(GenerationRequest.status == "waiting_for_approval")
            .order_by(GenerationRequest.created_at.desc())
        )
        rows = self.session.scalars(stmt).all()

        items: list[ApprovalItemResponse] = []
        for req in rows:
            config = {"configurable": {"thread_id": req.id}}
            snapshot = self.graph.get_state(config)
            # Check if graph is actually paused at human_approval
            is_paused = snapshot and "human_approval" in (snapshot.next or ())
            if is_paused:
                doc_name = (
                    snapshot.values.get("document_name", "")
                    if snapshot and snapshot.values
                    else req.chapter_topic
                )
                rev_count = (
                    snapshot.values.get("revision_count", 0) if snapshot and snapshot.values else 0
                )
                items.append(
                    ApprovalItemResponse(
                        approval_id=req.id,
                        request_id=req.id,
                        thread_id=req.id,
                        document_name=doc_name or req.chapter_topic,
                        chapter_name=req.chapter_topic,
                        workflow_status="waiting_for_approval",
                        revision_count=rev_count,
                        created_at=req.created_at,
                        can_decide=True,
                    )
                )
        return items

    def get_approval_details(self, approval_id: str) -> ApprovalDetailsResponse:
        """Fetch full review details from the LangGraph snapshot for the teacher."""
        req = self.session.get(GenerationRequest, approval_id)
        if not req:
            raise ValueError(f"Approval request '{approval_id}' not found.")

        config = {"configurable": {"thread_id": approval_id}}
        snapshot = self.graph.get_state(config)
        vals = snapshot.values if snapshot and snapshot.values else {}

        # If interrupted, inspect interrupt payload
        interrupt_val = {}
        if snapshot and snapshot.tasks:
            for t in snapshot.tasks:
                if t.interrupts:
                    interrupt_val = t.interrupts[0].value
                    break

        study_notes = vals.get("study_notes")
        quiz = vals.get("quiz_generation")
        accuracy_review = vals.get("accuracy_review")

        notes_dict = (
            study_notes.model_dump()
            if hasattr(study_notes, "model_dump")
            else (study_notes or req.notes_json)
        )
        quiz_dict = quiz.model_dump() if hasattr(quiz, "model_dump") else (quiz or req.quiz_json)
        review_dict = (
            accuracy_review.model_dump()
            if hasattr(accuracy_review, "model_dump")
            else (accuracy_review or req.review_json)
        )

        return ApprovalDetailsResponse(
            approval_id=req.id,
            request_id=req.id,
            thread_id=req.id,
            document_name=vals.get("document_name")
            or interrupt_val.get("document_name")
            or req.chapter_topic,
            chapter_name=req.chapter_topic,
            workflow_status=vals.get("workflow_status", req.status),
            revision_count=vals.get("revision_count", 0),
            maximum_revisions=vals.get("maximum_revisions", self.settings.max_revision_attempts),
            study_notes=notes_dict,
            quiz=quiz_dict,
            accuracy_review=review_dict,
            specialist_verification=vals.get("specialist_verification"),
            citations=vals.get("citations", []),
            conflict_detected=vals.get("conflict_detected", False),
            conflict_details=vals.get("conflict_details"),
            approval_history=vals.get("approval_history", []),
            created_at=req.created_at,
        )

    def submit_decision(
        self,
        approval_id: str,
        teacher_id: str,
        decision_req: TeacherDecisionRequest,
    ) -> ApprovalDecisionResponse:
        """Submit teacher decision and resume the paused LangGraph workflow."""
        req = self.session.get(GenerationRequest, approval_id)
        if not req:
            raise ValueError(f"Approval request '{approval_id}' not found.")

        config = {"configurable": {"thread_id": approval_id}}
        snapshot = self.graph.get_state(config)
        if not snapshot or "human_approval" not in (snapshot.next or ()):
            raise ValueError(
                f"Workflow '{approval_id}' is not awaiting teacher approval (current status: {req.status})."
            )

        now = datetime.now(UTC)
        current_rev = snapshot.values.get("revision_count", 0) if snapshot.values else 0

        # Record auditable decision in SQLite
        db_approval = TeacherApproval(
            id=new_uuid(),
            request_id=approval_id,
            thread_id=approval_id,
            teacher_id=teacher_id,
            decision=decision_req.decision.value,
            comments=decision_req.comments,
            decision_timestamp=now,
            revision_number=current_rev,
        )
        self.session.add(db_approval)
        self.session.commit()

        # Build payload for Command(resume=...)
        resume_payload = {
            "decision": decision_req.decision.value,
            "teacher_id": teacher_id,
            "comments": decision_req.comments,
            "timestamp": now.isoformat(),
        }

        # Resume the paused LangGraph execution
        self.graph.invoke(Command(resume=resume_payload), config=config)

        # Update GenerationRequest status in database
        post_snapshot = self.graph.get_state(config)
        post_vals = post_snapshot.values if post_snapshot and post_snapshot.values else {}
        is_waiting = bool(post_snapshot and "human_approval" in (post_snapshot.next or ()))
        new_status = (
            "waiting_for_approval" if is_waiting else post_vals.get("workflow_status", "completed")
        )

        req.status = new_status
        if new_status in ("completed", "rejected", "escalated"):
            req.completed_at = now
        self.session.commit()

        # If approved and n8n webhook is configured, trigger delivery only with configured recipient
        if decision_req.decision.value == "APPROVE" and self.settings.n8n_webhook_url:
            recipient = self.settings.email_test_inbox
            if not recipient or not str(recipient).strip():
                logger.warning(
                    "Automated delivery blocked after approval for %s: EMAIL_TEST_INBOX is not configured.",
                    approval_id,
                )
            else:
                try:
                    from app.services.automation_service import AutomationService

                    auto_service = AutomationService(self.session, settings=self.settings)
                    auto_service.trigger_delivery(
                        request_id=approval_id,
                        recipient_email=str(recipient).strip(),
                    )
                except Exception as e:
                    # Do not block approval resumption if webhook notification fails
                    logger.warning("Auto-trigger of delivery after approval failed: %s", e)

        msg = f"Teacher decision '{decision_req.decision.value}' recorded. Workflow transitioned to '{new_status}'."

        return ApprovalDecisionResponse(
            approval_id=approval_id,
            request_id=approval_id,
            decision=decision_req.decision.value,
            teacher_id=teacher_id,
            comments=decision_req.comments,
            decision_timestamp=now,
            workflow_status=new_status,
            approval_status=post_vals.get("approval_status", "pending"),
            revisions_performed=post_vals.get("revision_count", current_rev),
            message=msg,
        )

    def get_approval_history(self, approval_id: str) -> list[ApprovalHistoryItem]:
        """Fetch complete auditable history of decisions made on this request."""
        stmt = (
            select(TeacherApproval)
            .where(TeacherApproval.request_id == approval_id)
            .order_by(TeacherApproval.created_at.asc())
        )
        rows = self.session.scalars(stmt).all()
        return [
            ApprovalHistoryItem(
                id=r.id,
                request_id=r.request_id,
                teacher_id=r.teacher_id,
                decision=r.decision,
                comments=r.comments,
                decision_timestamp=r.decision_timestamp,
                revision_number=r.revision_number,
                created_at=r.created_at,
            )
            for r in rows
        ]
