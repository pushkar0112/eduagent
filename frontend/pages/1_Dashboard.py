"""Page 1: System & Operations Dashboard."""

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
    render_badge,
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

render_page_header(
    title="Good morning, welcome back!",
    subtitle="Your AI-powered learning workspace.",
    breadcrumb="Workspace",
)

public_client = get_api_client(allow_teacher_auth=False)
teacher_client = get_api_client(allow_teacher_auth=True)

health: dict = {}
try:
    health = public_client.get_health()
except APIError as exc:
    st.error(f"Backend health check failed ({exc.status_code}): {exc.message}")
except Exception as exc:
    st.error(f"Could not connect to backend: {exc}")

docs_data: dict | None = None
pending_approvals: list[dict] | None = None
teacher_authed = get_role() == "Teacher" and is_teacher_authenticated()

if teacher_authed:
    try:
        docs_data = teacher_client.list_documents(limit=100)
    except APIError as exc:
        st.warning(f"Could not fetch documents: {exc.message}")

    try:
        pending_approvals = teacher_client.list_pending_approvals()
    except APIError as exc:
        st.warning(f"Could not fetch pending approvals: {exc.message}")

tracked = get_tracked_requests()

doc_count_display: str | int = docs_data.get("total", 0) if docs_data is not None else "Sign in"
pending_count_display: str | int = (
    len(pending_approvals) if pending_approvals is not None else "Sign in"
)

render_stat_row(
    [
        ("Uploaded Documents", doc_count_display, "Live via GET /api/documents", "documents"),
        (
            "Generated Study Materials",
            len(tracked),
            "Tracked this session (no global list API)",
            "notes",
        ),
        ("Generated Quizzes", len(tracked), "Tracked this session (no global list API)", "quiz"),
        (
            "Pending Approvals",
            pending_count_display,
            "Awaiting HITL via /api/approvals/pending",
            "approval",
        ),
    ]
)

st.markdown('<div style="height:0.55rem;"></div>', unsafe_allow_html=True)

# Quick Actions Toolbar
qa_cols = st.columns(5)
with qa_cols[0]:
    safe_page_link("pages/2_Upload_Documents.py", label="Upload PDF", icon=":material/upload_file:")
with qa_cols[1]:
    safe_page_link(
        "pages/3_Study_Materials.py", label="Study Materials", icon=":material/menu_book:"
    )
with qa_cols[2]:
    safe_page_link(
        "pages/4_Quiz_Generator.py", label="Quiz Generator", icon=":material/auto_awesome:"
    )
with qa_cols[3]:
    safe_page_link("pages/5_Take_Quiz.py", label="Take Quiz", icon=":material/quiz:")
with qa_cols[4]:
    safe_page_link("pages/6_Teacher_Approvals.py", label="Review Queue", icon=":material/verified:")

st.markdown('<div style="height:0.35rem;"></div>', unsafe_allow_html=True)

col_left, col_right = st.columns([3, 2])

with col_left:
    with st.container(border=True):
        st.markdown("**Recent Document Activity**")
        if not teacher_authed:
            render_empty_state(
                "Teacher Sign-In Required",
                "Switch to Teacher mode in the sidebar and verify your API key to load GET /api/documents.",
            )
        elif not (docs_data and docs_data.get("documents")):
            render_empty_state(
                "No Documents Uploaded",
                "Upload a PDF textbook chapter in Documents to index pages into ChromaDB.",
            )
        else:
            docs = docs_data["documents"][:8]
            doc_rows = [
                {
                    "Document": d.get("filename"),
                    "Subject": d.get("subject") or "-",
                    "Pages": d.get("page_count"),
                    "Chunks": d.get("chunk_count"),
                    "Status": d.get("status"),
                }
                for d in docs
            ]
            st.dataframe(doc_rows, width="stretch", hide_index=True)

    with st.container(border=True):
        st.markdown("**Recent Generation Requests & Learning Activity**")
        if not tracked:
            st.caption(
                "No generation requests launched in this browser session yet. Generate study materials/quizzes "
                "or open Workflow Monitor with an existing Request ID."
            )
        else:
            st.dataframe(tracked[:10], width="stretch", hide_index=True)

with col_right:
    with st.container(border=True):
        st.markdown("**Pending Teacher Approvals**")
        if not teacher_authed:
            render_empty_state(
                "Teacher Sign-In Required",
                "Authenticate as Teacher to view active HITL approval interrupts.",
            )
        elif not pending_approvals:
            render_empty_state(
                "Approval Queue Clear",
                "No generation runs are currently waiting at human_approval.",
            )
        else:
            for item in pending_approvals[:6]:
                c_a, c_b = st.columns([3, 1])
                c_a.markdown(f"**{item.get('chapter_name', 'Untitled')}**")
                c_a.caption(
                    f"{item.get('document_name') or ''} · `{str(item.get('request_id'))[:8]}`"
                )
                with c_b:
                    render_badge(item.get("workflow_status"))

    with st.container(border=True):
        st.markdown("**Workflow & Infrastructure Readiness**")
        if health:
            checks = health.get("checks") or {}
            check_rows = [
                {
                    "Service": name.replace("_", " ").title(),
                    "State": info.get("status", "unknown"),
                    "Details": info.get("detail", ""),
                }
                for name, info in checks.items()
            ]
            st.dataframe(check_rows, width="stretch", hide_index=True)
        else:
            st.caption("Backend health telemetry unavailable.")
