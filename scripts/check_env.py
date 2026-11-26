"""Print a non-secret configuration summary and validate runtime directories.

Run with::

    .venv/bin/python scripts/check_env.py
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.config import get_settings  # noqa: E402
from app.logging_config import configure_logging, get_logger  # noqa: E402

REQUIRED_FOR_LIVE = {
    "gemini": "GOOGLE_API_KEY",
    "email": "SMTP_USERNAME / SMTP_PASSWORD / SMTP_FROM_EMAIL",
    "inbox_verification": "IMAP_USERNAME / IMAP_PASSWORD",
}


def main() -> int:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_dir)
    logger = get_logger("check_env")

    settings.ensure_directories()
    logger.info("Configuration summary: %s", settings.public_summary())

    missing: list[str] = []
    if not settings.gemini_configured:
        missing.append(REQUIRED_FOR_LIVE["gemini"])
    if not settings.smtp_configured:
        missing.append(REQUIRED_FOR_LIVE["email"])
    if not settings.imap_configured:
        missing.append(REQUIRED_FOR_LIVE["inbox_verification"])

    if missing:
        logger.warning(
            "Phase 1 is fully functional without credentials. Live RAG/email phases still need: %s",
            ", ".join(missing),
        )
    else:
        logger.info("All live-integration credentials are configured.")

    logger.info("Runtime directories are present under %s", settings.evidence_dir.parent)
    return 0


if __name__ == "__main__":
    sys.exit(main())
