"""Semantic status badges and pipeline state pills."""

from __future__ import annotations

import html

import streamlit as st

_SUCCESS_STATUSES = {
    "approved",
    "pass",
    "passed",
    "completed",
    "processed",
    "ready",
    "ok",
    "healthy",
    "configured",
    "verified",
    "receipt_verified",
    "delivered",
    "sent",
    "connected",
}

_WARNING_STATUSES = {
    "waiting_for_approval",
    "awaiting_approval",
    "pending",
    "revision_requested",
    "request_revision",
    "needs_revision",
    "escalated",
    "running",
    "processing",
    "in_progress",
    "degraded",
    "queued",
    "not_verified",
    "not_configured",
    "warning",
}

_DANGER_STATUSES = {
    "rejected",
    "reject",
    "fail",
    "failed",
    "error",
    "unhealthy",
    "disconnected",
    "blocked",
    "conflict",
}

_INFO_STATUSES = {
    "approve",
    "draft",
    "preview",
    "triggered",
    "submitted",
    "teacher",
    "student",
}


def status_variant(status: str | None) -> str:
    """Map a status string to a semantic CSS badge variant name."""
    normalized = (status or "").strip().lower().replace(" ", "_")
    if normalized in _SUCCESS_STATUSES:
        return "success"
    if normalized in _WARNING_STATUSES:
        return "warning"
    if normalized in _DANGER_STATUSES:
        return "danger"
    if normalized in _INFO_STATUSES:
        return "info"
    return "neutral"


def status_badge_html(status: str | None, label: str | None = None) -> str:
    """Return HTML markup for a styled status pill with semantic indicator dot."""
    raw_text = label if label is not None else (status or "Unknown")
    display_text = html.escape(raw_text.replace("_", " ").strip() or "Unknown")
    variant = status_variant(status)
    return (
        f'<span class="edu-badge edu-badge-{variant}">'
        f'<span class="edu-badge-dot"></span>{display_text}'
        f"</span>"
    )


def render_badge(status: str | None, label: str | None = None) -> None:
    """Render a status pill into the active Streamlit container."""
    st.markdown(status_badge_html(status, label=label), unsafe_allow_html=True)
