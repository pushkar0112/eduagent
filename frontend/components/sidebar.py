"""Consistent sidebar navigation, role switching, teacher authentication, and system status."""

from __future__ import annotations

import streamlit as st
from streamlit.errors import StreamlitAPIException

from frontend.auth import (
    authenticate_teacher,
    get_api_client,
    get_role,
    get_teacher_name,
    init_session_state,
    is_teacher_authenticated,
    logout_teacher,
)
from frontend.components.status_badges import render_badge

_NAV_ITEMS: list[tuple[str, str, bool]] = [
    ("Home.py", "Home", False),
    ("pages/1_Dashboard.py", "Dashboard", False),
    ("pages/2_Upload_Documents.py", "Upload Documents", True),
    ("pages/3_Study_Materials.py", "Study Materials", False),
    ("pages/4_Quiz_Generator.py", "Quiz Generator", False),
    ("pages/5_Take_Quiz.py", "Take Quiz", False),
    ("pages/6_Teacher_Approvals.py", "Teacher Approvals", True),
    ("pages/7_Workflow_Monitor.py", "Workflow Monitor", False),
    ("pages/8_Document_Library.py", "Document Library", True),
]


def render_sidebar() -> None:
    """Render shared navigation, role switcher, teacher auth widget, and backend health."""
    init_session_state()

    with st.sidebar:
        st.markdown(
            """
            <div style="padding:0.25rem 0 0.75rem 0;border-bottom:1px solid #E2E8F0;margin-bottom:0.85rem;">
              <div style="font-size:1.25rem;font-weight:700;color:#0F172A;letter-spacing:-0.02em;">EduAgent</div>
              <div style="font-size:0.78rem;color:#64748B;">Multi-Agent Study &amp; Quiz Workspace</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # Role switcher (never exposes or hardcodes teacher key)
        current_role = get_role()
        selected_role = st.radio(
            "Workspace Role",
            options=["Student", "Teacher"],
            index=0 if current_role == "Student" else 1,
            horizontal=True,
            key="sidebar_role_radio",
        )
        if selected_role != current_role:
            st.session_state["user_role"] = selected_role
            st.rerun()

        if selected_role == "Teacher":
            if is_teacher_authenticated():
                teacher_name = get_teacher_name() or "Teacher"
                st.success(f"Authenticated: {teacher_name}")
                if st.button(
                    "Sign out Teacher", use_container_width=True, key="sidebar_logout_btn"
                ):
                    logout_teacher()
                    st.rerun()
            else:
                with st.form("teacher_signin_form", clear_on_submit=True):
                    api_key_input = st.text_input(
                        "Teacher API Key",
                        type="password",
                        placeholder="Enter X-Teacher-API-Key",
                    )
                    submitted = st.form_submit_button("Verify & Sign In", use_container_width=True)
                    if submitted:
                        ok, msg = authenticate_teacher(api_key_input)
                        if ok:
                            st.success(msg)
                            st.rerun()
                        else:
                            st.error(msg)
        else:
            st.caption("Student mode uses public generation/workflow endpoints only.")

        st.divider()
        st.caption("Navigation")
        for path, label, teacher_only in _NAV_ITEMS:
            display = f"{label} (Teacher)" if teacher_only else label
            try:
                st.page_link(path, label=display)
            except StreamlitAPIException:
                st.caption(display)

        st.divider()
        _render_sidebar_health()


def _render_sidebar_health() -> None:
    """Query /api/health safely to display live backend connectivity."""
    st.caption("Backend Status")
    client = get_api_client(allow_teacher_auth=False)
    try:
        health = client.get_health()
        status = health.get("status", "unknown")
        render_badge(status, f"API: {status}")
        checks = health.get("checks") or {}
        cfg_summary = health.get("config") or {}
        a2a_detail = (checks.get("a2a_specialist") or checks.get("a2a") or {}).get(
            "status", "unknown"
        )
        n8n_detail = (
            "configured"
            if cfg_summary.get("n8n_configured")
            else (checks.get("n8n") or {}).get("status", "not_configured")
        )
        st.caption(f"A2A: `{a2a_detail}` | n8n: `{n8n_detail}`")
    except Exception:
        render_badge("disconnected", "API: unreachable")
        st.caption(f"Base URL: `{client.base_url}`")
