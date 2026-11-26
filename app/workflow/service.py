"""Workflow execution service orchestrating LangGraph execution and state persistence."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.agents.schemas import (
    AgentExecutionResult,
    GenerationRunResponse,
)
from app.config import Settings, get_settings
from app.db.base import new_uuid
from app.models.document import Document
from app.models.generation import AgentExecutionRecord, GenerationRequest
from app.rag.errors import DocumentNotFoundError
from app.rag.service import RAGService
from app.workflow.checkpointer import get_checkpointer
from app.workflow.graph import build_study_generation_graph
from app.workflow.schemas import WorkflowStateResponse
from app.workflow.state import EduAgentWorkflowState


class WorkflowExecutionService:
    """Service handling LangGraph workflow runs, state inspection, and resumption."""

    def __init__(
        self,
        session: Session,
        *,
        settings: Settings | None = None,
        rag_service: RAGService | None = None,
        llm: Any | None = None,
        checkpointer: Any | None = None,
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
        )

    def run_generation_workflow(
        self,
        document_id: str,
        chapter_topic: str,
        *,
        mcq_count: int = 3,
        descriptive_count: int = 2,
        difficulty: str = "Medium",
        request_id: str | None = None,
    ) -> GenerationRunResponse:
        """Execute the LangGraph study generation workflow from start to terminal state."""
        doc = self.session.get(Document, document_id)
        if not doc:
            raise DocumentNotFoundError(f"Document '{document_id}' not found.")

        req_id = request_id or new_uuid()
        req = GenerationRequest(
            id=req_id,
            document_id=document_id,
            chapter_topic=chapter_topic,
            mcq_count=mcq_count,
            descriptive_count=descriptive_count,
            difficulty=difficulty,
            status="running",
            started_at=datetime.now(UTC),
        )
        self.session.add(req)
        self.session.commit()

        initial_state: EduAgentWorkflowState = {
            "request_id": req_id,
            "document_id": document_id,
            "document_name": doc.original_filename,
            "chapter_name": chapter_topic,
            "user_request": f"Generate notes and quiz for {chapter_topic}",
            "question_count": mcq_count + descriptive_count,
            "mcq_count": mcq_count,
            "descriptive_count": descriptive_count,
            "difficulty_distribution": difficulty,
            "retrieved_passages": [],
            "citations": [],
            "evidence_sufficient": True,
            "study_notes": None,
            "quiz_generation": None,
            "accuracy_review": None,
            "reviewer_verdict": None,
            "revision_instructions": [],
            "revision_count": 0,
            "maximum_revisions": self.settings.max_revision_attempts,
            "conflict_detected": False,
            "conflict_details": None,
            "specialist_verification": None,
            "approval_status": "pending",
            "human_feedback": None,
            "final_output": None,
            "workflow_status": "initialized",
            "execution_history": [],
            "errors": [],
        }

        # In unit tests or mock runs, if llm is provided or running in test mode with mock rag, proceed
        if (
            not self.settings.gemini_configured
            and self.llm is None
            and self.settings.app_env != "test"
        ):
            req.status = "failed"
            req.error_message = "Google Gemini credentials not configured. Live generation blocked."
            req.completed_at = datetime.now(UTC)
            self.session.commit()
            return GenerationRunResponse(
                request_id=req_id,
                document_id=document_id,
                chapter_topic=chapter_topic,
                status="failed",
                message="Google Gemini credentials not configured.",
            )

        config = {"configurable": {"thread_id": req_id}}

        try:
            final_state = self.graph.invoke(initial_state, config=config)

            # Check if workflow paused at human_approval interrupt
            snapshot = self.graph.get_state(config)
            is_waiting = snapshot and "human_approval" in (snapshot.next or ())
            current_status = (
                "waiting_for_approval"
                if is_waiting
                else final_state.get("workflow_status", "completed")
            )

            # Persist agent audit records in SQLite
            history: list[AgentExecutionResult] = final_state.get("execution_history", [])
            for h in history:
                db_record = AgentExecutionRecord(
                    id=new_uuid(),
                    request_id=req_id,
                    agent_name=h.agent_name,
                    task_name=h.task_name,
                    status=h.status,
                    input_summary=h.input_summary,
                    output_summary=h.output_summary,
                    output_json=h.output_json,
                    started_at=h.started_at,
                    completed_at=h.completed_at,
                    duration_seconds=h.duration_seconds,
                )
                self.session.add(db_record)

            notes = final_state.get("study_notes")
            quiz = final_state.get("quiz_generation")
            review = final_state.get("accuracy_review")

            req.status = current_status
            req.notes_json = notes.model_dump() if notes else None
            req.quiz_json = quiz.model_dump() if quiz else None
            req.review_json = review.model_dump() if review else None
            if not is_waiting:
                req.completed_at = datetime.now(UTC)
            self.session.commit()

            return GenerationRunResponse(
                request_id=req_id,
                document_id=document_id,
                chapter_topic=chapter_topic,
                status=req.status,
                message=f"Workflow executed to status: {req.status}",
            )
        except Exception as exc:
            self.session.rollback()
            req = self.session.get(GenerationRequest, req_id)
            if req:
                req.status = "failed"
                req.error_message = str(exc)
                req.completed_at = datetime.now(UTC)
                self.session.commit()
            return GenerationRunResponse(
                request_id=req_id,
                document_id=document_id,
                chapter_topic=chapter_topic,
                status="failed",
                message=f"Workflow error: {exc}",
            )

    def get_workflow_state(self, request_id: str) -> WorkflowStateResponse:
        """Fetch persisted state from the LangGraph checkpointer."""
        config = {"configurable": {"thread_id": request_id}}
        snapshot = self.graph.get_state(config)
        if not snapshot or not snapshot.values:
            # Fall back to database query if checkpointer snapshot missing
            req = self.session.get(GenerationRequest, request_id)
            if not req:
                raise DocumentNotFoundError(f"Workflow '{request_id}' not found.")
            return WorkflowStateResponse(
                request_id=req.id,
                document_id=req.document_id,
                document_name="",
                chapter_name=req.chapter_topic,
                workflow_status=req.status,
                evidence_sufficient=True,
                revision_count=0,
                maximum_revisions=self.settings.max_revision_attempts,
            )

        vals = snapshot.values
        return WorkflowStateResponse(
            request_id=vals.get("request_id", request_id),
            document_id=vals.get("document_id", ""),
            document_name=vals.get("document_name", ""),
            chapter_name=vals.get("chapter_name", ""),
            workflow_status=vals.get("workflow_status", "unknown"),
            evidence_sufficient=vals.get("evidence_sufficient", True),
            revision_count=vals.get("revision_count", 0),
            maximum_revisions=vals.get("maximum_revisions", self.settings.max_revision_attempts),
            reviewer_verdict=vals.get("reviewer_verdict"),
            study_notes=vals.get("study_notes"),
            quiz_generation=vals.get("quiz_generation"),
            accuracy_review=vals.get("accuracy_review"),
            final_output=vals.get("final_output"),
            execution_history=vals.get("execution_history", []),
            errors=vals.get("errors", []),
        )

    def resume_workflow(
        self,
        request_id: str,
        *,
        feedback: str | None = None,
    ) -> WorkflowStateResponse:
        """Resume an interrupted or paused graph from checkpoint."""
        config = {"configurable": {"thread_id": request_id}}
        resume_input = {"human_feedback": feedback} if feedback else None
        self.graph.invoke(resume_input, config=config)
        return self.get_workflow_state(request_id)
