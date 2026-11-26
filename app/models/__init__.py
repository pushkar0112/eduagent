"""ORM model registry.

Importing this package registers every model with ``Base.metadata`` so that
``create_all`` and Alembic can see them.
"""

from __future__ import annotations

from app.models.approval import TeacherApproval
from app.models.automation import AutomationExecution, EmailDelivery
from app.models.document import Document, DocumentChunk
from app.models.generation import AgentExecutionRecord, GenerationRequest

__all__ = [
    "Document",
    "DocumentChunk",
    "GenerationRequest",
    "AgentExecutionRecord",
    "TeacherApproval",
    "AutomationExecution",
    "EmailDelivery",
]
