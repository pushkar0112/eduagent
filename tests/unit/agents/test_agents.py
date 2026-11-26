"""Unit tests for RAGRetrievalTool and agent configurations."""

from __future__ import annotations

from unittest.mock import MagicMock

from pydantic import SecretStr

from app.agents.accuracy_reviewer import create_accuracy_reviewer_agent
from app.agents.content_analyst import create_content_analyst_agent
from app.agents.quiz_creator import create_quiz_creator_agent
from app.agents.tools import RAGRetrievalTool
from app.config import Settings
from app.rag.types import Citation, RetrievalResult, RetrievedPassage


def test_rag_retrieval_tool_execution_success() -> None:
    mock_rag = MagicMock()
    mock_rag.retrieve.return_value = RetrievalResult(
        query="OSPF routing",
        passages=[
            RetrievedPassage(
                chunk_id="chunk-1",
                document_id="doc-123",
                document_name="Computer_Networks.pdf",
                page_number=3,
                section_name="Routing Algorithms",
                text="OSPF uses Dijkstra's algorithm.",
                score=0.88,
                distance=0.12,
                citation="[Source: Computer_Networks.pdf, Page 3, Section: Routing Algorithms]",
            )
        ],
        citations=[
            Citation(
                citation="[Source: Computer_Networks.pdf, Page 3, Section: Routing Algorithms]",
                document_id="doc-123",
                document_name="Computer_Networks.pdf",
                page_number=3,
                section_name="Routing Algorithms",
                chunk_id="chunk-1",
            )
        ],
        sufficient_evidence=True,
        reason="Passage retrieved with score 0.88 >= 0.25",
        top_k=5,
        min_score=0.25,
        document_id="doc-123",
        filters={},
    )

    tool = RAGRetrievalTool(mock_rag, default_document_id="doc-123")
    output = tool.run(query="OSPF routing")

    assert "Passage 1" in output
    assert "Page: 3" in output
    assert "[Source: Computer_Networks.pdf, Page 3, Section: Routing Algorithms]" in output
    assert "OSPF uses Dijkstra's algorithm" in output


def test_rag_retrieval_tool_insufficient_evidence() -> None:
    mock_rag = MagicMock()
    mock_rag.retrieve.return_value = RetrievalResult(
        query="Quantum gravity",
        passages=[],
        citations=[],
        sufficient_evidence=False,
        reason="No passage met minimum relevance score.",
        top_k=5,
        min_score=0.25,
        document_id="doc-123",
        filters={},
    )

    tool = RAGRetrievalTool(mock_rag, default_document_id="doc-123")
    output = tool.run(query="Quantum gravity")

    assert "INSUFFICIENT EVIDENCE" in output
    assert "Do NOT invent facts" in output


def test_agent_configurations() -> None:
    settings = Settings(
        _env_file=None,
        app_env="test",
        google_api_key=SecretStr("mock-key"),
        teacher_api_key=SecretStr("test-teacher-key"),
    )
    mock_rag = MagicMock()
    rag_tool = RAGRetrievalTool(mock_rag)

    analyst = create_content_analyst_agent(rag_tool, settings=settings)
    assert analyst.role == "Educational Content Analyst"
    assert len(analyst.tools) == 1

    quiz_creator = create_quiz_creator_agent(rag_tool, settings=settings)
    assert quiz_creator.role == "Educational Assessment Designer"
    assert len(quiz_creator.tools) == 1

    reviewer = create_accuracy_reviewer_agent(settings=settings)
    assert reviewer.role == "Academic Accuracy and Evidence Reviewer"
    assert len(reviewer.tools) == 0
