"""Reusable SaaS KPI bento cards, panels, SVG icons, and empty states."""

from __future__ import annotations

import html

import streamlit as st

_ICONS: dict[str, str] = {
    "documents": '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>',
    "notes": '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/></svg>',
    "quiz": '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>',
    "approval": '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M9 11l3 3L22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/></svg>',
    "activity": '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/></svg>',
    "shield": '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg>',
}


def metric_card(
    label: str,
    value: str | int | float,
    note: str = "",
    *,
    icon: str = "activity",
) -> None:
    """Render a compact Linear-style KPI card."""
    safe_label = html.escape(str(label))
    safe_value = html.escape(str(value))
    safe_note = html.escape(note)
    icon_svg = _ICONS.get(icon, _ICONS["activity"])
    note_html = f'<div class="edu-kpi-note">{safe_note}</div>' if safe_note else ""
    st.markdown(
        f"""
        <div class="edu-kpi">
          <div class="edu-kpi-top">
            <span class="edu-kpi-label">{safe_label}</span>
            <span class="edu-kpi-icon">{icon_svg}</span>
          </div>
          <div class="edu-kpi-val">{safe_value}</div>
          {note_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_stat_row(
    items: list[tuple[str, str | int | float, str] | tuple[str, str | int | float, str, str]],
) -> None:
    """Render a responsive 2-4 column strip of KPI cards."""
    if not items:
        return
    cols = st.columns(len(items))
    for col, entry in zip(cols, items, strict=False):
        label, value, note = entry[0], entry[1], entry[2]
        icon = entry[3] if len(entry) > 3 else "activity"
        with col:
            metric_card(label, value, note, icon=icon)


def render_section_card(title: str, body_html: str, subtitle: str = "") -> None:
    """Render a crisp bordered white panel."""
    safe_title = html.escape(title)
    safe_sub = f'<p class="edu-panel-sub">{html.escape(subtitle)}</p>' if subtitle else ""
    st.markdown(
        f"""
        <div class="edu-panel">
          <div class="edu-panel-title">{safe_title}</div>
          {safe_sub}
          {body_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_empty_state(title: str, description: str) -> None:
    """Render a compact dashed empty state."""
    safe_title = html.escape(title)
    safe_desc = html.escape(description)
    st.markdown(
        f"""
        <div class="edu-empty">
          <div class="edu-empty-title">{safe_title}</div>
          <div class="edu-empty-desc">{safe_desc}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
