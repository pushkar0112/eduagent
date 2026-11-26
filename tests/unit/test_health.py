"""Phase 1 smoke tests: health, request context, and teacher authorization."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.version import __version__
from tests.conftest import TEST_TEACHER_KEY


def test_root_returns_metadata(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "EduAgent"
    assert body["version"] == __version__
    assert body["health"] == "/api/health"


def test_health_reports_ok(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()

    assert body["status"] == "ok"
    assert body["app"] == "EduAgent"
    assert body["version"] == __version__
    assert body["environment"] == "test"
    assert body["checks"]["database"]["status"] == "ok"
    assert body["checks"]["storage"]["status"] == "ok"
    assert body["checks"]["gemini"]["status"] == "not_configured"
    assert body["checks"]["email"]["status"] == "not_configured"
    assert body["config"]["gemini_configured"] is False


def test_health_echoes_request_id(client: TestClient) -> None:
    response = client.get("/api/health", headers={"X-Request-ID": "req-test-001"})
    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "req-test-001"
    assert "X-Process-Time-Ms" in response.headers


def test_health_generates_request_id(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.headers["X-Request-ID"]


def test_auth_requires_key(client: TestClient) -> None:
    response = client.get("/api/auth/me")
    assert response.status_code == 401
    assert response.json()["error"]["type"] == "http_error"


def test_auth_rejects_wrong_key(client: TestClient) -> None:
    response = client.get("/api/auth/me", headers={"X-Teacher-API-Key": "wrong"})
    assert response.status_code == 401


def test_auth_accepts_teacher_key(client: TestClient) -> None:
    response = client.get("/api/auth/me", headers={"X-Teacher-API-Key": TEST_TEACHER_KEY})
    assert response.status_code == 200
    body = response.json()
    assert body["role"] == "teacher"
    assert body["authenticated_via"] == "api_key"


def test_auth_accepts_bearer_token(client: TestClient) -> None:
    response = client.get("/api/auth/me", headers={"Authorization": f"Bearer {TEST_TEACHER_KEY}"})
    assert response.status_code == 200
    assert response.json()["role"] == "teacher"


def test_unknown_route_returns_structured_404(client: TestClient) -> None:
    response = client.get("/api/does-not-exist")
    assert response.status_code == 404
    assert response.json()["error"]["message"] == "Not Found"
