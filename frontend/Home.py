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
    if get_role() == "Teacher":
        st.error(f"Could not connect to the backend: {exc}")
    else:
        st.warning("EduAgent services are temporarily unavailable. Please try again shortly.")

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
    if get_role() == "Student":
        is_ready = str(health_data.get("status", "unknown")).lower() == "ok"
        render_badge(
            "ready" if is_ready else "warning",
            "Learning workspace ready" if is_ready else "Some learning services need attention",
        )
    else:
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
                    str(a2a_check.get("detail") or cfg_summary.get("a2a_specialist_url") or "")[
                        :52
                    ],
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

if get_role() == "Student":
    st.markdown("### Learn with your course materials")
    st.caption("Open cited study notes, build a quiz, or continue an interactive exam.")
    col_notes, col_quiz, col_exam = st.columns(3)
    with col_notes, st.container(border=True):
        st.markdown("**Study Materials**")
        st.caption("Review generated notes and their source citations.")
        st.page_link(
            "pages/3_Study_Materials.py",
            label="Open study materials",
            icon=":material/menu_book:",
            width="stretch",
        )
    with col_quiz, st.container(border=True):
        st.markdown("**Quiz Generator**")
        st.caption("Create practice questions from a chapter or topic.")
        st.page_link(
            "pages/4_Quiz_Generator.py",
            label="Create a quiz",
            icon=":material/auto_awesome:",
            width="stretch",
        )
    with col_exam, st.container(border=True):
        st.markdown("**Take Quiz**")
        st.caption("Work through an interactive practice session.")
        st.page_link(
            "pages/5_Take_Quiz.py", label="Take a quiz", icon=":material/quiz:", width="stretch"
        )
else:
    st.markdown("### Teacher Studio")
    st.caption("Prepare course content, inspect AI-generated work, and review approval requests.")
    col_upload, col_library, col_approvals = st.columns(3)
    with col_upload, st.container(border=True):
        st.markdown("**Documents**")
        st.caption("Upload PDF chapters for indexing and generation.")
        st.page_link(
            "pages/2_Upload_Documents.py",
            label="Upload a PDF",
            icon=":material/upload_file:",
            width="stretch",
        )
    with col_library, st.container(border=True):
        st.markdown("**Document Library**")
        st.caption("Browse and manage indexed course documents.")
        st.page_link(
            "pages/8_Document_Library.py",
            label="Open library",
            icon=":material/folder_managed:",
            width="stretch",
        )
    with col_approvals, st.container(border=True):
        st.markdown("**Teacher Approvals**")
        st.caption("Review generation runs waiting for human approval.")
        st.page_link(
            "pages/6_Teacher_Approvals.py",
            label="Open review queue",
            icon=":material/verified:",
            width="stretch",
        )

if get_role() == "Teacher":
    with st.expander("Platform service status", expanded=False):
        if api_reachable:
            check_rows = [
                {
                    "Service": name.replace("_", " ").title(),
                    "Status": str((info or {}).get("status", "unknown")).title(),
                }
                for name, info in checks.items()
            ]
            if check_rows:
                st.dataframe(check_rows, width="stretch", hide_index=True)
        if not is_teacher_authenticated():
            st.info(
                "Verify your teacher account in the sidebar to access document uploads, approvals, and library management."
            )
