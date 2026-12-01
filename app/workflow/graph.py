"""LangGraph StateGraph assembly and compilation."""

from __future__ import annotations

from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph

from app.rag.service import RAGService
from app.workflow.checkpointer import get_checkpointer
from app.workflow.nodes import WorkflowNodeFactory
from app.workflow.routing import route_after_retrieval, route_after_review
from app.workflow.state import EduAgentWorkflowState


def build_study_generation_graph(
    rag_service: RAGService,
    *,
    llm: Any | None = None,
    checkpointer: BaseCheckpointSaver | None = None,
    specialist_client: Any | None = None,
) -> Any:
    """Build and compile the EduAgent LangGraph StateGraph.

    Architecture:
    START
      │
      ▼
    rag_retrieval
      │
      ├── [insufficient evidence] ──► escalation ──► END
      │
      ▼ [evidence sufficient]
    content_analysis
      │
      ▼
    quiz_generation
      │
      ▼
    accuracy_review
      │
      ▼
    specialist_verification (A2A Protocol)
      │
      ├── [NEEDS_REVISION & count < max] ──► revision ──► accuracy_review
      │
      ├── [ESCALATE or count >= max] ─────► escalation ──► END
      │
      ▼ [APPROVED]
    human_approval (LangGraph interrupt)
      │
      ├── [APPROVE] ───────────────► completion ──► END
      │
      ├── [REJECT] ────────────────► rejection ──► END
      │
      └── [REQUEST_REVISION] ──────► revision ──► accuracy_review
    """
    factory = WorkflowNodeFactory(rag_service, llm=llm, specialist_client=specialist_client)
    builder = StateGraph(EduAgentWorkflowState)

    # Register Nodes
    builder.add_node("rag_retrieval", factory.rag_retrieval_node)
    builder.add_node("content_analysis", factory.content_analysis_node)
    builder.add_node("quiz_generation", factory.quiz_generation_node)
    builder.add_node("accuracy_review", factory.accuracy_review_node)
    builder.add_node("specialist_verification", factory.specialist_verification_sync_node)
    builder.add_node("human_approval", factory.human_approval_node)
    builder.add_node("revision", factory.revision_node)
    builder.add_node("completion", factory.completion_node)
    builder.add_node("rejection", factory.rejection_node)
    builder.add_node("escalation", factory.escalation_node)

    # Edges
    builder.add_edge(START, "rag_retrieval")

    # Conditional routing after retrieval
    builder.add_conditional_edges(
        "rag_retrieval",
        route_after_retrieval,
        {
            "content_analysis": "content_analysis",
            "escalation": "escalation",
        },
    )

    builder.add_edge("content_analysis", "quiz_generation")
    builder.add_edge("quiz_generation", "accuracy_review")
    builder.add_edge("accuracy_review", "specialist_verification")

    # Conditional routing after specialist verification (Decision Router Node E)
    builder.add_conditional_edges(
        "specialist_verification",
        route_after_review,
        {
            "human_approval": "human_approval",
            "revision": "revision",
            "escalation": "escalation",
        },
    )

    # Revision loops back to Accuracy Review
    builder.add_edge("revision", "accuracy_review")

    # Terminal states
    builder.add_edge("completion", END)
    builder.add_edge("rejection", END)
    builder.add_edge("escalation", END)

    saver = checkpointer or get_checkpointer()
    return builder.compile(checkpointer=saver)
