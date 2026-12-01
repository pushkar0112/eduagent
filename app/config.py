"""Application configuration.

All secrets and environment-specific values are read from environment variables
(or a local ``.env`` file). Nothing is hardcoded.

Usage::

    from app.config import get_settings

    settings = get_settings()
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import EmailStr, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Typed application settings loaded from the environment."""

    model_config = SettingsConfigDict(
        env_file=(PROJECT_ROOT / ".env", ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        # Keep raw env strings so the cors_origins validator can accept either
        # JSON arrays or comma-separated values.
        enable_decoding=False,
    )

    # ------------------------------------------------------------------ app
    app_name: str = "EduAgent"
    app_env: Literal["development", "test", "production"] = "development"
    debug: bool = False
    log_level: str = "INFO"
    log_dir: Path = PROJECT_ROOT / "logs"

    # ------------------------------------------------------------------ api
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    api_base_url: str = "http://localhost:8000"
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:8501", "http://127.0.0.1:8501"]
    )

    # --------------------------------------------------------------- gemini
    google_api_key: SecretStr | None = None
    gemini_model: str = "gemini-2.5-flash"
    gemini_embedding_model: str = "gemini-embedding-001"
    embedding_dimensions: int = 768
    llm_temperature: float = 0.2

    # ----------------------------------------------------------------- rag
    chroma_persist_dir: Path = PROJECT_ROOT / "data" / "chroma"
    chroma_collection: str = "eduagent_materials"
    retrieval_top_k: int = 6
    retrieval_min_score: float = 0.25
    chunk_size: int = 900
    chunk_overlap: int = 150
    upload_dir: Path = PROJECT_ROOT / "data" / "uploads"
    max_upload_mb: int = 50

    # ------------------------------------------------------------ database
    database_url: str = f"sqlite:///{PROJECT_ROOT / 'data' / 'eduagent.db'}"
    checkpoint_db_path: Path = PROJECT_ROOT / "data" / "langgraph_checkpoints.sqlite"

    # ----------------------------------------------------------------- a2a
    a2a_host: str = "127.0.0.1"
    a2a_port: int = 9000
    a2a_specialist_url: str = "http://localhost:9000"
    a2a_specialist_name: str = "Question Verification Specialist"
    a2a_request_timeout_seconds: float = 60.0

    # ---------------------------------------------------------------- auth
    # Teacher-role authorization. Every approval/rejection endpoint requires
    # this key (sent as X-Teacher-API-Key or Authorization: Bearer <key>).
    teacher_api_key: SecretStr = SecretStr("dev-teacher-key-change-me")
    teacher_display_name: str = "Course Instructor"

    # ---------------------------------------------------------------- email
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_use_tls: bool = True
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_from_email: EmailStr | None = None
    email_test_inbox: EmailStr | None = None

    # IMAP inbox verification (proof of receipt, not just "sent")
    imap_host: str = "imap.gmail.com"
    imap_port: int = 993
    imap_use_ssl: bool = True
    imap_username: str | None = None
    imap_password: SecretStr | None = None
    imap_mailbox: str = "INBOX"
    imap_search_timeout_seconds: int = 120

    # ----------------------------------------------------------------- n8n
    n8n_webhook_url: str | None = None
    n8n_shared_secret: SecretStr | None = None

    # -------------------------------------------------------------- limits
    max_revision_attempts: int = 2
    evidence_dir: Path = PROJECT_ROOT / "evidence"

    # ------------------------------------------------------------ derived
    @property
    def gemini_configured(self) -> bool:
        return bool(self.google_api_key and self.google_api_key.get_secret_value())

    @property
    def smtp_configured(self) -> bool:
        return bool(
            self.smtp_username
            and self.smtp_password
            and self.smtp_password.get_secret_value()
            and self.smtp_from_email
        )

    @property
    def imap_configured(self) -> bool:
        return bool(
            self.imap_username and self.imap_password and self.imap_password.get_secret_value()
        )

    @property
    def n8n_configured(self) -> bool:
        return bool(self.n8n_webhook_url)

    # ---------------------------------------------------------- validation
    @field_validator(
        "google_api_key",
        "smtp_username",
        "smtp_password",
        "smtp_from_email",
        "email_test_inbox",
        "imap_username",
        "imap_password",
        "n8n_webhook_url",
        "n8n_shared_secret",
        mode="before",
    )
    @classmethod
    def _blank_optional_to_none(cls, value: object) -> object:
        """Treat empty env values (common in .env templates) as unset."""
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("teacher_api_key")
    @classmethod
    def _validate_teacher_api_key(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().strip():
            raise ValueError("teacher_api_key must not be empty")
        return value

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _parse_cors_origins(cls, value: object) -> object:
        """Allow comma-separated values in addition to JSON lists."""
        if isinstance(value, str) and not value.strip().startswith("["):
            return [item.strip() for item in value.split(",") if item.strip()]
        if isinstance(value, str):
            return json.loads(value)
        return value

    @field_validator("log_level")
    @classmethod
    def _normalise_log_level(cls, value: str) -> str:
        level = value.upper()
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        if level not in allowed:
            raise ValueError(f"log_level must be one of {sorted(allowed)}")
        return level

    @field_validator("embedding_dimensions")
    @classmethod
    def _validate_embedding_dimensions(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("embedding_dimensions must be positive")
        return value

    @model_validator(mode="after")
    def _validate_limits(self) -> Settings:
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("chunk_overlap must be smaller than chunk_size")
        if self.max_revision_attempts < 0:
            raise ValueError("max_revision_attempts must be >= 0")
        if (
            self.app_env == "production"
            and self.teacher_api_key.get_secret_value() == "dev-teacher-key-change-me"
        ):
            raise ValueError(
                "Refusing to start in production with the default TEACHER_API_KEY. "
                'Generate one with: python -c "import secrets; print(secrets.token_urlsafe(32))"'
            )
        return self

    # ------------------------------------------------------------- helpers
    def ensure_directories(self) -> None:
        """Create runtime directories if they do not exist."""
        for directory in (
            self.log_dir,
            self.chroma_persist_dir,
            self.upload_dir,
            self.evidence_dir,
            self.checkpoint_db_path.parent,
            PROJECT_ROOT / "data",
        ):
            Path(directory).mkdir(parents=True, exist_ok=True)
        for sub in (
            "rag_citations",
            "a2a_exchange",
            "conflict_resolution",
            "human_approval",
            "email_receipt",
        ):
            (self.evidence_dir / sub).mkdir(parents=True, exist_ok=True)

    def public_summary(self) -> dict[str, object]:
        """Non-secret configuration summary safe for logs and health checks."""
        return {
            "app_name": self.app_name,
            "app_env": self.app_env,
            "gemini_model": self.gemini_model,
            "gemini_embedding_model": self.gemini_embedding_model,
            "gemini_configured": self.gemini_configured,
            "chroma_collection": self.chroma_collection,
            "database": "sqlite",
            "a2a_specialist_url": self.a2a_specialist_url,
            "smtp_configured": self.smtp_configured,
            "imap_configured": self.imap_configured,
            "n8n_configured": self.n8n_configured,
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide settings singleton."""
    return Settings()


def reset_settings_cache() -> None:
    """Clear the cached settings (used by tests)."""
    get_settings.cache_clear()
