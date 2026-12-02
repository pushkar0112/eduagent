"""Role-aware learning and teacher workspace dashboard."""

from __future__ import annotations

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import streamlit as st

from frontend.api_client import APIError
from frontend.auth import get_api_client, get_role, get_tracked_requests, is_teacher_authenticated
from frontend.components import (
    inject_global_styles,
    render_empty_state,
    render_page_header,
    render_sidebar,
    render_stat_row,
)
from frontend.components.sidebar import safe_page_link

st.set_page_config(
    page_title="Dashboard — EduAgent", page_icon=":material/space_dashboard:", layout="wide"
)
inject_global_styles()
render_sidebar()

role = get_role()
teacher_authed = role == "Teacher" and is_teacher_authenticated()
title = "Your learning workspace" if role == "Student" else "Teacher dashboard"
subtitle = (
    "Pick up where you left off, or create a new study session."
    if role == "Student"
    else "Manage learning content, review generation runs, and keep approvals moving."
)
render_page_header(title=title, subtitle=subtitle, breadcrumb="Workspace")

public_client = get_api_client(allow_teacher_auth=False)
health: dict = {}
try:
    health = public_client.get_health()
except APIError as exc:
    st.warning(f"EduAgent services are temporarily unavailable ({exc.status_code}).")
except Exception:
    st.warning("EduAgent services are temporarily unavailable. Please try again shortly.")

tracked = get_tracked_requests()

if role == "Student":
    render_stat_row(
        [
            ("Generation requests", len(tracked), "From this browser session", "activity"),
            (
                "Study materials",
                "—",
                "No all-time materials count is available",
                "notes",
            ),
            ("Quizzes", "—", "No all-time quiz count is available", "quiz"),
        ]
    )
else:
    docs_data: dict | None = None
    pending_approvals: list[dict] | None = None
    if teacher_authed:
        teacher_client = get_api_client(allow_teacher_auth=True)
        try:
            docs_data = teacher_client.list_documents(limit=100)
        except APIError as exc:
            st.warning(f"Could not fetch documents: {exc.message}")
        try:
            pending_approvals = teacher_client.list_pending_approvals()
        except APIError as exc:
            st.warning(f"Could not fetch pending approvals: {exc.message}")

    render_stat_row(
        [
            (
                "Uploaded documents",
                docs_data.get("total", 0) if docs_data is not None else "—",
                "Live document library"
                if docs_data is not None
                else "Verify your teacher account to load",
                "documents",
            ),
            ("Generation requests", len(tracked), "From this browser session", "activity"),
            (
                "Pending approvals",
                len(pending_approvals) if pending_approvals is not None else "—",
                "Live human review queue"
                if pending_approvals is not None
                else "Verify your teacher account to load",
                "approval",
            ),
        ]
    )

st.markdown('<div style="height:0.45rem;"></div>', unsafe_allow_html=True)

if role == "Student":
    st.markdown('<div class="edu-section-heading">Continue learning</div>', unsafe_allow_html=True)
    action_cols = st.columns(3)
    with action_cols[0]:
        safe_page_link(
            "pages/3_Study_Materials.py", label="Study Materials", icon=":material/menu_book:"
        )
    with action_cols[1]:
        safe_page_link(
            "pages/4_Quiz_Generator.py", label="Create a Quiz", icon=":material/auto_awesome:"
        )
    with action_cols[2]:
        safe_page_link("pages/5_Take_Quiz.py", label="Take a Quiz", icon=":material/quiz:")

    col_left, col_right = st.columns([3, 2])
    with col_left, st.container(border=True):
        st.markdown("**Recent generation requests**")
        if tracked:
            st.dataframe(tracked[:8], width="stretch", hide_index=True)
        else:
            render_empty_state(
                "Your study space is ready",
                "Create study materials or a quiz to see your recent requests here. Generated content and citations remain available in their workspaces.",
            )
    with col_right, st.container(border=True):
        st.markdown("**Start with a study session**")
        st.caption(
            "Review cited notes, build a quiz from your learning material, or take an existing quiz."
        )
        safe_page_link(
            "pages/3_Study_Materials.py",
            label="Browse study materials",
            icon=":material/arrow_forward:",
        )
else:
    st.markdown('<div class="edu-section-heading">Teacher studio</div>', unsafe_allow_html=True)
    action_cols = st.columns(3)
    with action_cols[0]:
        safe_page_link(
            "pages/2_Upload_Documents.py", label="Upload PDF", icon=":material/upload_file:"
        )
    with action_cols[1]:
        safe_page_link(
            "pages/8_Document_Library.py",
            label="Document Library",
            icon=":material/folder_managed:",
        )
    with action_cols[2]:
        safe_page_link(
            "pages/6_Teacher_Approvals.py", label="Review Queue", icon=":material/verified:"
        )

    col_left, col_right = st.columns([3, 2])
    with col_left, st.container(border=True):
        st.markdown("**Recent documents**")
        if not teacher_authed:
            render_empty_state(
                "Verify your teacher account",
                "Use the teacher sign-in control in the sidebar to load document and approval data.",
            )
        elif docs_data and docs_data.get("documents"):
            doc_rows = [
                {
                    "Document": d.get("filename"),
                    "Subject": d.get("subject") or "—",
                    "Pages": d.get("page_count"),
                    "Status": d.get("status"),
                }
                for d in docs_data["documents"][:8]
            ]
            st.dataframe(doc_rows, width="stretch", hide_index=True)
        else:
            render_empty_state(
                "No documents yet", "Upload a PDF chapter to prepare learning materials."
            )
        st.markdown("**Recent generation requests**")
        if tracked:
            st.dataframe(tracked[:8], width="stretch", hide_index=True)
        else:
            st.caption("Requests started in this browser session will appear here.")

    with col_right, st.container(border=True):
        st.markdown("**Pending approvals**")
        if not teacher_authed:
            render_empty_state(
                "Teacher sign-in required", "Verify your teacher account to view the review queue."
            )
        elif not pending_approvals:
            render_empty_state(
                "Approval queue clear", "No generation runs are currently waiting for review."
            )
        else:
            for item in pending_approvals[:6]:
                st.markdown(f"**{item.get('chapter_name', 'Untitled')}**")
                st.caption(f"{item.get('document_name') or ''} · {str(item.get('request_id'))[:8]}")

        if health:
            st.markdown("**Platform status**")
            st.caption(f"Backend: {str(health.get('status', 'unknown')).title()}")
