"""Unit tests for FrontendConfig, EduAgentAPIClient, and auth/session helpers."""

from __future__ import annotations

import json
from types import SimpleNamespace

import httpx
import pytest

from frontend.api_client import APIError, EduAgentAPIClient
from frontend.auth import (
    authenticate_teacher,
    get_api_client,
    get_role,
    get_tracked_requests,
    init_session_state,
    is_teacher_authenticated,
    logout_teacher,
    track_request,
)
from frontend.components.status_badges import status_badge_html, status_variant
from frontend.config import get_frontend_config


def test_frontend_config_env_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("API_BASE_URL", "http://api:8000/")
    monkeypatch.setenv("EDUAGENT_REQUEST_TIMEOUT", "45")
    monkeypatch.setenv("EDUAGENT_GENERATION_TIMEOUT", "300")
    cfg = get_frontend_config()
    assert cfg.api_base_url == "http://api:8000"
    assert cfg.request_timeout_seconds == 45.0
    assert cfg.generation_timeout_seconds == 300.0


def test_api_client_headers_and_endpoints() -> None:
    captured: list[tuple[str, str, dict[str, str]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append((request.method, request.url.path, dict(request.headers)))
        if request.url.path == "/api/health":
            return httpx.Response(200, json={"status": "ok", "checks": {}})
        if request.url.path == "/api/auth/me":
            if request.headers.get("x-teacher-api-key") != "valid-key":
                return httpx.Response(
                    401,
                    json={"error": {"type": "http_error", "message": "Invalid teacher key"}},
                )
            return httpx.Response(200, json={"name": "Prof. Ada", "role": "teacher"})
        if request.url.path == "/api/documents/upload":
            return httpx.Response(
                201,
                json={
                    "document_id": "doc-1",
                    "status": "processed",
                    "page_count": 3,
                    "chunk_count": 7,
                },
            )
        if request.url.path == "/api/approvals/req-1/decision":
            payload = json.loads(request.content.decode("utf-8"))
            assert payload["decision"] == "APPROVE"
            return httpx.Response(
                200,
                json={"request_id": "req-1", "decision": "APPROVE", "workflow_status": "completed"},
            )
        return httpx.Response(404, json={"detail": "Not found"})

    transport = httpx.MockTransport(handler)
    client = EduAgentAPIClient(
        "http://testserver", teacher_api_key="valid-key", transport=transport
    )

    assert client.get_health()["status"] == "ok"
    # Public health endpoint must NOT leak teacher key
    assert "x-teacher-api-key" not in captured[-1][2]

    me = client.verify_teacher_auth()
    assert me["name"] == "Prof. Ada"
    assert captured[-1][2]["x-teacher-api-key"] == "valid-key"

    uploaded = client.upload_document(
        filename="chapter1.pdf",
        file_bytes=b"%PDF-1.4\n...",
        subject="OS",
        chapter="Paging",
    )
    assert uploaded["document_id"] == "doc-1"

    decision = client.submit_approval_decision(
        approval_id="req-1",
        decision="APPROVE",
        comments="Looks good",
    )
    assert decision["workflow_status"] == "completed"

    bad_client = EduAgentAPIClient(
        "http://testserver", teacher_api_key="wrong", transport=transport
    )
    with pytest.raises(APIError) as exc_info:
        bad_client.verify_teacher_auth()
    assert exc_info.value.status_code == 401
    assert "Invalid teacher key" in exc_info.value.message


def test_api_client_network_timeout_and_error_handling() -> None:
    def failing_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("Timed out waiting for response", request=request)

    client = EduAgentAPIClient("http://testserver", transport=httpx.MockTransport(failing_handler))
    with pytest.raises(APIError) as exc_info:
        client.get_health()
    assert exc_info.value.error_type == "timeout_error"
    assert exc_info.value.status_code is None


def test_auth_session_boundary_and_tracking(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_st = SimpleNamespace(session_state={})
    monkeypatch.setattr("frontend.auth.st", fake_st)
    init_session_state()

    assert get_role() == "Student"
    assert not is_teacher_authenticated()

    # Empty key rejected cleanly
    ok, _ = authenticate_teacher("   ")
    assert not ok

    class FakeClient:
        def __init__(self, *args, **kwargs):
            self._key = kwargs.get("teacher_api_key")
            self.has_teacher_key = bool(self._key)

        def verify_teacher_auth(self):
            if self._key != "secret-teacher":
                raise APIError("Unauthorized", status_code=401)
            return {"name": "Prof. Test", "role": "teacher"}

    monkeypatch.setattr("frontend.auth.EduAgentAPIClient", FakeClient)

    ok_bad, msg_bad = authenticate_teacher("bad")
    assert not ok_bad
    assert "Unauthorized" in msg_bad

    fake_st.session_state["user_role"] = "Teacher"
    ok_good, _ = authenticate_teacher("secret-teacher")
    assert ok_good
    assert is_teacher_authenticated()

    # Student mode client must not carry teacher key
    fake_st.session_state["user_role"] = "Student"
    student_client = get_api_client(allow_teacher_auth=True)
    assert not student_client.has_teacher_key

    # Explicit logout clears credentials
    fake_st.session_state["user_role"] = "Teacher"
    logout_teacher()
    assert not is_teacher_authenticated()

    # Track requests deduplicates by request_id
    track_request("req-123", chapter_topic="Paging", status="waiting_for_approval")
    track_request("req-123", chapter_topic="Paging", status="completed")
    tracked = get_tracked_requests()
    assert len(tracked) == 1
    assert tracked[0]["status"] == "completed"


def test_status_badge_formatting_and_html_escaping() -> None:
    assert status_variant("APPROVED") == "success"
    assert status_variant("waiting_for_approval") == "warning"
    assert status_variant("REJECTED") == "danger"
    badge = status_badge_html("unknown", label="<script>alert(1)</script>")
    assert "<script>" not in badge
    assert "&lt;script&gt;" in badge
