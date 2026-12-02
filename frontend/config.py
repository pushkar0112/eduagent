"""Frontend configuration loaded from environment variables (no hardcoded secrets)."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class FrontendConfig:
    """Typed runtime settings for the EduAgent Streamlit frontend."""

    api_base_url: str
    request_timeout_seconds: float
    generation_timeout_seconds: float
    app_title: str = "EduAgent"
    app_subtitle: str = "Multi-Agent Study Material & Quiz Platform"


def get_frontend_config() -> FrontendConfig:
    """Build configuration from environment variables with safe local defaults."""
    base_url = os.environ.get("API_BASE_URL", "http://localhost:8000").strip().rstrip("/")
    if not base_url:
        base_url = "http://localhost:8000"

    def _parse_float(env_key: str, default: float) -> float:
        raw = os.environ.get(env_key, "").strip()
        if not raw:
            return default
        try:
            val = float(raw)
            return val if val > 0 else default
        except ValueError:
            return default

    return FrontendConfig(
        api_base_url=base_url,
        request_timeout_seconds=_parse_float("EDUAGENT_REQUEST_TIMEOUT", 60.0),
        generation_timeout_seconds=_parse_float("EDUAGENT_GENERATION_TIMEOUT", 600.0),
    )
