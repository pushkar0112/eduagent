"""Shared Pydantic schemas used across the API."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class ComponentCheck(BaseModel):
    """Health status of a single subsystem."""

    status: Literal["ok", "degraded", "error", "not_configured"]
    detail: str | None = None


class HealthResponse(BaseModel):
    """Response schema for ``GET /api/health``."""

    status: Literal["ok", "degraded"]
    app: str
    version: str
    environment: str
    timestamp: datetime
    checks: dict[str, ComponentCheck]
    config: dict[str, Any] = Field(default_factory=dict)


class ErrorBody(BaseModel):
    type: str
    message: str
    request_id: str | None = None
    details: Any | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody


class TeacherIdentity(BaseModel):
    """Authenticated teacher/approver identity."""

    name: str
    role: Literal["teacher"] = "teacher"
    authenticated_via: str = "api_key"
