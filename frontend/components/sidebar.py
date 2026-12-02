"""Compact EduAgent application sidebar with SVG brand mark, grouped Material nav, and bottom profile dock."""

from __future__ import annotations

import html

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
from frontend.components.status_badges import status_badge_html

_WORKSPACE_NAV: list[tuple[str, str, str]] = [
    ("Home.py", "Overview", ":material/home:"),
    ("pages/1_Dashboard.py", "Dashboard", ":material/space_dashboard:"),
    ("pages/3_Study_Materials.py", "Study Materials", ":material/menu_book:"),
    ("pages/4_Quiz_Generator.py", "Quiz Generator", ":material/auto_awesome:"),
    ("pages/5_Take_Quiz.py", "Take Quiz", ":material/quiz:"),
    ("pages/7_Workflow_Monitor.py", "Workflow Monitor", ":material/account_tree:"),
]

_TEACHER_NAV: list[tuple[str, str, str]] = [
    ("pages/2_Upload_Documents.py", "Documents", ":material/upload_file:"),
    ("pages/6_Teacher_Approvals.py", "Teacher Approvals", ":material/verified:"),
    ("pages/8_Document_Library.py", "Document Library", ":material/folder_managed:"),
]


def safe_page_link(path: str, *, label: str, icon: str | None = None) -> None:
    """Render st.page_link in multipage apps and fall back gracefully in isolated AppTest runs."""
    try:
        st.page_link(path, label=label, icon=icon, width="stretch")
    except StreamlitAPIException:
        st.caption(label)


def _render_nav_group(label: str, items: list[tuple[str, str, str]]) -> None:
    st.markdown(f'<div class="edu-nav-group">{html.escape(label)}</div>', unsafe_allow_html=True)
    for path, title, icon in items:
        safe_page_link(path, label=title, icon=icon)


def render_sidebar() -> None:
    """Render compact SaaS sidebar navigation and bottom profile/auth dock."""
    init_session_state()

    with st.sidebar:
        st.markdown(
            """
            <div class="edu-brand">
              <div class="edu-brand-mark">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2">
                  <path d="M22 10v6M2 10l10-5 10 5-10 5z"/>
                  <path d="M6 12v5c3 3 9 3 12 0v-5"/>
                </svg>
              </div>
              <div>
                <div class="edu-brand-title">EduAgent</div>
                <div class="edu-brand-sub">AI Learning Platform</div>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        _render_nav_group("Learning & Pipeline", _WORKSPACE_NAV)
        _render_nav_group("Teacher Studio", _TEACHER_NAV)

        st.markdown('<div style="height:0.55rem;"></div>', unsafe_allow_html=True)
        _render_profile_and_health_dock()


def _render_profile_and_health_dock() -> None:
    """Render user profile/role switcher, teacher login, and API status at bottom of sidebar."""
    current_role = get_role()
    authed = is_teacher_authenticated()
    teacher_name = get_teacher_name() or "Course Instructor"
    display_name = (
        teacher_name if (current_role == "Teacher" and authed) else f"{current_role} Session"
    )
    initials = "".join(part[0].upper() for part in display_name.split()[:2]) or "EA"

    api_badge = _fetch_compact_health_badge()

    st.markdown(
        f"""
        <div class="edu-profile-dock">
          <div class="edu-profile-row">
            <div class="edu-avatar">{html.escape(initials)}</div>
            <div style="min-width:0;flex:1;">
              <div style="font-size:0.80rem;font-weight:600;color:#0F172A;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">
                {html.escape(display_name)}
              </div>
              <div style="margin-top:0.15rem;">{api_badge}</div>
            </div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    selected_role = st.radio(
        "Active Role",
        options=["Student", "Teacher"],
        index=0 if current_role == "Student" else 1,
        horizontal=True,
        key="sidebar_role_radio",
        label_visibility="collapsed",
    )
    if selected_role != current_role:
        st.session_state["user_role"] = selected_role
        st.rerun()

    if selected_role == "Teacher":
        if authed:
            if st.button("Sign out", width="stretch", key="sidebar_logout_btn"):
                logout_teacher()
                st.rerun()
        else:
            with st.form("teacher_signin_form", clear_on_submit=True):
                api_key_input = st.text_input(
                    "Teacher API Key",
                    type="password",
                    placeholder="Teacher API Key",
                    label_visibility="collapsed",
                )
                submitted = st.form_submit_button("Verify & Sign In", width="stretch")
                if submitted:
                    ok, msg = authenticate_teacher(api_key_input)
                    if ok:
                        st.success(msg)
                        st.rerun()
                    else:
                        st.error(msg)


def _fetch_compact_health_badge() -> str:
    """Return a concise HTML pill reflecting live FastAPI + A2A + n8n status."""
    client = get_api_client(allow_teacher_auth=False)
    try:
        health = client.get_health()
        status = str(health.get("status", "ok")).lower()
        return status_badge_html(status, f"API {status.upper()}")
    except Exception:
        return status_badge_html("disconnected", "API Offline")
