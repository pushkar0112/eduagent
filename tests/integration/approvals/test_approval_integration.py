"""Integration tests for Human-in-the-Loop approval API endpoints and LangGraph interrupt resumption."""

from __future__ import annotations

import sqlite3
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph

from app.agents.schemas import ReviewVerdict
from app.config import get_settings
from app.db.session import init_db
from app.main import create_app
from app.models.document import Document
from app.models.generation import GenerationRequest
from app.rag.types import Citation, RetrievalResult, RetrievedPassage
from app.workflow.nodes import WorkflowNodeFactory
from app.workflow.routing import route_after_retrieval, route_after_review
from app.workflow.state import EduAgentWorkflowState
from tests.unit.workflow.test_graph import (
    _make_dummy_notes,
    _make_dummy_quiz,
    _make_dummy_review,
)


@pytest.fixture
def hitl_test_env(tmp_path):
    """Set up isolated DB, LangGraph SQLite checkpointer, and TestClient."""
    init_db()
    settings = get_settings()

    db_path = tmp_path / "hitl_checkpoints.sqlite"
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    saver = SqliteSaver(conn)
    saver.setup()

    # Build deterministic test graph
    mock_rag = MagicMock()
    mock_rag.retrieve.return_value = RetrievalResult(
        query="OSPF",
        passages=[
            RetrievedPassage(
                chunk_id="c1",
                document_id="doc-hitl-1",
                document_name="net.pdf",
                page_number=1,
                section_name="Routing",
                text="OSPF uses Dijkstra algorithm.",
                score=0.9,
                distance=0.1,
                citation="[net.pdf, Page 1]",
            )
        ],
        citations=[
            Citation(
                citation="[net.pdf, Page 1]",
                document_id="doc-hitl-1",
                document_name="net.pdf",
                page_number=1,
                section_name="Routing",
                chunk_id="c1",
            )
        ],
        sufficient_evidence=True,
        reason="Good score",
        top_k=6,
        min_score=0.25,
        document_id="doc-hitl-1",
        filters={},
    )
    factory = WorkflowNodeFactory(mock_rag)
    factory.content_analysis_node = lambda state: {
        "study_notes": _make_dummy_notes(),
        "workflow_status": "generating_quiz",
        "execution_history": [],
    }
    factory.quiz_generation_node = lambda state: {
        "quiz_generation": _make_dummy_quiz(),
        "workflow_status": "reviewing",
        "execution_history": [],
    }
    factory.accuracy_review_node = lambda state: {
        "accuracy_review": _make_dummy_review(ReviewVerdict.APPROVED),
        "reviewer_verdict": "APPROVED",
        "execution_history": [],
    }
    factory.revision_node = lambda state: {
        "quiz_generation": _make_dummy_quiz(),
        "revision_count": state.get("revision_count", 0) + 1,
        "workflow_status": "reviewing",
        "execution_history": [],
    }

    builder = StateGraph(EduAgentWorkflowState)
    builder.add_node("rag_retrieval", factory.rag_retrieval_node)
    builder.add_node("content_analysis", factory.content_analysis_node)
    builder.add_node("quiz_generation", factory.quiz_generation_node)
    builder.add_node("accuracy_review", factory.accuracy_review_node)
    builder.add_node("human_approval", factory.human_approval_node)
    builder.add_node("revision", factory.revision_node)
    builder.add_node("completion", factory.completion_node)
    builder.add_node("rejection", factory.rejection_node)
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
    builder.add_edge("revision", "accuracy_review")
    builder.add_edge("completion", END)
    builder.add_edge("rejection", END)
    builder.add_edge("escalation", END)

    compiled_graph = builder.compile(checkpointer=saver)

    app = create_app()

    # Patch ApprovalService to use compiled_graph with checkpointer
    from app.services.approval_service import ApprovalService

    orig_init = ApprovalService.__init__

    def patched_init(self, session, **kwargs):
        orig_init(self, session, **kwargs)
        self.graph = compiled_graph

    ApprovalService.__init__ = patched_init

    client = TestClient(app)
    api_key = settings.teacher_api_key.get_secret_value()
    headers = {"X-Teacher-API-Key": api_key}

    yield {
        "client": client,
        "headers": headers,
        "graph": compiled_graph,
        "saver": saver,
        "conn": conn,
    }

    ApprovalService.__init__ = orig_init
    conn.close()


def test_auth_rejection_on_endpoints(hitl_test_env):
    """Unauthorized callers cannot access approval endpoints."""
    client = hitl_test_env["client"]
    # No auth
    r1 = client.get("/api/approvals/pending")
    assert r1.status_code == 401

    # Bad auth
    r2 = client.post(
        "/api/approvals/req-1/decision",
        json={"decision": "APPROVE"},
        headers={"X-Teacher-API-Key": "wrong-key"},
    )
    assert r2.status_code == 401


def test_full_hitl_approve_lifecycle(hitl_test_env):
    """Run real workflow -> hits interrupt -> API lists pending -> teacher approves -> workflow completes."""
    client = hitl_test_env["client"]
    headers = hitl_test_env["headers"]
    graph = hitl_test_env["graph"]

    from app.db.session import get_session_factory

    db = get_session_factory()()

    import uuid

    # 1. Setup Document and GenerationRequest
    req_id = f"req-approve-{uuid.uuid4().hex[:8]}"
    doc = Document(
        id=f"doc-{uuid.uuid4().hex[:8]}",
        original_filename="net.pdf",
        stored_path="net.pdf",
        sha256=f"sha-{uuid.uuid4().hex[:8]}",
    )
    db.merge(doc)

    req = GenerationRequest(
        id=req_id,
        document_id="doc-hitl-1",
        chapter_topic="Routing",
        status="waiting_for_approval",
    )
    db.merge(req)
    db.commit()

    # 2. Invoke graph -> pauses at human_approval
    cfg = {"configurable": {"thread_id": req_id}}
    graph.invoke(
        {
            "request_id": req_id,
            "document_id": "doc-hitl-1",
            "document_name": "net.pdf",
            "chapter_name": "Routing",
            "evidence_sufficient": True,
            "revision_count": 0,
            "maximum_revisions": 2,
            "workflow_status": "initialized",
            "approval_status": "pending",
        },
        config=cfg,
    )
    snap = graph.get_state(cfg)
    assert snap.next == ("human_approval",)

    # 3. GET /api/approvals/pending
    res_pending = client.get("/api/approvals/pending", headers=headers)
    assert res_pending.status_code == 200
    pending_list = res_pending.json()
    assert any(p["approval_id"] == req_id for p in pending_list)

    # 4. GET /api/approvals/{id}
    res_details = client.get(f"/api/approvals/{req_id}", headers=headers)
    assert res_details.status_code == 200
    details = res_details.json()
    assert details["approval_id"] == req_id
    assert details["study_notes"] is not None
    assert details["quiz"] is not None

    # 5. POST /api/approvals/{id}/decision (APPROVE)
    res_dec = client.post(
        f"/api/approvals/{req_id}/decision",
        json={"decision": "APPROVE", "comments": "Approved by Dr. Smith"},
        headers=headers,
    )
    assert res_dec.status_code == 200
    dec_body = res_dec.json()
    assert dec_body["decision"] == "APPROVE"
    assert dec_body["workflow_status"] == "completed"
    assert dec_body["approval_status"] == "approved"

    # 6. Verify workflow completed in graph
    snap_after = graph.get_state(cfg)
    assert snap_after.next == ()
    assert snap_after.values["final_approval_status"] == "APPROVED"

    # 7. GET /api/approvals/{id}/history
    res_hist = client.get(f"/api/approvals/{req_id}/history", headers=headers)
    assert res_hist.status_code == 200
    hist = res_hist.json()
    assert len(hist) == 1
    assert hist[0]["decision"] == "APPROVE"
    assert hist[0]["comments"] == "Approved by Dr. Smith"

    db.close()


def test_full_hitl_reject_lifecycle(hitl_test_env):
    """Run real workflow -> hits interrupt -> teacher rejects -> workflow routes to rejection terminal state."""
    client = hitl_test_env["client"]
    headers = hitl_test_env["headers"]
    graph = hitl_test_env["graph"]

    from app.db.session import get_session_factory

    db = get_session_factory()()

    doc = Document(
        id="doc-hitl-2",
        original_filename="net2.pdf",
        stored_path="net2.pdf",
        sha256="sha-hitl-2",
    )
    db.merge(doc)

    req = GenerationRequest(
        id="req-reject-test",
        document_id="doc-hitl-2",
        chapter_topic="Routing",
        status="waiting_for_approval",
    )
    db.merge(req)
    db.commit()

    cfg = {"configurable": {"thread_id": "req-reject-test"}}
    graph.invoke(
        {
            "request_id": "req-reject-test",
            "document_id": "doc-hitl-2",
            "document_name": "net2.pdf",
            "chapter_name": "Routing",
            "evidence_sufficient": True,
            "revision_count": 0,
            "maximum_revisions": 2,
            "workflow_status": "initialized",
            "approval_status": "pending",
        },
        config=cfg,
    )

    # Rejection without reason is rejected by validation
    res_bad = client.post(
        "/api/approvals/req-reject-test/decision",
        json={"decision": "REJECT"},
        headers=headers,
    )
    assert res_bad.status_code == 422

    # Rejection with reason
    res_dec = client.post(
        "/api/approvals/req-reject-test/decision",
        json={"decision": "REJECT", "comments": "Material is factually wrong."},
        headers=headers,
    )
    assert res_dec.status_code == 200
    assert res_dec.json()["workflow_status"] == "rejected"

    snap_after = graph.get_state(cfg)
    assert snap_after.next == ()
    assert snap_after.values["final_approval_status"] == "REJECTED"
    assert snap_after.values["final_output"] is None  # Unfinalized

    db.close()


def test_full_hitl_revision_request_lifecycle(hitl_test_env):
    """Teacher requests revision -> graph loops back to revision and accuracy review -> re-interrupts."""
    client = hitl_test_env["client"]
    headers = hitl_test_env["headers"]
    graph = hitl_test_env["graph"]

    from app.db.session import get_session_factory

    db = get_session_factory()()

    doc = Document(
        id="doc-hitl-3",
        original_filename="net3.pdf",
        stored_path="net3.pdf",
        sha256="sha-hitl-3",
    )
    db.merge(doc)

    req = GenerationRequest(
        id="req-revision-test",
        document_id="doc-hitl-3",
        chapter_topic="Routing",
        status="waiting_for_approval",
    )
    db.merge(req)
    db.commit()

    cfg = {"configurable": {"thread_id": "req-revision-test"}}
    graph.invoke(
        {
            "request_id": "req-revision-test",
            "document_id": "doc-hitl-3",
            "document_name": "net3.pdf",
            "chapter_name": "Routing",
            "evidence_sufficient": True,
            "revision_count": 0,
            "maximum_revisions": 2,
            "workflow_status": "initialized",
            "approval_status": "pending",
        },
        config=cfg,
    )

    # Request revision
    res_rev = client.post(
        "/api/approvals/req-revision-test/decision",
        json={"decision": "REQUEST_REVISION", "comments": "Add more detail to question 2."},
        headers=headers,
    )
    assert res_rev.status_code == 200
    assert res_rev.json()["decision"] == "REQUEST_REVISION"
    assert res_rev.json()["workflow_status"] == "waiting_for_approval"

    # Graph should have looped through revision -> accuracy_review -> paused again at human_approval!
    snap_paused_again = graph.get_state(cfg)
    assert snap_paused_again.next == ("human_approval",)
    assert snap_paused_again.values["revision_count"] == 1
    assert any(
        "Add more detail" in inst for inst in snap_paused_again.values["revision_instructions"]
    )

    # Now approve on second pass
    res_appr = client.post(
        "/api/approvals/req-revision-test/decision",
        json={"decision": "APPROVE", "comments": "Revised questions look great."},
        headers=headers,
    )
    assert res_appr.status_code == 200
    assert res_appr.json()["workflow_status"] == "completed"

    snap_final = graph.get_state(cfg)
    assert snap_final.next == ()
    assert snap_final.values["final_approval_status"] == "APPROVED"

    db.close()
