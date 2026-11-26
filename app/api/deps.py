"""Shared FastAPI dependencies (authentication / authorization)."""

from __future__ import annotations

import secrets

from fastapi import Header, HTTPException, Request, status

from app.config import get_settings
from app.db.session import get_db
from app.logging_config import get_logger
from app.schemas.common import TeacherIdentity

logger = get_logger(__name__)


def _extract_api_key(x_teacher_api_key: str | None, authorization: str | None) -> str | None:
    if x_teacher_api_key:
        return x_teacher_api_key.strip()
    if authorization:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() == "bearer" and token:
            return token.strip()
    return None


def require_teacher(
    request: Request,
    x_teacher_api_key: str | None = Header(default=None, alias="X-Teacher-API-Key"),
    authorization: str | None = Header(default=None),
) -> TeacherIdentity:
    """Authorize a teacher-role caller.

    Approval/rejection endpoints must depend on this. Arbitrary users cannot
    approve materials: a valid shared teacher API key is required.
    """
    settings = get_settings()
    supplied = _extract_api_key(x_teacher_api_key, authorization)
    expected = settings.teacher_api_key.get_secret_value()

    if not supplied or not secrets.compare_digest(supplied, expected):
        client = request.client.host if request.client else "unknown"
        logger.warning("Rejected teacher authentication attempt from %s", client)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing teacher credentials.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return TeacherIdentity(name=settings.teacher_display_name)


__all__ = ["require_teacher", "require_n8n_secret", "get_db"]


def require_n8n_secret(
    x_n8n_secret: str | None = Header(default=None, alias="X-N8N-Secret"),
) -> None:
    """Validate the shared secret used by the n8n automation workflow."""
    settings = get_settings()
    if settings.n8n_shared_secret is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="n8n integration is not configured on this server.",
        )
    expected = settings.n8n_shared_secret.get_secret_value()
    if not x_n8n_secret or not secrets.compare_digest(x_n8n_secret, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid n8n shared secret.",
        )
