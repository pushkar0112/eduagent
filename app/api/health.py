"""Health and identity endpoints."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import text

from app.api.deps import require_teacher
from app.config import get_settings
from app.db.session import get_engine
from app.logging_config import get_logger
from app.schemas.common import ComponentCheck, HealthResponse, TeacherIdentity
from app.version import __version__

logger = get_logger(__name__)
router = APIRouter(tags=["system"])


def _check_database() -> ComponentCheck:
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
        return ComponentCheck(status="ok", detail="SQLite connection established")
    except Exception as exc:  # pragma: no cover - defensive
        logger.exception("Database health check failed")
        return ComponentCheck(status="error", detail=str(exc))


def _check_storage() -> ComponentCheck:
    settings = get_settings()
    try:
        settings.upload_dir.mkdir(parents=True, exist_ok=True)
        probe = settings.upload_dir / ".healthcheck"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return ComponentCheck(
            status="ok", detail=f"Writable upload directory: {settings.upload_dir}"
        )
    except Exception as exc:  # pragma: no cover - defensive
        logger.exception("Storage health check failed")
        return ComponentCheck(status="error", detail=str(exc))


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Liveness/readiness probe with non-secret subsystem status."""
    settings = get_settings()
    checks: dict[str, ComponentCheck] = {
        "database": _check_database(),
        "storage": _check_storage(),
        "gemini": ComponentCheck(
            status="ok" if settings.gemini_configured else "not_configured",
            detail=(
                f"model={settings.gemini_model}"
                if settings.gemini_configured
                else "Set GOOGLE_API_KEY to enable generation"
            ),
        ),
        "email": ComponentCheck(
            status="ok" if settings.smtp_configured else "not_configured",
            detail=(
                "SMTP credentials present"
                if settings.smtp_configured
                else "Set SMTP_USERNAME / SMTP_PASSWORD / SMTP_FROM_EMAIL"
            ),
        ),
        "a2a_specialist": ComponentCheck(
            status="ok",
            detail=f"Configured at {settings.a2a_specialist_url}",
        ),
    }
    degraded = any(check.status == "error" for check in checks.values())
    return HealthResponse(
        status="degraded" if degraded else "ok",
        app=settings.app_name,
        version=__version__,
        environment=settings.app_env,
        timestamp=datetime.now(UTC),
        checks=checks,
        config=settings.public_summary(),
    )


@router.get("/auth/me", response_model=TeacherIdentity)
def whoami(
    identity: Annotated[TeacherIdentity, Depends(require_teacher)],
) -> TeacherIdentity:
    """Return the authenticated teacher identity (auth smoke test)."""
    return identity
