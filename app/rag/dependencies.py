"""FastAPI dependency providing a request-scoped RAG service."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.rag.service import RAGService


def get_rag_service(
    session: Annotated[Session, Depends(get_db)],
) -> RAGService:
    return RAGService(session)


RAGServiceDep = Annotated[RAGService, Depends(get_rag_service)]
