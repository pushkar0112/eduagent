"""Shared pytest fixtures.

Tests run against isolated temporary directories and a throwaway SQLite
database. No real credentials, uploads, or evidence files are touched.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app.utils.sandbox  # noqa: F401 - apply sandbox patches before any other imports
from app.config import get_settings, reset_settings_cache
from app.db.session import reset_database_state

TEST_TEACHER_KEY = "test-teacher-key-123"


@pytest.fixture()
def test_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setenv("LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("CHROMA_PERSIST_DIR", str(tmp_path / "chroma"))
    monkeypatch.setenv("EVIDENCE_DIR", str(tmp_path / "evidence"))
    monkeypatch.setenv("CHECKPOINT_DB_PATH", str(tmp_path / "checkpoints.sqlite"))
    monkeypatch.setenv("TEACHER_API_KEY", TEST_TEACHER_KEY)
    monkeypatch.setenv("GOOGLE_API_KEY", "")
    monkeypatch.setenv("SMTP_USERNAME", "teacher@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "")
    monkeypatch.setenv("SMTP_FROM_EMAIL", "teacher@example.com")
    monkeypatch.setenv("IMAP_USERNAME", "")
    monkeypatch.setenv("IMAP_PASSWORD", "")
    monkeypatch.setenv("N8N_WEBHOOK_URL", "")

    reset_settings_cache()
    reset_database_state()
    settings = get_settings()
    settings.ensure_directories()
    yield settings
    reset_settings_cache()
    reset_database_state()


@pytest.fixture()
def client(test_settings) -> Iterator[TestClient]:  # type: ignore[no-untyped-def]
    from app.main import create_app

    application = create_app()
    with TestClient(application) as test_client:
        yield test_client
