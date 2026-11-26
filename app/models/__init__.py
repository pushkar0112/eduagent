"""ORM model registry.

Importing this package registers every model with ``Base.metadata`` so that
``create_all`` and Alembic can see them.
"""

from __future__ import annotations

from app.models.document import Document, DocumentChunk

__all__ = ["Document", "DocumentChunk"]
