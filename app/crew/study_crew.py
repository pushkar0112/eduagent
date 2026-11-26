"""CrewAI Study Material Generation Crew and Task Orchestration."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from crewai import Crew, Process, Task
from crewai.tasks.task_output import TaskOutput
from sqlalchemy.orm import Session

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
from app.config import Settings, get_settings
from app.db.base import new_uuid
from app.logging_config import get_logger
from app.models.generation import AgentExecutionRecord, GenerationRequest
from app.rag.service import RAGService

logger = get_logger(__name__)


class StudyGenerationCrew:
    """Orchestrates Content Analyst, Quiz Creator, and Accuracy Reviewer."""

    def __init__(
        self,
        rag_service: RAGService,
        *,
        settings: Settings | None = None,
        llm: Any | None = None,
        db_session: Session | None = None,
    ) -> None:
        self.rag_service = rag_service
        self.settings = settings or get_settings()
        self.llm = llm
        self.db_session = db_session

    def create_crew(
        self,
        document_id: str,
        chapter_topic: str,
        *,
        mcq_count: int = 3,
        descriptive_count: int = 2,
        difficulty: str = "Medium",
        request_id: str | None = None,
    ) -> tuple[Crew, dict[str, Task]]:
        """Configure and return the sequential CrewAI crew and its tasks."""
        rag_tool = RAGRetrievalTool(
            self.rag_service,
            default_document_id=document_id,
        )

        analyst = create_content_analyst_agent(rag_tool, settings=self.settings, llm=self.llm)
        quiz_creator = create_quiz_creator_agent(rag_tool, settings=self.settings, llm=self.llm)
        reviewer = create_accuracy_reviewer_agent(settings=self.settings, llm=self.llm)

        # Task 1: Content Analysis
        analysis_task = Task(
            description=CONTENT_ANALYST_TASK_DESCRIPTION.format(
                document_id=document_id,
                chapter_topic=chapter_topic,
            ),
            expected_output=CONTENT_ANALYST_EXPECTED_OUTPUT,
            agent=analyst,
            output_pydantic=StudyNotes,
        )

        # Task 2: Quiz Creation (depends on analysis_task)
        quiz_task = Task(
            description=QUIZ_CREATOR_TASK_DESCRIPTION.format(
                chapter_topic=chapter_topic,
                mcq_count=mcq_count,
                descriptive_count=descriptive_count,
                difficulty=difficulty,
            ),
            expected_output=QUIZ_CREATOR_EXPECTED_OUTPUT,
            agent=quiz_creator,
            context=[analysis_task],
            output_pydantic=QuizGeneration,
        )

        # Task 3: Accuracy Review (depends on analysis_task and quiz_task)
        review_task = Task(
            description=ACCURACY_REVIEWER_TASK_DESCRIPTION.format(
                chapter_topic=chapter_topic,
            ),
            expected_output=ACCURACY_REVIEWER_EXPECTED_OUTPUT,
            agent=reviewer,
            context=[analysis_task, quiz_task],
            output_pydantic=AccuracyReview,
        )

        tasks_dict = {
            "analysis": analysis_task,
            "quiz": quiz_task,
            "review": review_task,
        }

        # Setup execution callback for DB auditing if session and request_id provided
        crew = Crew(
            agents=[analyst, quiz_creator, reviewer],
            tasks=[analysis_task, quiz_task, review_task],
            process=Process.sequential,
            verbose=True,
        )
        return crew, tasks_dict

    def kickoff(
        self,
        document_id: str,
        chapter_topic: str,
        *,
        mcq_count: int = 3,
        descriptive_count: int = 2,
        difficulty: str = "Medium",
        request_id: str | None = None,
    ) -> tuple[
        StudyNotes | None, QuizGeneration | None, AccuracyReview | None, list[AgentExecutionResult]
    ]:
        """Execute the crew synchronously, tracking execution history in memory and DB."""
        req_id = request_id or new_uuid()
        crew, tasks = self.create_crew(
            document_id=document_id,
            chapter_topic=chapter_topic,
            mcq_count=mcq_count,
            descriptive_count=descriptive_count,
            difficulty=difficulty,
            request_id=req_id,
        )

        started_at = datetime.now(UTC)
        execution_records: list[AgentExecutionResult] = []

        logger.info(
            "Kickoff CrewAI generation for document=%s topic=%s", document_id, chapter_topic
        )
        crew.kickoff()

        # Parse outputs from individual tasks
        notes_pydantic: StudyNotes | None = getattr(tasks["analysis"], "output", None)
        if isinstance(notes_pydantic, TaskOutput):
            notes_pydantic = (
                notes_pydantic.pydantic if isinstance(notes_pydantic.pydantic, StudyNotes) else None
            )

        quiz_pydantic: QuizGeneration | None = getattr(tasks["quiz"], "output", None)
        if isinstance(quiz_pydantic, TaskOutput):
            quiz_pydantic = (
                quiz_pydantic.pydantic
                if isinstance(quiz_pydantic.pydantic, QuizGeneration)
                else None
            )

        review_pydantic: AccuracyReview | None = getattr(tasks["review"], "output", None)
        if isinstance(review_pydantic, TaskOutput):
            review_pydantic = (
                review_pydantic.pydantic
                if isinstance(review_pydantic.pydantic, AccuracyReview)
                else None
            )

        # Build execution history records
        for task_key, task in tasks.items():
            t_output: TaskOutput | None = getattr(task, "output", None)
            agent_name = task.agent.role if task.agent else task_key
            record = AgentExecutionResult(
                agent_name=agent_name,
                task_name=f"{task_key}_task",
                status="completed" if t_output else "failed",
                started_at=started_at,
                completed_at=datetime.now(UTC),
                duration_seconds=0.0,
                input_summary=task.description[:200],
                output_summary=t_output.summary[:300]
                if t_output and t_output.summary
                else (t_output.raw[:300] if t_output else None),
                output_json=t_output.pydantic.model_dump()
                if t_output and t_output.pydantic
                else None,
            )
            execution_records.append(record)
            if self.db_session and request_id:
                db_record = AgentExecutionRecord(
                    id=new_uuid(),
                    request_id=request_id,
                    agent_name=record.agent_name,
                    task_name=record.task_name,
                    status=record.status,
                    input_summary=record.input_summary,
                    output_summary=record.output_summary,
                    output_json=record.output_json,
                    started_at=record.started_at,
                    completed_at=record.completed_at,
                    duration_seconds=record.duration_seconds,
                )
                self.db_session.add(db_record)

        if self.db_session and request_id:
            req = self.db_session.get(GenerationRequest, request_id)
            if req:
                req.status = (
                    "completed"
                    if review_pydantic and review_pydantic.overall_verdict.value == "APPROVED"
                    else ("needs_revision" if review_pydantic else "failed")
                )
                req.notes_json = notes_pydantic.model_dump() if notes_pydantic else None
                req.quiz_json = quiz_pydantic.model_dump() if quiz_pydantic else None
                req.review_json = review_pydantic.model_dump() if review_pydantic else None
                req.completed_at = datetime.now(UTC)
            self.db_session.commit()

        return notes_pydantic, quiz_pydantic, review_pydantic, execution_records
