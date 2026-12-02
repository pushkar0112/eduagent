"""End-to-end integration tests between EduAgentAPIClient and a real isolated FastAPI app."""

from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient

from app.db.session import init_db
from app.main import create_app
from frontend.api_client import APIError, EduAgentAPIClient
from tests.conftest import TEST_TEACHER_KEY


class _TestClientTransport(httpx.BaseTransport):
    """Bridge synchronous httpx.Client calls cleanly to FastAPI TestClient."""

    def __init__(self, app) -> None:
        self._client = TestClient(app)

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        resp = self._client.request(
            method=request.method,
            url=str(request.url.raw_path.decode("ascii")),
            headers=dict(request.headers),
            content=request.content,
        )
        return httpx.Response(
            status_code=resp.status_code,
            headers=resp.headers,
            content=resp.content,
            request=request,
        )


@pytest.fixture
def isolated_api_client(test_settings) -> tuple[EduAgentAPIClient, EduAgentAPIClient]:
    init_db()
    app = create_app()
    transport = _TestClientTransport(app)
    public_client = EduAgentAPIClient("http://testserver", transport=transport)
    teacher_client = EduAgentAPIClient(
        "http://testserver",
        teacher_api_key=TEST_TEACHER_KEY,
        transport=transport,
    )
    return public_client, teacher_client


def test_frontend_api_client_against_real_fastapi_routes(
    isolated_api_client: tuple[EduAgentAPIClient, EduAgentAPIClient],
) -> None:
    public_client, teacher_client = isolated_api_client

    health = public_client.get_health()
    assert "status" in health
    assert "checks" in health

    # Public client cannot call teacher-protected routes
    with pytest.raises(APIError) as exc_info:
        public_client.list_documents()
    assert exc_info.value.status_code == 401

    # Teacher client passes /api/auth/me and protected routes
    identity = teacher_client.verify_teacher_auth()
    assert identity["role"] == "teacher"

    docs = teacher_client.list_documents()
    assert docs["total"] == 0
    assert docs["documents"] == []

    approvals = teacher_client.list_pending_approvals()
    assert approvals == []

    # Non-existent workflow returns clean 404 APIError
    with pytest.raises(APIError) as not_found_exc:
        public_client.get_workflow_state("nonexistent-request-id")
    assert not_found_exc.value.status_code == 404
