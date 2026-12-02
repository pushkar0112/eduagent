"""EduAgent Streamlit Frontend entrypoint (Home / System Overview)."""

from __future__ import annotations

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import streamlit as st

from frontend.auth import get_api_client, get_role, is_teacher_authenticated
from frontend.components import (
    inject_global_styles,
    render_badge,
    render_page_header,
    render_sidebar,
    render_stat_row,
)

st.set_page_config(
    page_title="EduAgent — AI Learning & Assessment Platform",
    page_icon=":material/school:",
    layout="wide",
    initial_sidebar_state="expanded",
)

inject_global_styles()
render_sidebar()

render_page_header(
    title="EduAgent Workspace",
    subtitle="AI-Powered Learning and Assessment Platform grounded in textbook citations and multi-agent verification.",
    breadcrumb="Overview",
)

client = get_api_client(allow_teacher_auth=False)
health_data: dict = {}
api_reachable = False
try:
    health_data = client.get_health()
    api_reachable = True
except Exception as exc:
    st.error(f"Could not connect to FastAPI backend at `{client.base_url}`: {exc}")

if api_reachable:
    checks = health_data.get("checks") or {}
    cfg_summary = health_data.get("config") or {}
    db_check = checks.get("database") or {}
    gemini_check = checks.get("gemini") or {}
    a2a_check = checks.get("a2a_specialist") or checks.get("a2a") or {}
    n8n_configured = cfg_summary.get("n8n_configured")
    n8n_status = (
        "CONFIGURED"
        if n8n_configured is True
        else (
            "NOT CONFIGURED"
            if n8n_configured is False
            else str((checks.get("n8n") or {}).get("status", "unknown")).upper()
        )
    )
    render_stat_row(
        [
            (
                "Backend API",
                str(health_data.get("status", "unknown")).upper(),
                f"v{health_data.get('version', '?')} · {health_data.get('environment', '?')}",
                "activity",
            ),
            (
                "Database & Gemini",
                f"{str(db_check.get('status', 'unknown')).upper()} / {str(gemini_check.get('status', 'unknown')).upper()}",
                str(gemini_check.get("detail") or db_check.get("detail") or "")[:52],
                "notes",
            ),
            (
                "A2A Specialist",
                str(a2a_check.get("status", "unknown")).upper(),
                str(a2a_check.get("detail") or cfg_summary.get("a2a_specialist_url") or "")[:52],
                "shield",
            ),
            (
                "n8n & ChromaDB",
                n8n_status,
                f"Index: {cfg_summary.get('chroma_collection', 'eduagent_materials')}",
                "documents",
            ),
        ]
    )

st.markdown('<div style="height:0.6rem;"></div>', unsafe_allow_html=True)

col_teacher, col_student = st.columns(2)

with col_teacher, st.container(border=True):
    st.markdown("**Teacher Studio**")
    st.caption(
        "Upload PDF chapters, run multi-agent generation, audit RAG citations & A2A verification, "
        "and approve finalized course materials."
    )
    t1, t2 = st.columns(2)
    with t1:
        st.page_link(
            "pages/1_Dashboard.py",
            label="Dashboard",
            icon=":material/space_dashboard:",
            width="stretch",
        )
        st.page_link(
            "pages/6_Teacher_Approvals.py",
            label="Teacher Approvals",
            icon=":material/verified:",
            width="stretch",
        )
    with t2:
        st.page_link(
            "pages/2_Upload_Documents.py",
            label="Upload Documents",
            icon=":material/upload_file:",
            width="stretch",
        )
        st.page_link(
            "pages/8_Document_Library.py",
            label="Document Library",
            icon=":material/folder_managed:",
            width="stretch",
        )

with col_student, st.container(border=True):
    st.markdown("**Student Learning & Pipeline Inspection**")
    st.caption(
        "Read cited study materials, configure or review quizzes, take interactive exams, "
        "and trace end-to-end LangGraph & n8n execution stages."
    )
    s1, s2 = st.columns(2)
    with s1:
        st.page_link(
            "pages/3_Study_Materials.py",
            label="Study Materials",
            icon=":material/menu_book:",
            width="stretch",
        )
        st.page_link(
            "pages/5_Take_Quiz.py", label="Take Quiz", icon=":material/quiz:", width="stretch"
        )
    with s2:
        st.page_link(
            "pages/4_Quiz_Generator.py",
            label="Quiz Generator",
            icon=":material/auto_awesome:",
            width="stretch",
        )
        st.page_link(
            "pages/7_Workflow_Monitor.py",
            label="Workflow Monitor",
            icon=":material/account_tree:",
            width="stretch",
        )

with st.container(border=True):
    c_left, c_right = st.columns([3, 1])
    with c_left:
        st.markdown("**Access & Credential Boundary**")
        if get_role() == "Teacher" and is_teacher_authenticated():
            st.caption(
                "Teacher credentials are held strictly in session state (`X-Teacher-API-Key` verified via `GET /api/auth/me`). "
                "Switching to Student mode immediately stops attaching teacher headers."
            )
        elif get_role() == "Teacher":
            st.caption(
                "Enter your Teacher API Key in the bottom-left sidebar profile dock to unlock document uploads, "
                "library management, generation execution, and HITL approvals."
            )
        else:
            st.caption(
                "Active role is Student: protected teacher endpoints are blocked cleanly and no instructor credentials are transmitted."
            )
    with c_right:
        if get_role() == "Teacher" and is_teacher_authenticated():
            render_badge("verified", "Teacher Verified")
        elif get_role() == "Teacher":
            render_badge("warning", "Sign-In Needed")
        else:
            render_badge("student", "Student Active")
