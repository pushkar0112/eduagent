"""Reusable metric, section, and empty-state card components."""

from __future__ import annotations

import html

import streamlit as st


def metric_card(label: str, value: str | int | float, note: str = "") -> None:
    """Render a bordered KPI metric card."""
    safe_label = html.escape(str(label))
    safe_value = html.escape(str(value))
    safe_note = html.escape(note)
    note_html = f'<div class="edu-metric-note">{safe_note}</div>' if safe_note else ""
    st.markdown(
        f"""
        <div class="edu-metric-card">
          <div class="edu-metric-label">{safe_label}</div>
          <div class="edu-metric-value">{safe_value}</div>
          {note_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_stat_row(items: list[tuple[str, str | int | float, str]]) -> None:
    """Render a responsive row of metric cards."""
    if not items:
        return
    cols = st.columns(len(items))
    for col, (label, value, note) in zip(cols, items, strict=False):
        with col:
            metric_card(label, value, note)


def render_section_card(title: str, body_html: str, subtitle: str = "") -> None:
    """Render a white bordered card container."""
    safe_title = html.escape(title)
    safe_sub = (
        f'<div style="color:#64748B;font-size:0.86rem;margin-bottom:0.55rem;">{html.escape(subtitle)}</div>'
        if subtitle
        else ""
    )
    st.markdown(
        f"""
        <div class="edu-card">
          <div style="font-weight:600;font-size:1.02rem;color:#0F172A;margin-bottom:0.25rem;">{safe_title}</div>
          {safe_sub}
          {body_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_empty_state(title: str, description: str) -> None:
    """Render a clean dashed empty state."""
    safe_title = html.escape(title)
    safe_desc = html.escape(description)
    st.markdown(
        f"""
        <div class="edu-empty-state">
          <div style="font-weight:600;font-size:1.02rem;color:#0F172A;margin-bottom:0.35rem;">{safe_title}</div>
          <div style="font-size:0.9rem;color:#64748B;">{safe_desc}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
