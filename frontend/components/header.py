"""Global CSS injection, page headers, and auth status banners."""

from __future__ import annotations

import html
from pathlib import Path

import streamlit as st

from frontend.auth import get_role, get_teacher_name, is_teacher_authenticated
from frontend.components.status_badges import status_badge_html

_CSS_PATH = Path(__file__).resolve().parent.parent / "styles" / "main.css"


def inject_global_styles() -> None:
    """Inject the shared EduAgent stylesheet once per page script run."""
    css_text = _CSS_PATH.read_text(encoding="utf-8") if _CSS_PATH.exists() else ""
    if css_text:
        st.markdown(f"<style>{css_text}</style>", unsafe_allow_html=True)


def render_page_header(
    title: str,
    subtitle: str,
    badge_status: str | None = None,
    badge_label: str | None = None,
) -> None:
    """Render a clean SaaS header card with optional status badge."""
    safe_title = html.escape(title)
    safe_subtitle = html.escape(subtitle)
    badge_html = (
        status_badge_html(badge_status, label=badge_label) if badge_status or badge_label else ""
    )
    st.markdown(
        f"""
        <div class="edu-page-header">
          <div style="display:flex; justify-content:space-between; align-items:center; gap:0.75rem; flex-wrap:wrap;">
            <h1 class="edu-page-title">{safe_title}</h1>
            <div>{badge_html}</div>
          </div>
          <p class="edu-page-subtitle">{safe_subtitle}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_auth_banner(require_teacher: bool = False) -> bool:
    """Show current role/auth notice and return True if page access is permitted."""
    role = get_role()
    teacher_authed = is_teacher_authenticated()

    if not require_teacher:
        return True

    if role != "Teacher":
        st.warning(
            "Teacher mode is required for this page. Switch the active role to **Teacher** "
            "and authenticate with a Teacher API key in the sidebar."
        )
        return False

    if not teacher_authed:
        st.info(
            "Sign in with your **Teacher API Key** in the left sidebar (`GET /api/auth/me`) "
            "to access protected teacher endpoints."
        )
        return False

    teacher_name = get_teacher_name() or "Teacher"
    st.caption(f"Signed in as **{teacher_name}** via verified `X-Teacher-API-Key`.")
    return True
