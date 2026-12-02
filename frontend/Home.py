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
    page_title="EduAgent — AI Study Material & Quiz Platform",
    page_icon="📘",
    layout="wide",
    initial_sidebar_state="expanded",
)

inject_global_styles()
render_sidebar()

render_page_header(
    title="EduAgent Workspace",
    subtitle=(
        "Multi-agent textbook ingestion, RAG retrieval, CrewAI study note & quiz generation, "
        "A2A verification, and human-in-the-loop teacher approval."
    ),
    badge_status=get_role().lower(),
    badge_label=f"Role: {get_role()}",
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
                f"v{health_data.get('version', '?')} ({health_data.get('environment', '?')})",
            ),
            (
                "Database & Gemini",
                f"{str(db_check.get('status', 'unknown')).upper()} / {str(gemini_check.get('status', 'unknown')).upper()}",
                str(gemini_check.get("detail") or db_check.get("detail") or "")[:60],
            ),
            (
                "A2A Specialist",
                str(a2a_check.get("status", "unknown")).upper(),
                str(a2a_check.get("detail") or cfg_summary.get("a2a_specialist_url") or "")[:60],
            ),
            (
                "n8n & Chroma Collection",
                n8n_status,
                f"Collection: {cfg_summary.get('chroma_collection', 'N/A')}",
            ),
        ]
    )

st.markdown("### Workspace Workflows")

col_teacher, col_student = st.columns(2)

with col_teacher:
    st.markdown(
        """
        <div class="edu-card">
          <h3 style="margin-top:0;">Teacher Authoring &amp; Review</h3>
          <p style="color:#475569;font-size:0.92rem;">
            Upload PDF textbook chapters, trigger multi-agent study note &amp; quiz generation,
            inspect RAG citations and A2A verification results, and submit HITL approval decisions.
          </p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.page_link("pages/1_Dashboard.py", label="Open Operations Dashboard")
    st.page_link("pages/2_Upload_Documents.py", label="Upload PDF Chapters")
    st.page_link("pages/6_Teacher_Approvals.py", label="Review Pending Teacher Approvals")
    st.page_link("pages/8_Document_Library.py", label="Manage Document Library")

with col_student:
    st.markdown(
        """
        <div class="edu-card">
          <h3 style="margin-top:0;">Student Learning &amp; Workflow Inspection</h3>
          <p style="color:#475569;font-size:0.92rem;">
            Inspect study materials and page-level textbook citations, generate previews,
            take interactive quizzes, and trace workflow execution stages by Request ID.
          </p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.page_link("pages/3_Study_Materials.py", label="Browse & Generate Study Materials")
    st.page_link("pages/4_Quiz_Generator.py", label="Generate & Inspect Quizzes")
    st.page_link("pages/5_Take_Quiz.py", label="Take Interactive Quiz")
    st.page_link("pages/7_Workflow_Monitor.py", label="Inspect Workflow Monitor")

st.markdown("### Authentication & Access Boundary")
if get_role() == "Teacher" and is_teacher_authenticated():
    render_badge("verified", "Teacher Session Active")
    st.write(
        "Your `X-Teacher-API-Key` is held in Streamlit session state only and verified against "
        "`GET /api/auth/me`. Switching back to **Student** stops attaching the teacher key to API requests."
    )
elif get_role() == "Teacher":
    render_badge("warning", "Teacher Sign-In Required")
    st.info(
        "Enter your Teacher API Key in the left sidebar to unlock document upload, "
        "library management, generation execution, and teacher approval decisions."
    )
else:
    render_badge("student", "Student Mode Active")
    st.info(
        "You are browsing in **Student** mode. Protected teacher endpoints (document library, "
        "approvals, automation triggers) are hidden and teacher credentials are never sent."
    )
