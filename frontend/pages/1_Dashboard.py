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
    render_empty_state,
    render_page_header,
    render_sidebar,
    render_stat_row,
)

st.set_page_config(page_title="Dashboard — EduAgent", page_icon="📊", layout="wide")
inject_global_styles()
render_sidebar()

render_page_header(
    title="Dashboard",
    subtitle="Real-time backend health, uploaded textbooks, pending approvals, and session generation activity.",
    badge_status=get_role().lower(),
    badge_label=f"{get_role()} View",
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

doc_count_display: str | int = (
    docs_data.get("total", 0) if docs_data is not None else "Sign in (Teacher)"
)
pending_count_display: str | int = (
    len(pending_approvals) if pending_approvals is not None else "Sign in (Teacher)"
)

render_stat_row(
    [
        ("Total Documents", doc_count_display, "From GET /api/documents"),
        ("Pending Approvals", pending_count_display, "From GET /api/approvals/pending"),
        ("Session Requests", len(tracked), "Requests tracked in current UI session"),
        (
            "System Health",
            str(health.get("status", "unknown")).upper() if health else "UNAVAILABLE",
            f"v{health.get('version', '-')}" if health else "Backend unreachable",
        ),
    ]
)

st.info(
    "**Backend Data Scope Note:** Historical database totals across all past runs "
    "(e.g., all-time generated study materials, approved count, and rejected count) are not shown "
    "because the backend currently does not expose a global `GET /api/generation` list endpoint. "
    "Use `Workflow Monitor` with any `request_id` or review active items in `Teacher Approvals`."
)

if health:
    st.markdown("### Component Readiness (`GET /api/health`)")
    checks = health.get("checks") or {}
    check_rows = [
        {
            "Component": name.upper(),
            "Status": info.get("status", "unknown"),
            "Detail": info.get("detail", ""),
        }
        for name, info in checks.items()
    ]
    st.dataframe(check_rows, use_container_width=True, hide_index=True)

col_left, col_right = st.columns(2)

with col_left:
    st.markdown("### Recent Uploaded Documents")
    if not teacher_authed:
        render_empty_state(
            "Teacher Authentication Required",
            "Switch to Teacher role and authenticate in the sidebar to view GET /api/documents.",
        )
    elif not (docs_data and docs_data.get("documents")):
        render_empty_state(
            "No Documents Uploaded",
            "Upload a textbook PDF chapter in Upload Documents to begin.",
        )
    else:
        doc_rows = [
            {
                "Filename": d.get("filename"),
                "Subject": d.get("subject") or "-",
                "Chapter": d.get("chapter") or "-",
                "Pages": d.get("page_count"),
                "Chunks": d.get("chunk_count"),
                "Status": d.get("status"),
            }
            for d in docs_data["documents"][:10]
        ]
        st.dataframe(doc_rows, use_container_width=True, hide_index=True)

with col_right:
    st.markdown("### Pending Teacher Approvals")
    if not teacher_authed:
        render_empty_state(
            "Teacher Authentication Required",
            "Switch to Teacher role and authenticate in the sidebar to inspect pending approvals.",
        )
    elif not pending_approvals:
        render_empty_state(
            "No Pending Approvals",
            "Requests waiting at the human_approval interrupt will appear here.",
        )
    else:
        approval_rows = [
            {
                "Request ID": item.get("request_id"),
                "Chapter": item.get("chapter_name"),
                "Document": item.get("document_name"),
                "Verdict": item.get("reviewer_verdict") or "-",
                "Revisions": item.get("revision_count", 0),
                "Status": item.get("workflow_status"),
            }
            for item in pending_approvals[:10]
        ]
        st.dataframe(approval_rows, use_container_width=True, hide_index=True)

if tracked:
    st.markdown("### Requests Tracked in This Session")
    st.dataframe(tracked, use_container_width=True, hide_index=True)
