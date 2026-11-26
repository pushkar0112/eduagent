"""LangGraph workflow nodes implementing the study generation pipeline."""

from __future__ import annotations

import contextlib
import uuid
from datetime import UTC, datetime
from typing import Any

from crewai import Crew, Process, Task
from crewai.tasks.task_output import TaskOutput

from app.a2a.specialist_client import SpecialistClient
from app.a2a.specialist_schemas import (
    EvidenceItem,
    VerificationRequest,
    VerificationResponse,
    VerificationVerdict,
)
from app.agents.accuracy_reviewer import create_accuracy_reviewer_agent
from app.agents.content_analyst import create_content_analyst_agent
from app.agents.prompts import (
    ACCURACY_REVIEWER_EXPECTED_OUTPUT,
    ACCURACY_REVIEWER_TASK_DESCRIPTION,
    CONTENT_ANALYST_EXPECTED_OUTPUT,
    CONTENT_ANALYST_TASK_DESCRIPTION,
    QUIZ_CREATOR_EXPECTED_OUTPUT,
    QUIZ_CREATOR_TASK_DESCRIPTION,
)
from app.agents.quiz_creator import create_quiz_creator_agent
from app.agents.schemas import (
    AccuracyReview,
    AgentExecutionResult,
    QuizGeneration,
    StudyNotes,
)
from app.agents.tools import RAGRetrievalTool
from app.config import get_settings
from app.logging_config import get_logger
from app.rag.service import RAGService
from app.workflow.state import EduAgentWorkflowState

logger = get_logger(__name__)


def make_execution_event(
    agent_name: str,
    task_name: str,
    status: str,
    input_summary: str,
    output_summary: str,
    output_json: dict[str, Any] | None = None,
    duration_seconds: float = 0.0,
) -> AgentExecutionResult:
    now = datetime.now(UTC)
    return AgentExecutionResult(
        agent_name=agent_name,
        task_name=task_name,
        status=status,  # type: ignore[arg-type]
        started_at=now,
        completed_at=now,
        duration_seconds=duration_seconds,
        input_summary=input_summary[:300],
        output_summary=output_summary[:300],
        output_json=output_json,
    )


class WorkflowNodeFactory:
    """Factory creating executable LangGraph node functions bound to services."""

    def __init__(
        self,
        rag_service: RAGService,
        *,
        llm: Any | None = None,
        specialist_client: SpecialistClient | None = None,
    ) -> None:
        self.rag_service = rag_service
        self.llm = llm
        self.specialist_client = specialist_client or SpecialistClient()
        self.settings = get_settings()

    # ------------------------------------------------------------- Node A
    def rag_retrieval_node(self, state: EduAgentWorkflowState) -> dict[str, Any]:
        """Node A: Retrieve relevant textbook passages and citations from RAG."""
        document_id = state.get("document_id", "")
        chapter_name = state.get("chapter_name", "")
        logger.info("[Node: RAG Retrieval] query=%s doc=%s", chapter_name, document_id)

        try:
            result = self.rag_service.retrieve(
                query=chapter_name,
                document_id=document_id if document_id else None,
                top_k=6,
            )
            passages_data = [
                {
                    "chunk_id": p.chunk_id,
                    "text": p.text,
                    "page_number": p.page_number,
                    "section_name": p.section_name,
                    "score": p.score,
                    "citation": p.citation,
                }
                for p in result.passages
            ]
            citations = [c.citation for c in result.citations]
            sufficient = result.sufficient_evidence and len(passages_data) > 0

            event = make_execution_event(
                agent_name="RAG Service",
                task_name="rag_retrieval",
                status="completed" if sufficient else "failed",
                input_summary=f"Query: {chapter_name}",
                output_summary=f"Retrieved {len(passages_data)} passages. Sufficient: {sufficient}",
                output_json={"citations": citations, "count": len(passages_data)},
            )

            updates: dict[str, Any] = {
                "retrieved_passages": passages_data,
                "citations": citations,
                "evidence_sufficient": sufficient,
                "workflow_status": "analyzing" if sufficient else "escalated",
                "execution_history": [event],
            }
            if not sufficient:
                updates["errors"] = [f"Insufficient evidence for '{chapter_name}'. {result.reason}"]
            return updates
        except Exception as exc:
            logger.exception("Error in rag_retrieval_node")
            event = make_execution_event(
                agent_name="RAG Service",
                task_name="rag_retrieval",
                status="failed",
                input_summary=f"Query: {chapter_name}",
                output_summary=f"Error: {exc}",
            )
            return {
                "evidence_sufficient": False,
                "workflow_status": "failed",
                "execution_history": [event],
                "errors": [str(exc)],
            }

    # ------------------------------------------------------------- Node B
    def content_analysis_node(self, state: EduAgentWorkflowState) -> dict[str, Any]:
        """Node B: Content Analyst extracts study notes using RAG tool."""
        document_id = state.get("document_id", "")
        chapter_name = state.get("chapter_name", "")
        logger.info("[Node: Content Analysis] chapter=%s", chapter_name)

        rag_tool = RAGRetrievalTool(self.rag_service, default_document_id=document_id)
        analyst = create_content_analyst_agent(rag_tool, settings=self.settings, llm=self.llm)

        analysis_task = Task(
            description=CONTENT_ANALYST_TASK_DESCRIPTION.format(
                document_id=document_id,
                chapter_topic=chapter_name,
            ),
            expected_output=CONTENT_ANALYST_EXPECTED_OUTPUT,
            agent=analyst,
            output_pydantic=StudyNotes,
        )

        crew = Crew(agents=[analyst], tasks=[analysis_task], process=Process.sequential)
        crew.kickoff()

        output: StudyNotes | None = None
        t_out: TaskOutput | None = getattr(analysis_task, "output", None)
        if t_out and isinstance(t_out.pydantic, StudyNotes):
            output = t_out.pydantic

        # Fallback if mock or unparsed
        if output is None and t_out and t_out.raw:
            with contextlib.suppress(Exception):
                output = StudyNotes.model_validate_json(t_out.raw)

        event = make_execution_event(
            agent_name=analyst.role,
            task_name="content_analysis",
            status="completed" if output else "failed",
            input_summary=f"Topic: {chapter_name}",
            output_summary=f"Generated notes with {len(output.topic_explanations) if output else 0} topics",
            output_json=output.model_dump() if output else None,
        )

        return {
            "study_notes": output,
            "workflow_status": "generating_quiz" if output else "failed",
            "execution_history": [event],
        }

    # ------------------------------------------------------------- Node C
    def quiz_generation_node(self, state: EduAgentWorkflowState) -> dict[str, Any]:
        """Node C: Quiz Creator generates questions from notes and evidence."""
        chapter_name = state.get("chapter_name", "")
        document_id = state.get("document_id", "")
        mcq_count = state.get("mcq_count", 3)
        descriptive_count = state.get("descriptive_count", 2)
        difficulty = state.get("difficulty_distribution", "Medium")

        logger.info(
            "[Node: Quiz Generation] topic=%s mcq=%s desc=%s",
            chapter_name,
            mcq_count,
            descriptive_count,
        )
        rag_tool = RAGRetrievalTool(self.rag_service, default_document_id=document_id)
        creator = create_quiz_creator_agent(rag_tool, settings=self.settings, llm=self.llm)

        notes_summary = ""
        if state.get("study_notes"):
            notes_summary = f"Study Notes Summary: {state['study_notes'].chapter_summary}"

        quiz_task = Task(
            description=f"{QUIZ_CREATOR_TASK_DESCRIPTION.format(chapter_topic=chapter_name, mcq_count=mcq_count, descriptive_count=descriptive_count, difficulty=difficulty)}\n\nContext:\n{notes_summary}",
            expected_output=QUIZ_CREATOR_EXPECTED_OUTPUT,
            agent=creator,
            output_pydantic=QuizGeneration,
        )

        crew = Crew(agents=[creator], tasks=[quiz_task], process=Process.sequential)
        crew.kickoff()

        output: QuizGeneration | None = None
        t_out: TaskOutput | None = getattr(quiz_task, "output", None)
        if t_out and isinstance(t_out.pydantic, QuizGeneration):
            output = t_out.pydantic
        elif t_out and t_out.raw:
            with contextlib.suppress(Exception):
                output = QuizGeneration.model_validate_json(t_out.raw)

        event = make_execution_event(
            agent_name=creator.role,
            task_name="quiz_generation",
            status="completed" if output else "failed",
            input_summary=f"Generate {mcq_count} MCQs, {descriptive_count} descriptive",
            output_summary=f"Produced {output.total_questions if output else 0} questions",
            output_json=output.model_dump() if output else None,
        )

        return {
            "quiz_generation": output,
            "workflow_status": "reviewing" if output else "failed",
            "execution_history": [event],
        }

    # ------------------------------------------------------------- Node D
    def accuracy_review_node(self, state: EduAgentWorkflowState) -> dict[str, Any]:
        """Node D: Accuracy Reviewer evaluates study notes and quiz questions."""
        chapter_name = state.get("chapter_name", "")
        logger.info("[Node: Accuracy Review] topic=%s", chapter_name)

        reviewer = create_accuracy_reviewer_agent(settings=self.settings, llm=self.llm)

        notes_context = (
            state["study_notes"].model_dump_json() if state.get("study_notes") else "No notes"
        )
        quiz_context = (
            state["quiz_generation"].model_dump_json()
            if state.get("quiz_generation")
            else "No quiz"
        )

        review_task = Task(
            description=f"{ACCURACY_REVIEWER_TASK_DESCRIPTION.format(chapter_topic=chapter_name)}\n\n--- STUDY NOTES ---\n{notes_context}\n\n--- QUIZ QUESTIONS ---\n{quiz_context}",
            expected_output=ACCURACY_REVIEWER_EXPECTED_OUTPUT,
            agent=reviewer,
            output_pydantic=AccuracyReview,
        )

        crew = Crew(agents=[reviewer], tasks=[review_task], process=Process.sequential)
        crew.kickoff()

        review: AccuracyReview | None = None
        t_out: TaskOutput | None = getattr(review_task, "output", None)
        if t_out and isinstance(t_out.pydantic, AccuracyReview):
            review = t_out.pydantic
        elif t_out and t_out.raw:
            with contextlib.suppress(Exception):
                review = AccuracyReview.model_validate_json(t_out.raw)

        verdict: Any = review.overall_verdict.value if review else "ESCALATE"

        event = make_execution_event(
            agent_name=reviewer.role,
            task_name="accuracy_review",
            status="completed",
            input_summary="Audit study notes and quiz questions",
            output_summary=f"Verdict: {verdict}",
            output_json=review.model_dump() if review else None,
        )

        return {
            "accuracy_review": review,
            "reviewer_verdict": verdict,
            "revision_instructions": review.revision_instructions if review else [],
            "execution_history": [event],
        }

    # ------------------------------------------------------------- Node Specialist
    async def specialist_verification_node(self, state: EduAgentWorkflowState) -> dict[str, Any]:
        """Node Specialist: Independent verification of questions and evidence via A2A protocol."""
        logger.info("[Node: Specialist Verification via A2A]")
        quiz = state.get("quiz_generation")
        passages_raw = state.get("retrieved_passages", [])
        request_id = state.get("request_id") or str(uuid.uuid4())

        passages = [
            EvidenceItem(
                chunk_id=str(p.get("chunk_id", "")),
                text=p.get("text", ""),
                page_number=p.get("page_number", 1),
                section_name=p.get("section_name"),
                citation=p.get("citation", ""),
            )
            for p in passages_raw
        ]

        # Select a primary question to verify, or default to general verification
        q_text = "General course concepts"
        correct_ans = ""
        options = []
        if quiz and quiz.mcq_questions:
            first_q = quiz.mcq_questions[0]
            q_text = first_q.question
            correct_ans = first_q.correct_answer
            options = first_q.options
        elif quiz and quiz.descriptive_questions:
            first_desc = quiz.descriptive_questions[0]
            q_text = first_desc.question
            correct_ans = " ".join(first_desc.key_points_expected)

        verification_req = VerificationRequest(
            request_id=request_id,
            question_id="Q1",
            question_text=q_text,
            correct_answer=correct_ans,
            options=options,
            passages=passages,
            citations=state.get("citations", []),
        )

        try:
            card = await self.specialist_client.get_agent_card()
            resp = await self.specialist_client.verify_question(verification_req)
        except Exception as exc:
            logger.error("A2A Specialist invocation failed: %s", exc)
            card = None
            resp = VerificationResponse(
                request_id=request_id,
                overall_verdict=VerificationVerdict.INSUFFICIENT_EVIDENCE,
                summary=f"Specialist unavailable: {exc}",
                requires_escalation=True,
            )

        conflict = resp.overall_verdict == VerificationVerdict.CONFLICTING_EVIDENCE
        conflict_msg = resp.summary if conflict else None

        event = make_execution_event(
            agent_name="Question Verification Specialist (A2A)",
            task_name="specialist_verification",
            status="completed",
            input_summary=f"Verify question '{q_text[:60]}...' against {len(passages)} passages",
            output_summary=f"Verdict: {resp.overall_verdict.value} - Escalation required: {resp.requires_escalation}",
            output_json=resp.model_dump(),
        )

        updates: dict[str, Any] = {
            "specialist_verification": resp.model_dump(),
            "specialist_verification_status": resp.overall_verdict.value,
            "a2a_task_id": resp.request_id,
            "a2a_agent_card": card,
            "conflict_detected": conflict or state.get("conflict_detected", False),
            "conflict_details": conflict_msg or state.get("conflict_details"),
            "execution_history": [event],
        }

        # If conflicting evidence or escalation required, adjust reviewer verdict or instructions
        if resp.requires_escalation or conflict:
            updates["reviewer_verdict"] = "ESCALATE"
            updates["errors"] = [f"Specialist flagged: {resp.summary}"]
        elif resp.overall_verdict == VerificationVerdict.UNSUPPORTED:
            # If accuracy reviewer thought approved, but specialist says unsupported, trigger revision
            current_verdict = state.get("reviewer_verdict")
            if current_verdict == "APPROVED":
                updates["reviewer_verdict"] = "NEEDS_REVISION"
                existing_instructions = list(state.get("revision_instructions", []))
                existing_instructions.append(
                    f"A2A Specialist found question unsupported by evidence: {resp.summary}"
                )
                updates["revision_instructions"] = existing_instructions

        return updates

    # ------------------------------------------------------------- Node F
    def revision_node(self, state: EduAgentWorkflowState) -> dict[str, Any]:
        """Node F: Increment revision count, incorporate feedback, and re-generate."""
        current_rev = state.get("revision_count", 0) + 1
        instructions = state.get("revision_instructions", [])
        logger.info(
            "[Node: Revision] revision_attempt=%s instructions=%s", current_rev, instructions
        )

        chapter_name = state.get("chapter_name", "")
        document_id = state.get("document_id", "")
        rag_tool = RAGRetrievalTool(self.rag_service, default_document_id=document_id)
        quiz_creator = create_quiz_creator_agent(rag_tool, settings=self.settings, llm=self.llm)

        revision_prompt = (
            f"Revise the quiz questions for '{chapter_name}' based on the reviewer instructions:\n"
            + "\n".join(f"- {inst}" for inst in instructions)
        )
        task = Task(
            description=revision_prompt,
            expected_output=QUIZ_CREATOR_EXPECTED_OUTPUT,
            agent=quiz_creator,
            output_pydantic=QuizGeneration,
        )

        crew = Crew(agents=[quiz_creator], tasks=[task], process=Process.sequential)
        crew.kickoff()

        output: QuizGeneration | None = None
        t_out: TaskOutput | None = getattr(task, "output", None)
        if t_out and isinstance(t_out.pydantic, QuizGeneration):
            output = t_out.pydantic
        elif t_out and t_out.raw:
            with contextlib.suppress(Exception):
                output = QuizGeneration.model_validate_json(t_out.raw)

        event = make_execution_event(
            agent_name="Revision Controller",
            task_name="revision",
            status="completed",
            input_summary=f"Revision #{current_rev}: {len(instructions)} instructions",
            output_summary=f"Revised quiz generated ({output.total_questions if output else 0} questions)",
            output_json=output.model_dump() if output else None,
        )

        return {
            "quiz_generation": output or state.get("quiz_generation"),
            "revision_count": current_rev,
            "workflow_status": "reviewing",
            "execution_history": [event],
        }

    # ------------------------------------------------------------- Node G
    def completion_node(self, state: EduAgentWorkflowState) -> dict[str, Any]:
        """Node G: Completion preparation packaging final output."""
        logger.info("[Node: Completion Preparation]")
        final_output = {
            "request_id": state.get("request_id"),
            "chapter_name": state.get("chapter_name"),
            "study_notes": state.get("study_notes").model_dump()
            if state.get("study_notes")
            else None,
            "quiz": state.get("quiz_generation").model_dump()
            if state.get("quiz_generation")
            else None,
            "review": state.get("accuracy_review").model_dump()
            if state.get("accuracy_review")
            else None,
            "revisions_performed": state.get("revision_count", 0),
            "citations_verified": state.get("citations", []),
            "completed_at": datetime.now(UTC).isoformat(),
        }
        event = make_execution_event(
            agent_name="Completion Engine",
            task_name="completion",
            status="completed",
            input_summary="Package final reviewed study material",
            output_summary="Generation ready for teacher approval (Phase 6)",
        )
        return {
            "final_output": final_output,
            "workflow_status": "completed",
            "approval_status": "pending",  # Pending human approval in Phase 6
            "execution_history": [event],
        }

    # ------------------------------------------------------------- Node Escalation
    def escalation_node(self, state: EduAgentWorkflowState) -> dict[str, Any]:
        """Node Escalation: Explicit terminal state for insufficient evidence or unresolvable reviews."""
        reason = "Workflow escalated for human review."
        if not state.get("evidence_sufficient"):
            reason = "Escalated: Insufficient evidence in course material."
        elif state.get("revision_count", 0) >= state.get("maximum_revisions", 2):
            reason = f"Escalated: Maximum revision limit ({state.get('maximum_revisions')}) reached without approval."
        elif state.get("reviewer_verdict") == "ESCALATE":
            reason = (
                "Escalated: Accuracy Reviewer flagged critical contradictions or ungrounded claims."
            )

        logger.warning("[Node: Escalation] reason=%s", reason)
        event = make_execution_event(
            agent_name="Escalation Controller",
            task_name="escalate",
            status="completed",
            input_summary=reason,
            output_summary="Workflow routed to escalation terminal state",
        )
        return {
            "workflow_status": "escalated",
            "approval_status": "escalated",
            "execution_history": [event],
            "errors": [reason],
        }
