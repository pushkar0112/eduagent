"""Unit tests for LangGraph graph construction, execution paths, and checkpoint persistence."""

from __future__ import annotations

import sqlite3
from unittest.mock import MagicMock

from langgraph.checkpoint.sqlite import SqliteSaver

from app.agents.schemas import (
    AccuracyReview,
    DifficultyLevel,
    LearningObjective,
    MCQOption,
    QuestionReview,
    QuestionType,
    QuestionVerdict,
    QuizGeneration,
    QuizQuestion,
    ReviewVerdict,
    StudyNotes,
    TopicExplanation,
)
from app.rag.types import Citation, RetrievalResult, RetrievedPassage
from app.workflow.nodes import WorkflowNodeFactory
from app.workflow.state import EduAgentWorkflowState


def _make_dummy_notes() -> StudyNotes:
    return StudyNotes(
        chapter_title="Routing",
        chapter_summary="OSPF details",
        learning_objectives=[
            LearningObjective(objective="Learn OSPF", taxonomy_level="Understand")
        ],
        topic_explanations=[
            TopicExplanation(
                topic="OSPF",
                explanation="OSPF uses Dijkstra",
                citations=["[Source: test.pdf, Page 1, Section: Routing]"],
            )
        ],
        citations=["[Source: test.pdf, Page 1, Section: Routing]"],
        unsupported_topics=[],
    )


def _make_dummy_quiz() -> QuizGeneration:
    return QuizGeneration(
        quiz_title="Routing Quiz",
        questions=[
            QuizQuestion(
                question_id="Q-1",
                question_type=QuestionType.MCQ,
                difficulty=DifficultyLevel.MEDIUM,
                question_text="Which algorithm?",
                options=[
                    MCQOption(identifier="A", text="Dijkstra"),
                    MCQOption(identifier="B", text="Bellman"),
                ],
                correct_answer="A",
                explanation="Dijkstra is used.",
                citations=["[Source: test.pdf, Page 1, Section: Routing]"],
            )
        ],
        total_questions=1,
        difficulty_distribution={"Medium": 1},
        unsupported_topics_detected=[],
    )


def _make_dummy_review(verdict: ReviewVerdict = ReviewVerdict.APPROVED) -> AccuracyReview:
    return AccuracyReview(
        overall_verdict=verdict,
        notes_accuracy_score=0.95,
        quiz_accuracy_score=1.0,
        question_reviews=[
            QuestionReview(
                question_id="Q-1",
                verdict=QuestionVerdict.VALID,
                is_answer_correct=True,
                is_justified_by_evidence=True,
                has_valid_citations=True,
                feedback="All correct",
            )
        ],
        unsupported_claims=[],
        missing_citations=[],
        incorrect_answers=[],
        contradictions=[],
        revision_instructions=["Fix Q-1 citation"]
        if verdict == ReviewVerdict.NEEDS_REVISION
        else [],
        escalation_recommendations=["Review conflict"] if verdict == ReviewVerdict.ESCALATE else [],
    )


def test_graph_successful_approved_path(tmp_path) -> None:
    """Test full happy path: retrieval -> analysis -> quiz -> review (APPROVED) -> completion."""
    mock_rag = MagicMock()
    mock_rag.retrieve.return_value = RetrievalResult(
        query="Routing",
        passages=[
            RetrievedPassage(
                chunk_id="c1",
                document_id="doc-1",
                document_name="test.pdf",
                page_number=1,
                section_name="Routing",
                text="OSPF uses Dijkstra's algorithm.",
                score=0.9,
                distance=0.1,
                citation="[Source: test.pdf, Page 1, Section: Routing]",
            )
        ],
        citations=[
            Citation(
                citation="[Source: test.pdf, Page 1, Section: Routing]",
                document_id="doc-1",
                document_name="test.pdf",
                page_number=1,
                section_name="Routing",
                chunk_id="c1",
            )
        ],
        sufficient_evidence=True,
        reason="Score >= threshold",
        top_k=6,
        min_score=0.25,
        document_id="doc-1",
        filters={},
    )

    db_path = tmp_path / "checkpoints.sqlite"
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    saver = SqliteSaver(conn)
    saver.setup()

    factory = WorkflowNodeFactory(mock_rag)
    # Stub agent nodes with deterministic test outputs
    factory.content_analysis_node = lambda state: {  # type: ignore[method-assign]
        "study_notes": _make_dummy_notes(),
        "workflow_status": "generating_quiz",
        "execution_history": [],
    }
    factory.quiz_generation_node = lambda state: {  # type: ignore[method-assign]
        "quiz_generation": _make_dummy_quiz(),
        "workflow_status": "reviewing",
        "execution_history": [],
    }
    factory.accuracy_review_node = lambda state: {  # type: ignore[method-assign]
        "accuracy_review": _make_dummy_review(ReviewVerdict.APPROVED),
        "reviewer_verdict": "APPROVED",
        "execution_history": [],
    }

    from langgraph.graph import END, START, StateGraph

    from app.workflow.routing import route_after_retrieval, route_after_review

    builder = StateGraph(EduAgentWorkflowState)
    builder.add_node("rag_retrieval", factory.rag_retrieval_node)
    builder.add_node("content_analysis", factory.content_analysis_node)
    builder.add_node("quiz_generation", factory.quiz_generation_node)
    builder.add_node("accuracy_review", factory.accuracy_review_node)
    builder.add_node("revision", factory.revision_node)
    builder.add_node("completion", factory.completion_node)
    builder.add_node("escalation", factory.escalation_node)

    builder.add_edge(START, "rag_retrieval")
    builder.add_conditional_edges(
        "rag_retrieval",
        route_after_retrieval,
        {"content_analysis": "content_analysis", "escalation": "escalation"},
    )
    builder.add_edge("content_analysis", "quiz_generation")
    builder.add_edge("quiz_generation", "accuracy_review")
    builder.add_conditional_edges(
        "accuracy_review",
        route_after_review,
        {"human_approval": "human_approval", "revision": "revision", "escalation": "escalation"},
    )
    builder.add_node("human_approval", factory.human_approval_node)
    builder.add_node("rejection", factory.rejection_node)
    builder.add_edge("revision", "accuracy_review")
    builder.add_edge("completion", END)
    builder.add_edge("rejection", END)
    builder.add_edge("escalation", END)

    graph = builder.compile(checkpointer=saver)

    initial: EduAgentWorkflowState = {
        "request_id": "req-happy-1",
        "document_id": "doc-1",
        "document_name": "test.pdf",
        "chapter_name": "Routing",
        "evidence_sufficient": True,
        "revision_count": 0,
        "maximum_revisions": 2,
    }
    config = {"configurable": {"thread_id": "req-happy-1"}}
    # 1. First invocation hits the human_approval interrupt
    graph.invoke(initial, config=config)
    snap1 = graph.get_state(config)
    assert snap1.next == ("human_approval",)

    # 2. Resume with teacher APPROVE command
    from langgraph.types import Command

    res = graph.invoke(
        Command(resume={"decision": "APPROVE", "teacher_id": "prof_smith"}), config=config
    )

    assert res["workflow_status"] == "completed"
    assert res["final_output"] is not None
    assert res["final_output"]["study_notes"] is not None
    assert res["final_output"]["quiz"] is not None
    assert res["final_output"]["review"]["overall_verdict"] == "APPROVED"

    # Verify state snapshot can be read back from checkpointer
    state_snap = graph.get_state(config)
    assert state_snap.values["workflow_status"] == "completed"
    conn.close()


def test_graph_insufficient_evidence_escalation(tmp_path) -> None:
    """Test routing when RAG retrieval reports insufficient evidence."""
    mock_rag = MagicMock()
    mock_rag.retrieve.return_value = RetrievalResult(
        query="Dark Matter",
        passages=[],
        citations=[],
        sufficient_evidence=False,
        reason="No passage met threshold",
        top_k=6,
        min_score=0.25,
        document_id="doc-1",
        filters={},
    )

    db_path = tmp_path / "checkpoints.sqlite"
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    saver = SqliteSaver(conn)
    saver.setup()

    factory = WorkflowNodeFactory(mock_rag)
    from langgraph.graph import END, START, StateGraph

    from app.workflow.routing import route_after_retrieval

    builder = StateGraph(EduAgentWorkflowState)
    builder.add_node("rag_retrieval", factory.rag_retrieval_node)
    builder.add_node("content_analysis", factory.content_analysis_node)
    builder.add_node("escalation", factory.escalation_node)

    builder.add_edge(START, "rag_retrieval")
    builder.add_conditional_edges(
        "rag_retrieval",
        route_after_retrieval,
        {"content_analysis": "content_analysis", "escalation": "escalation"},
    )
    builder.add_edge("escalation", END)
    graph = builder.compile(checkpointer=saver)

    initial: EduAgentWorkflowState = {
        "request_id": "req-insufficient-1",
        "document_id": "doc-1",
        "chapter_name": "Dark Matter",
        "maximum_revisions": 2,
    }
    config = {"configurable": {"thread_id": "req-insufficient-1"}}
    res = graph.invoke(initial, config=config)

    assert res["workflow_status"] == "escalated"
    assert res["evidence_sufficient"] is False
    assert len(res["errors"]) > 0
    conn.close()


def test_graph_bounded_revision_loop_and_max_enforcement(tmp_path) -> None:
    """Test revision loop: NEEDS_REVISION triggers revision node, loop terminates when count reaches max."""
    mock_rag = MagicMock()
    factory = WorkflowNodeFactory(mock_rag)

    call_count = {"review": 0}

    def stub_review(state):
        call_count["review"] += 1
        return {
            "accuracy_review": _make_dummy_review(ReviewVerdict.NEEDS_REVISION),
            "reviewer_verdict": "NEEDS_REVISION",
            "revision_instructions": ["Add more details to questions"],
            "execution_history": [],
        }

    def stub_revision(state):
        return {
            "revision_count": state.get("revision_count", 0) + 1,
            "quiz_generation": _make_dummy_quiz(),
            "workflow_status": "reviewing",
            "execution_history": [],
        }

    from langgraph.graph import END, START, StateGraph

    from app.workflow.routing import route_after_review

    builder = StateGraph(EduAgentWorkflowState)
    builder.add_node("accuracy_review", stub_review)
    builder.add_node("revision", stub_revision)
    builder.add_node("completion", factory.completion_node)
    builder.add_node("escalation", factory.escalation_node)

    builder.add_edge(START, "accuracy_review")
    builder.add_conditional_edges(
        "accuracy_review",
        route_after_review,
        {"completion": "completion", "revision": "revision", "escalation": "escalation"},
    )
    builder.add_edge("revision", "accuracy_review")
    builder.add_edge("completion", END)
    builder.add_edge("escalation", END)

    db_path = tmp_path / "checkpoints.sqlite"
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    saver = SqliteSaver(conn)
    saver.setup()
    graph = builder.compile(checkpointer=saver)

    initial: EduAgentWorkflowState = {
        "request_id": "req-rev-1",
        "chapter_name": "Algorithms",
        "revision_count": 0,
        "maximum_revisions": 2,
    }
    config = {"configurable": {"thread_id": "req-rev-1"}}
    res = graph.invoke(initial, config=config)

    # After 2 revisions, it must route to escalation
    assert res["workflow_status"] == "escalated"
    assert res["revision_count"] == 2
    # Initial review + 2 post-revision reviews = 3 reviews total
    assert call_count["review"] == 3
    conn.close()
