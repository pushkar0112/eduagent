"""Persistent SQLite Checkpointer configuration for LangGraph."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver

from app.config import Settings, get_settings


class WorkflowCheckpointer:
    """Manages the lifecycle of the LangGraph SqliteSaver checkpointer."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        settings = get_settings()
        self.db_path = Path(db_path or settings.checkpoint_db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._connection: sqlite3.Connection | None = None
        self._saver: SqliteSaver | None = None

    def get_saver(self) -> SqliteSaver:
        """Return or create a thread-safe SqliteSaver instance."""
        if self._saver is None:
            self._connection = sqlite3.connect(str(self.db_path), check_same_thread=False)
            self._saver = SqliteSaver(self._connection)
            self._saver.setup()
        return self._saver

    def close(self) -> None:
        """Close the underlying SQLite connection."""
        if self._connection is not None:
            self._connection.close()
            self._connection = None
            self._saver = None


def get_checkpointer(settings: Settings | None = None) -> SqliteSaver:
    """Helper returning an initialized SqliteSaver instance."""
    cfg = settings or get_settings()
    checkpointer = WorkflowCheckpointer(cfg.checkpoint_db_path)
    return checkpointer.get_saver()
