"""Session authentication, role state, and request-tracking helpers."""

from __future__ import annotations

from typing import Literal

import streamlit as st

from frontend.api_client import APIError, EduAgentAPIClient

UserRole = Literal["Teacher", "Student"]


def init_session_state() -> None:
    """Initialize required Streamlit session state keys safely."""
    defaults: dict[str, object] = {
        "user_role": "Teacher",
        "teacher_authenticated": False,
        "teacher_name": None,
        "teacher_api_key": None,
        "tracked_requests": [],
        "active_request_id": "",
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def get_role() -> UserRole:
    init_session_state()
    role = st.session_state.get("user_role", "Teacher")
    return "Student" if role == "Student" else "Teacher"


def is_teacher_authenticated() -> bool:
    init_session_state()
    return (
        get_role() == "Teacher"
        and bool(st.session_state.get("teacher_authenticated"))
        and bool(st.session_state.get("teacher_api_key"))
    )


def get_teacher_name() -> str | None:
    if not is_teacher_authenticated():
        return None
    name = st.session_state.get("teacher_name")
    return str(name) if name else None


def get_api_client(*, allow_teacher_auth: bool = True) -> EduAgentAPIClient:
    """Return an API client respecting the active role boundary.

    Teacher credentials are NEVER attached when operating in Student role.
    """
    init_session_state()
    key = None
    if allow_teacher_auth and is_teacher_authenticated():
        key = str(st.session_state.get("teacher_api_key"))
    return EduAgentAPIClient(teacher_api_key=key)


def authenticate_teacher(api_key: str) -> tuple[bool, str]:
    """Validate teacher API key against GET /api/auth/me."""
    clean_key = (api_key or "").strip()
    if not clean_key:
        return False, "Please enter a Teacher API Key."

    client = EduAgentAPIClient(teacher_api_key=clean_key)
    try:
        identity = client.verify_teacher_auth()
        st.session_state["teacher_authenticated"] = True
        st.session_state["teacher_api_key"] = clean_key
        st.session_state["teacher_name"] = identity.get("name", "Course Instructor")
        return True, f"Signed in as {st.session_state['teacher_name']}."
    except APIError as exc:
        st.session_state["teacher_authenticated"] = False
        st.session_state["teacher_api_key"] = None
        st.session_state["teacher_name"] = None
        return False, exc.message


def logout_teacher() -> None:
    """Clear teacher credentials from session state."""
    st.session_state["teacher_authenticated"] = False
    st.session_state["teacher_api_key"] = None
    st.session_state["teacher_name"] = None


def track_request(
    request_id: str,
    *,
    chapter_topic: str = "",
    status: str = "",
    document_id: str = "",
) -> None:
    """Remember a generation request ID in session state for easy cross-page navigation."""
    init_session_state()
    if not request_id:
        return
    tracked: list[dict[str, str]] = list(st.session_state.get("tracked_requests", []))
    tracked = [item for item in tracked if item.get("request_id") != request_id]
    tracked.insert(
        0,
        {
            "request_id": request_id,
            "chapter_topic": chapter_topic or request_id[:8],
            "status": status,
            "document_id": document_id,
        },
    )
    st.session_state["tracked_requests"] = tracked[:25]
    st.session_state["active_request_id"] = request_id


def get_tracked_requests() -> list[dict[str, str]]:
    init_session_state()
    return list(st.session_state.get("tracked_requests", []))
