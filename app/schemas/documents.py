"""Pydantic schemas for document upload and management."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.models.document import Document


class DocumentResponse(BaseModel):
    id: str
    filename: str
    subject: str | None = None
    chapter: str | None = None
    page_count: int
    chunk_count: int
    file_size_bytes: int
    status: str
    created_at: datetime
    updated_at: datetime


class DocumentUploadResponse(DocumentResponse):
    duplicate: bool = False
    message: str


class DocumentDetailResponse(DocumentResponse):
    empty_pages: list[int] = Field(default_factory=list)
    image_only_pages: list[int] = Field(default_factory=list)
    sections: list[str] = Field(default_factory=list)
    pdf_metadata: dict[str, Any] = Field(default_factory=dict)
    error_message: str | None = None
    processed_at: datetime | None = None


class DocumentListResponse(BaseModel):
    documents: list[DocumentResponse]
    total: int


class DocumentDeleteResponse(BaseModel):
    document_id: str
    deleted: bool
    vectors_deleted: int


def _base_fields(document: Document) -> dict[str, Any]:
    return {
        "id": document.id,
        "filename": document.original_filename,
        "subject": document.subject,
        "chapter": document.chapter,
        "page_count": document.page_count,
        "chunk_count": document.chunk_count,
        "file_size_bytes": document.file_size_bytes,
        "status": document.status,
        "created_at": document.created_at,
        "updated_at": document.updated_at,
    }


def document_response(document: Document) -> DocumentResponse:
    return DocumentResponse(**_base_fields(document))


def document_upload_response(
    document: Document, *, duplicate: bool, message: str
) -> DocumentUploadResponse:
    return DocumentUploadResponse(**_base_fields(document), duplicate=duplicate, message=message)


def document_detail_response(document: Document) -> DocumentDetailResponse:
    metadata = document.metadata_json or {}
    return DocumentDetailResponse(
        **_base_fields(document),
        empty_pages=list(document.empty_pages or []),
        image_only_pages=list(document.image_only_pages or []),
        sections=list(document.sections or []),
        pdf_metadata=dict(metadata.get("pdf_metadata") or {}),
        error_message=document.error_message,
        processed_at=document.processed_at,
    )
