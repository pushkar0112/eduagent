"""Configuration and settings validation tests."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from app.config import PROJECT_ROOT, Settings


def test_defaults_are_sane() -> None:
    settings = Settings(_env_file=None)
    assert settings.gemini_model == "gemini-2.5-flash"
    assert settings.gemini_embedding_model == "gemini-embedding-001"
    assert settings.chunk_overlap < settings.chunk_size
    assert settings.a2a_specialist_url.startswith("http")


def test_overlap_must_be_smaller_than_chunk_size() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, chunk_size=100, chunk_overlap=100)


def test_negative_revision_attempts_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, max_revision_attempts=-1)


def test_cors_origins_accept_comma_separated(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ORIGINS", "http://a.test,http://b.test")
    settings = Settings(_env_file=None)
    assert settings.cors_origins == ["http://a.test", "http://b.test"]


def test_cors_origins_accept_json(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ORIGINS", json.dumps(["http://c.test"]))
    settings = Settings(_env_file=None)
    assert settings.cors_origins == ["http://c.test"]


def test_public_summary_never_leaks_secrets() -> None:
    settings = Settings(
        _env_file=None,
        google_api_key="super-secret-gemini-key",
        smtp_password="super-secret-smtp-password",
        teacher_api_key="super-secret-teacher-key",
    )
    serialized = json.dumps(settings.public_summary())
    assert "super-secret" not in serialized
    assert settings.public_summary()["gemini_configured"] is True


def test_ensure_directories_creates_evidence_tree(tmp_path) -> None:  # type: ignore[no-untyped-def]
    settings = Settings(
        _env_file=None,
        log_dir=tmp_path / "logs",
        upload_dir=tmp_path / "uploads",
        chroma_persist_dir=tmp_path / "chroma",
        evidence_dir=tmp_path / "evidence",
        checkpoint_db_path=tmp_path / "cp" / "checkpoints.sqlite",
    )
    settings.ensure_directories()
    for name in (
        "rag_citations",
        "a2a_exchange",
        "conflict_resolution",
        "human_approval",
        "email_receipt",
    ):
        assert (tmp_path / "evidence" / name).is_dir()
    assert (tmp_path / "cp").is_dir()


def test_env_example_is_loadable() -> None:
    """A fresh `cp .env.example .env` must not crash the application."""
    settings = Settings(_env_file=PROJECT_ROOT / ".env.example")
    assert settings.app_name == "EduAgent"
    assert settings.cors_origins
    assert settings.smtp_from_email is None
    assert settings.email_test_inbox is None
    assert settings.google_api_key is None


def test_blank_optional_values_become_none() -> None:
    settings = Settings(
        _env_file=None,
        smtp_username="",
        smtp_password="",
        smtp_from_email="",
        email_test_inbox="",
        imap_username="",
        imap_password="",
        n8n_webhook_url="",
        n8n_shared_secret="",
    )
    assert settings.smtp_username is None
    assert settings.smtp_password is None
    assert settings.smtp_from_email is None
    assert settings.email_test_inbox is None
    assert settings.imap_password is None
    assert settings.n8n_shared_secret is None
    assert settings.n8n_configured is False


def test_empty_teacher_key_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, teacher_api_key="")


def test_production_rejects_default_teacher_key() -> None:
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            app_env="production",
            teacher_api_key="dev-teacher-key-change-me",
        )


def test_log_level_is_normalised_and_validated() -> None:
    assert Settings(_env_file=None, log_level="debug").log_level == "DEBUG"
    with pytest.raises(ValidationError):
        Settings(_env_file=None, log_level="LOUD")
