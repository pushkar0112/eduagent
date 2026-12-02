"""UI integration tests rendering Home.py and all 8 Streamlit pages via AppTest."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from streamlit.testing.v1 import AppTest

FRONTEND_DIR = Path(__file__).resolve().parents[3] / "frontend"


class _FakeBackendClient:
    """Deterministic in-memory stand-in for EduAgentAPIClient during UI tests."""

    base_url = "http://mock-api:8000"

    def __init__(self, *, teacher_authenticated: bool = False) -> None:
        self.has_teacher_key = teacher_authenticated
        self.submitted_decisions: list[dict[str, Any]] = []

    def get_health(self) -> dict[str, Any]:
        return {
            "status": "ok",
            "app": "EduAgent",
            "version": "0.1.0",
            "environment": "test",
            "checks": {
                "database": {"status": "ok", "detail": "sqlite ok"},
                "gemini": {"status": "ok", "detail": "model=gemini-3.5-flash-lite"},
                "a2a_specialist": {"status": "ok", "detail": "specialist reachable"},
            },
            "config": {
                "chroma_collection": "eduagent_materials",
                "n8n_configured": True,
            },
        }

    def verify_teacher_auth(self) -> dict[str, Any]:
        return {"name": "Prof. Mock", "role": "teacher", "authenticated_via": "api_key"}

    def list_documents(self, limit: int = 100) -> dict[str, Any]:
        return {
            "total": 1,
            "documents": [
                {
                    "id": "doc-uuid-0001",
                    "filename": "operating_systems_vm.pdf",
                    "subject": "Operating Systems",
                    "chapter": "Virtual Memory",
                    "page_count": 12,
                    "chunk_count": 28,
                    "file_size_bytes": 245760,
                    "status": "processed",
                    "created_at": "2026-12-01T10:00:00Z",
                }
            ],
        }

    def get_document(self, document_id: str) -> dict[str, Any]:
        return {
            "id": document_id,
            "filename": "operating_systems_vm.pdf",
            "subject": "Operating Systems",
            "chapter": "Virtual Memory",
            "page_count": 12,
            "chunk_count": 28,
            "file_size_bytes": 245760,
            "status": "processed",
            "empty_pages": [],
            "image_only_pages": [],
            "sections": ["9.1 Demand Paging", "9.2 Page Replacement"],
            "pdf_metadata": {"author": "Test Textbook"},
        }

    def delete_document(self, document_id: str) -> dict[str, Any]:
        return {"document_id": document_id, "deleted": True, "vectors_deleted": 28}

    def list_pending_approvals(self) -> list[dict[str, Any]]:
        return [
            {
                "request_id": "req-uuid-0001",
                "document_id": "doc-uuid-0001",
                "document_name": "operating_systems_vm.pdf",
                "chapter_name": "Virtual Memory Paging",
                "workflow_status": "waiting_for_approval",
                "revision_count": 0,
                "reviewer_verdict": "PASS",
            }
        ]

    def _sample_result(self, request_id: str = "req-uuid-0001") -> dict[str, Any]:
        return {
            "request_id": request_id,
            "document_id": "doc-uuid-0001",
            "document_name": "operating_systems_vm.pdf",
            "chapter_name": "Virtual Memory Paging",
            "status": "waiting_for_approval",
            "study_notes": {
                "chapter_name": "Virtual Memory Paging",
                "difficulty_level": "Medium",
                "summary": "Demand paging loads pages into physical memory only when accessed.",
                "learning_objectives": [
                    {
                        "objective": "Explain page faults and TLB hits.",
                        "citations": [
                            {"document_name": "operating_systems_vm.pdf", "page_number": 3}
                        ],
                    }
                ],
                "topic_explanations": [
                    {
                        "topic_title": "Demand Paging",
                        "explanation": "Pages stay on disk until referenced.",
                        "key_points": ["Valid-invalid bit indicates presence."],
                        "citations": [
                            {"document_name": "operating_systems_vm.pdf", "page_number": 4}
                        ],
                    }
                ],
                "key_terms": ["Page Fault", "TLB"],
                "unsupported_topics": [],
                "citations": [{"document_name": "operating_systems_vm.pdf", "page_number": 3}],
            },
            "quiz_generation": {
                "chapter_name": "Virtual Memory Paging",
                "questions": [
                    {
                        "question_id": "q1",
                        "question_type": "mcq",
                        "difficulty": "Medium",
                        "question_text": "What hardware table caches recent virtual-to-physical translations?",
                        "options": [
                            {"label": "A", "text": "Translation Lookaside Buffer (TLB)"},
                            {"label": "B", "text": "Interrupt Vector Table"},
                        ],
                        "correct_answer": "A",
                        "explanation": "The TLB accelerates virtual address translation.",
                        "citations": [
                            {"document_name": "operating_systems_vm.pdf", "page_number": 5}
                        ],
                    },
                    {
                        "question_id": "q2",
                        "question_type": "descriptive",
                        "difficulty": "Medium",
                        "question_text": "Describe what happens during a page fault.",
                        "options": [],
                        "correct_answer": "The OS traps, locates the page on disk, loads a free frame, and restarts the instruction.",
                        "explanation": "Page fault handling is described on page 6.",
                        "citations": [
                            {"document_name": "operating_systems_vm.pdf", "page_number": 6}
                        ],
                    },
                ],
            },
            "accuracy_review": {
                "overall_verdict": "PASS",
                "citations_grounded": True,
                "unsupported_claims": [],
                "summary": "All facts verified against textbook pages 3-6.",
                "specialist_verification": {
                    "specialist_name": "Question Verification Specialist",
                    "verdict": "PASS",
                    "status": "COMPLETED",
                    "confidence_score": 0.96,
                    "conflict_detected": False,
                    "task_id": "a2a-task-1",
                },
            },
        }

    def get_generation_result(self, request_id: str) -> dict[str, Any]:
        return self._sample_result(request_id)

    def get_workflow_state(self, request_id: str) -> dict[str, Any]:
        res = self._sample_result(request_id)
        return {
            **res,
            "workflow_status": "waiting_for_approval",
            "evidence_sufficient": True,
            "revision_count": 0,
            "maximum_revisions": 2,
            "reviewer_verdict": "PASS",
            "execution_history": [
                "retrieve_context",
                "generate_notes",
                "review_accuracy",
                "a2a_verify",
            ],
            "errors": [],
        }

    def get_generation_agents(self, request_id: str) -> list[dict[str, Any]]:
        return [
            {
                "agent_name": "Study Notes Author",
                "role": "Academic Synthesizer",
                "status": "completed",
                "started_at": "2026-12-01T10:01:00Z",
                "completed_at": "2026-12-01T10:01:20Z",
                "output_summary": "Drafted 1 topic explanation.",
                "error_message": None,
            }
        ]

    def get_approval_details(self, approval_id: str) -> dict[str, Any]:
        return self.get_workflow_state(approval_id)

    def get_approval_history(self, approval_id: str) -> list[dict[str, Any]]:
        return []

    def get_automation_status(self, request_id: str) -> list[dict[str, Any]]:
        return []

    def submit_approval_decision(
        self, approval_id: str, decision: str, comments: str | None = None
    ) -> dict[str, Any]:
        self.submitted_decisions.append(
            {"approval_id": approval_id, "decision": decision, "comments": comments}
        )
        return {"request_id": approval_id, "decision": decision, "workflow_status": "completed"}


def _patch_client(monkeypatch: pytest.MonkeyPatch, fake: _FakeBackendClient) -> None:
    monkeypatch.setattr("frontend.auth.get_api_client", lambda allow_teacher_auth=True: fake)
    monkeypatch.setattr(
        "frontend.components.sidebar.get_api_client", lambda allow_teacher_auth=True: fake
    )


def test_home_and_dashboard_render_student_and_teacher(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeBackendClient(teacher_authenticated=True)
    _patch_client(monkeypatch, fake)

    at_home = AppTest.from_file(str(FRONTEND_DIR / "Home.py"), default_timeout=15)
    at_home.run()
    assert not at_home.exception

    at_dash = AppTest.from_file(str(FRONTEND_DIR / "pages/1_Dashboard.py"), default_timeout=30)
    at_dash.session_state["user_role"] = "Teacher"
    at_dash.session_state["teacher_authenticated"] = True
    at_dash.session_state["teacher_api_key"] = "mock-key"
    at_dash.session_state["teacher_name"] = "Prof. Mock"
    at_dash.run()
    assert not at_dash.exception


def test_teacher_only_pages_enforce_auth_gate_in_student_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _FakeBackendClient(teacher_authenticated=False)
    _patch_client(monkeypatch, fake)

    for page_rel in [
        "pages/2_Upload_Documents.py",
        "pages/6_Teacher_Approvals.py",
        "pages/8_Document_Library.py",
    ]:
        at = AppTest.from_file(str(FRONTEND_DIR / page_rel), default_timeout=15)
        at.session_state["user_role"] = "Student"
        at.run()
        assert not at.exception
        assert any("Teacher mode is required" in w.value for w in at.warning)


def test_teacher_pages_render_real_payloads_when_authenticated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _FakeBackendClient(teacher_authenticated=True)
    _patch_client(monkeypatch, fake)

    for page_rel in [
        "pages/2_Upload_Documents.py",
        "pages/6_Teacher_Approvals.py",
        "pages/8_Document_Library.py",
    ]:
        at = AppTest.from_file(str(FRONTEND_DIR / page_rel), default_timeout=15)
        at.session_state["user_role"] = "Teacher"
        at.session_state["teacher_authenticated"] = True
        at.session_state["teacher_api_key"] = "mock-key"
        at.session_state["teacher_name"] = "Prof. Mock"
        at.run()
        assert not at.exception


def test_study_materials_quiz_generator_take_quiz_and_workflow_monitor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _FakeBackendClient(teacher_authenticated=False)
    _patch_client(monkeypatch, fake)

    # 3_Study_Materials: load req-uuid-0001
    at_sm = AppTest.from_file(str(FRONTEND_DIR / "pages/3_Study_Materials.py"), default_timeout=15)
    at_sm.run()
    assert not at_sm.exception
    at_sm.text_input(key="sm_request_id_input").set_value("req-uuid-0001").run()
    at_sm.button(key="sm_load_btn").click().run()
    assert not at_sm.exception
    assert any("Virtual Memory Paging" in sub.value for sub in at_sm.subheader)

    # 4_Quiz_Generator: load req-uuid-0001
    at_qg = AppTest.from_file(str(FRONTEND_DIR / "pages/4_Quiz_Generator.py"), default_timeout=15)
    at_qg.run()
    at_qg.text_input(key="qg_request_id_input").set_value("req-uuid-0001").run()
    at_qg.button(key="qg_load_btn").click().run()
    assert not at_qg.exception
    assert any("Virtual Memory Paging" in sub.value for sub in at_qg.subheader)

    # 5_Take_Quiz: load quiz and step through Q1 -> Q2
    at_tq = AppTest.from_file(str(FRONTEND_DIR / "pages/5_Take_Quiz.py"), default_timeout=15)
    at_tq.run()
    at_tq.text_input(key="tq_request_id_input").set_value("req-uuid-0001").run()
    at_tq.button(key="tq_load_btn").click().run()
    assert not at_tq.exception
    at_tq.button(key="tq_next_btn").click().run()
    assert not at_tq.exception
    assert at_tq.session_state["tq_idx"] == 1

    # 7_Workflow_Monitor: inspect workflow + agents + 10 pipeline stages
    at_wm = AppTest.from_file(str(FRONTEND_DIR / "pages/7_Workflow_Monitor.py"), default_timeout=15)
    at_wm.run()
    at_wm.text_input(key="wm_request_id_input").set_value("req-uuid-0001").run()
    at_wm.button(key="wm_inspect_btn").click().run()
    assert not at_wm.exception
    assert at_wm.session_state["wm_data"]["workflow"]["workflow_status"] == "waiting_for_approval"
    rendered_md = "\n".join(m.value for m in at_wm.markdown)
    for stage in (
        "RAG Retrieval",
        "Content Analyst",
        "Assessment Designer",
        "Accuracy Reviewer",
        "LangGraph Routing",
        "A2A Verification",
        "Teacher Approval",
        "n8n Automation",
        "Email Delivery",
        "IMAP Receipt Verification",
    ):
        assert stage in rendered_md


def test_take_quiz_answers_and_score_calculation(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeBackendClient(teacher_authenticated=False)
    _patch_client(monkeypatch, fake)

    at_tq = AppTest.from_file(str(FRONTEND_DIR / "pages/5_Take_Quiz.py"), default_timeout=15)
    at_tq.run()
    at_tq.text_input(key="tq_request_id_input").set_value("req-uuid-0001").run()
    at_tq.button(key="tq_load_btn").click().run()

    # Select correct answer A for Q1
    at_tq.radio(key="tq_radio_q1_0").set_value("A").run()
    assert at_tq.session_state["tq_answers"]["q1"] == "A"

    # Simulate completed submission state cleanly
    at_tq.session_state["tq_submitted"] = True
    at_tq.run()
    assert not at_tq.exception
    assert any(m.label == "MCQ Score" and m.value == "1 / 1" for m in at_tq.metric)
    assert any("Correct" in s.value for s in at_tq.success)


def test_teacher_approvals_validation_and_library_search(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeBackendClient(teacher_authenticated=True)
    _patch_client(monkeypatch, fake)

    at_ta = AppTest.from_file(
        str(FRONTEND_DIR / "pages/6_Teacher_Approvals.py"), default_timeout=15
    )
    at_ta.session_state["user_role"] = "Teacher"
    at_ta.session_state["teacher_authenticated"] = True
    at_ta.session_state["teacher_api_key"] = "mock-key"
    at_ta.session_state["teacher_name"] = "Prof. Mock"
    at_ta.run()
    assert not at_ta.exception

    # Reject without comments must validate on client side before dialog/API call
    at_ta.button(key="ta_reject_btn").click().run()
    assert any("Comments are required" in e.value for e in at_ta.error)
    assert fake.submitted_decisions == []

    # Document Library search + inspect detail flow
    at_dl = AppTest.from_file(str(FRONTEND_DIR / "pages/8_Document_Library.py"), default_timeout=15)
    at_dl.session_state["user_role"] = "Teacher"
    at_dl.session_state["teacher_authenticated"] = True
    at_dl.session_state["teacher_api_key"] = "mock-key"
    at_dl.session_state["teacher_name"] = "Prof. Mock"
    at_dl.run()
    assert not at_dl.exception

    at_dl.button(key="dl_inspect_doc-uuid-0001").click().run()
    assert not at_dl.exception
    assert any("Demand Paging" in md.value for md in at_dl.markdown)
