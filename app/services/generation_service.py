"""Generation service managing study generation requests and executions."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.schemas import (
    AccuracyReview,
    AgentExecutionResult,
    GenerationPreviewResponse,
    GenerationRunResponse,
    QuizGeneration,
    StudyGenerationResult,
    StudyNotes,
)
from app.config import Settings, get_settings
from app.crew.study_crew import StudyGenerationCrew
from app.models.document import Document
from app.models.generation import AgentExecutionRecord, GenerationRequest
from app.rag.errors import DocumentNotFoundError
from app.rag.service import RAGService
from app.workflow.service import WorkflowExecutionService


class GenerationService:
    """Service layer for previewing, launching, and tracking agent generations via LangGraph."""

    def __init__(
        self,
        session: Session,
        *,
        settings: Settings | None = None,
        rag_service: RAGService | None = None,
        crew: StudyGenerationCrew | None = None,
        workflow_service: WorkflowExecutionService | None = None,
    ) -> None:
        self.session = session
        self.settings = settings or get_settings()
        self.rag_service = rag_service or RAGService(session, settings=self.settings)
        self.crew = crew or StudyGenerationCrew(
            self.rag_service,
            settings=self.settings,
            db_session=self.session,
        )
        self.workflow_service = workflow_service or WorkflowExecutionService(
            session,
            settings=self.settings,
            rag_service=self.rag_service,
        )

    def preview(
        self,
        document_id: str,
        chapter_topic: str,
        *,
        mcq_count: int = 3,
        descriptive_count: int = 2,
        difficulty: str = "Medium",
    ) -> GenerationPreviewResponse:
        """Preview available RAG evidence before running agent generation."""
        doc = self.session.get(Document, document_id)
        if not doc:
            raise DocumentNotFoundError(f"Document '{document_id}' not found.")

        # Query RAG service for evidence if gemini is configured, else fallback
        try:
            result = self.rag_service.retrieve(
                query=chapter_topic,
                document_id=document_id,
                top_k=5,
            )
            available = result.sufficient_evidence
            count = len(result.passages)
            samples = [p.text[:200] for p in result.passages[:3]]
            citations = [c.citation for c in result.citations]
        except Exception:
            available = False
            count = 0
            samples = []
            citations = []

        return GenerationPreviewResponse(
            document_id=doc.id,
            document_name=doc.original_filename,
            chapter_topic=chapter_topic,
            available_evidence=available,
            evidence_count=count,
            sample_passages=samples,
            citations=citations,
            planned_mcq_count=mcq_count,
            planned_descriptive_count=descriptive_count,
            planned_difficulty=difficulty,
        )

    def start_generation(
        self,
        document_id: str,
        chapter_topic: str,
        *,
        mcq_count: int = 3,
        descriptive_count: int = 2,
        difficulty: str = "Medium",
    ) -> GenerationRunResponse:
        """Create a generation request and trigger LangGraph workflow execution."""
        return self.workflow_service.run_generation_workflow(
            document_id=document_id,
            chapter_topic=chapter_topic,
            mcq_count=mcq_count,
            descriptive_count=descriptive_count,
            difficulty=difficulty,
        )

    def get_generation_result(self, request_id: str) -> StudyGenerationResult:
        """Retrieve the generation record, notes, quiz, and reviewer verdict."""
        req = self.session.get(GenerationRequest, request_id)
        if not req:
            raise DocumentNotFoundError(f"Generation request '{request_id}' not found.")

        notes = StudyNotes.model_validate(req.notes_json) if req.notes_json else None
        quiz = QuizGeneration.model_validate(req.quiz_json) if req.quiz_json else None
        review = AccuracyReview.model_validate(req.review_json) if req.review_json else None

        records = self.get_agent_executions(request_id)

        return StudyGenerationResult(
            request_id=req.id,
            document_id=req.document_id,
            chapter_topic=req.chapter_topic,
            status=req.status,
            study_notes=notes,
            quiz=quiz,
            review=review,
            execution_history=records,
            created_at=req.created_at,
            completed_at=req.completed_at,
        )

    def get_agent_executions(self, request_id: str) -> list[AgentExecutionResult]:
        """Retrieve audit history for each agent in this generation request."""
        db_records = list(
            self.session.scalars(
                select(AgentExecutionRecord)
                .where(AgentExecutionRecord.request_id == request_id)
                .order_by(AgentExecutionRecord.started_at)
            )
        )
        return [
            AgentExecutionResult(
                agent_name=r.agent_name,
                task_name=r.task_name,
                status=r.status,  # type: ignore[arg-type]
                started_at=r.started_at,
                completed_at=r.completed_at,
                duration_seconds=r.duration_seconds,
                input_summary=r.input_summary,
                output_summary=r.output_summary,
                output_json=r.output_json,
                error_details=r.error_details,
            )
            for r in db_records
        ]
