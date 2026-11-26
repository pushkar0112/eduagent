"""ORM model registry.

Models are imported here so that ``Base.metadata`` is fully populated before
``create_all`` / Alembic autogeneration runs. Domain models are added in later
phases (Documents, GenerationRequests, AgentExecutions, ...).
"""

from __future__ import annotations

# Phase 1 has no domain models yet. Imports will be added as tables are built.
__all__: list[str] = []
