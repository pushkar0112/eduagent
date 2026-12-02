"""Global CSS loader, compact breadcrumb topbar, and auth access gates."""

from __future__ import annotations

import html
from pathlib import Path

import streamlit as st

from frontend.auth import get_role, get_teacher_name, is_teacher_authenticated
from frontend.components.status_badges import status_badge_html

_CSS_PATH = Path(__file__).resolve().parent.parent / "styles" / "main.css"


def inject_global_styles() -> None:
    """Inject the EduAgent SaaS stylesheet."""
    css_text = _CSS_PATH.read_text(encoding="utf-8") if _CSS_PATH.exists() else ""
    if css_text:
        st.markdown(f"<style>{css_text}</style>", unsafe_allow_html=True)


def render_page_header(
    title: str,
    subtitle: str,
    badge_status: str | None = None,
    badge_label: str | None = None,
    *,
    breadcrumb: str = "Workspace",
) -> None:
    """Render a compact SaaS topbar with breadcrumb trail, title, subtitle, and status pill."""
    safe_title = html.escape(title)
    safe_subtitle = html.escape(subtitle)
    safe_crumb = html.escape(breadcrumb)
    badges: list[str] = []
    if badge_status or badge_label:
        badges.append(status_badge_html(badge_status, label=badge_label))
    role = get_role()
    badges.append(status_badge_html(role.lower(), f"{role} Mode"))
    badges_html = "".join(badges)

    markup = (
        '<div class="edu-topbar">'
        "<div>"
        f'<div class="edu-breadcrumb">EduAgent &nbsp;/&nbsp; <strong>{safe_crumb}</strong> &nbsp;/&nbsp; {safe_title}</div>'
        f'<h1 class="edu-h1">{safe_title}</h1>'
        f'<p class="edu-subtitle">{safe_subtitle}</p>'
        "</div>"
        f'<div class="edu-topbar-meta">{badges_html}</div>'
        "</div>"
    )
    st.markdown(markup, unsafe_allow_html=True)


def render_auth_banner(require_teacher: bool = False) -> bool:
    """Enforce Teacher access gates cleanly while preserving existing student/teacher separation."""
    role = get_role()
    teacher_authed = is_teacher_authenticated()

    if not require_teacher:
        return True

    if role != "Teacher":
        st.warning(
            "Teacher mode is required for this workspace. Switch the active profile role to "
            "**Teacher** in the bottom-left sidebar and verify your Teacher API Key."
        )
        return False

    if not teacher_authed:
        st.info(
            "Verify your **Teacher API Key** in the left sidebar (`GET /api/auth/me`) "
            "to unlock teacher uploads, approvals, and library management."
        )
        return False

    teacher_name = get_teacher_name() or "Course Instructor"
    st.caption(f"Verified instructor session: **{teacher_name}**")
    return True
