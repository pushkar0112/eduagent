"""Reusable UI components for the EduAgent Streamlit frontend."""

from frontend.components.cards import (
    metric_card,
    render_empty_state,
    render_section_card,
    render_stat_row,
)
from frontend.components.citations import (
    render_citations_list,
    render_evidence_passages,
)
from frontend.components.header import (
    inject_global_styles,
    render_auth_banner,
    render_page_header,
)
from frontend.components.quiz_components import (
    extract_a2a_details,
    render_mcq_card,
    render_quiz_review_summary,
    render_study_notes,
)
from frontend.components.sidebar import render_sidebar
from frontend.components.status_badges import (
    render_badge,
    status_badge_html,
)

__all__ = [
    "extract_a2a_details",
    "inject_global_styles",
    "metric_card",
    "render_auth_banner",
    "render_badge",
    "render_citations_list",
    "render_empty_state",
    "render_evidence_passages",
    "render_mcq_card",
    "render_page_header",
    "render_quiz_review_summary",
    "render_section_card",
    "render_sidebar",
    "render_stat_row",
    "render_study_notes",
    "status_badge_html",
]
