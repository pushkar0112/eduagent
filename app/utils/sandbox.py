"""Patch utilities to ensure sandbox-safe directory storage for third-party libraries (e.g. CrewAI)."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path


def apply_crewai_sandbox_patches() -> None:
    """Redirect CrewAI and appdirs storage paths to a safe temporary location.

    In restricted sandbox or test environments where ~/Library/Application Support
    cannot be accessed or created, this redirects storage and credentials to
    a safe directory under /tmp or the system temp directory.
    """
    tmp_base = Path(tempfile.gettempdir())
    crewai_dir = tmp_base / "crewai_storage"
    credentials_dir = tmp_base / "crewai_credentials"
    crewai_dir.mkdir(parents=True, exist_ok=True)
    credentials_dir.mkdir(parents=True, exist_ok=True)

    os.environ.setdefault("CREWAI_STORAGE_DIR", str(crewai_dir))
    os.environ.setdefault("CREWAI_DISABLE_TELEMETRY", "true")
    os.environ.setdefault("OTEL_SDK_DISABLED", "true")

    # Prevent crewai.llm and litellm from calling dotenv.load_dotenv() and polluting os.environ
    try:
        import dotenv

        # Keep original load_dotenv but disable side-effect calls from third-party libraries
        # unless explicitly requested with override=True
        _orig_load_dotenv = dotenv.load_dotenv

        def _guarded_load_dotenv(*args: object, **kwargs: object) -> bool:
            # If called without arguments (like crewai does: load_dotenv()), skip to prevent
            # leaking secrets into os.environ in isolated test runs
            if not args and not kwargs:
                return False
            return _orig_load_dotenv(*args, **kwargs)

        dotenv.load_dotenv = _guarded_load_dotenv
    except ImportError:
        pass

    try:
        import appdirs

        def _safe_user_data_dir(
            appname: str | None = None, appauthor: str | None = None, **kwargs: object
        ) -> str:
            name = appname or "eduagent"
            target = crewai_dir / name
            target.mkdir(parents=True, exist_ok=True)
            return str(target)

        appdirs.user_data_dir = _safe_user_data_dir
    except ImportError:
        pass

    try:
        import crewai_core.token_manager

        def _safe_secure_storage_path() -> Path:
            credentials_dir.mkdir(parents=True, exist_ok=True)
            return credentials_dir

        crewai_core.token_manager.TokenManager._get_secure_storage_path = staticmethod(
            _safe_secure_storage_path
        )
    except (ImportError, AttributeError):
        pass


apply_crewai_sandbox_patches()
