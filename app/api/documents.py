"""Document upload, listing, inspection, and deletion endpoints."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status

from app.api.deps import require_teacher
from app.config import get_settings
from app.logging_config import get_logger
from app.rag.dependencies import RAGServiceDep
from app.rag.errors import (
    FileTooLargeError,
    InvalidPDFError,
    RAGError,
    UnsupportedFileTypeError,
)
from app.schemas.documents import (
    DocumentDeleteResponse,
    DocumentDetailResponse,
    DocumentListResponse,
    DocumentUploadResponse,
    document_detail_response,
    document_response,
    document_upload_response,
)

logger = get_logger(__name__)

router = APIRouter(
    prefix="/documents",
    tags=["documents"],
    dependencies=[Depends(require_teacher)],
)


def _save_upload(file: UploadFile) -> Path:
    """Stream an upload to disk with an enforced size limit."""
    settings = get_settings()
    filename = file.filename or ""
    if Path(filename).suffix.lower() != ".pdf":
        raise UnsupportedFileTypeError("Only PDF files are supported.")

    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    temp_path = settings.upload_dir / f"upload-{uuid.uuid4().hex}.pdf"
    size = 0
    try:
        with temp_path.open("wb") as output:
            while block := file.file.read(1024 * 1024):
                size += len(block)
                if size > settings.max_upload_mb * 1024 * 1024:
                    raise FileTooLargeError(
                        f"PDF exceeds the {settings.max_upload_mb} MB upload limit."
                    )
                output.write(block)
        if size == 0:
            raise InvalidPDFError("Uploaded PDF is empty.")
        return temp_path
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise


@router.post(
    "/upload",
    response_model=DocumentUploadResponse,
    status_code=status.HTTP_201_CREATED,
)
def upload_document(
    response: Response,
    file: Annotated[UploadFile, File(...)],
    service: RAGServiceDep,
    subject: Annotated[str | None, Form(max_length=120)] = None,
    chapter: Annotated[str | None, Form(max_length=255)] = None,
) -> DocumentUploadResponse:
    """Upload and index a course PDF. Duplicate content is detected by SHA-256."""
    temp_path: Path | None = None
    try:
        temp_path = _save_upload(file)
        outcome = service.ingest_pdf(
            temp_path,
            original_filename=file.filename or "upload.pdf",
            content_type=file.content_type,
            subject=subject.strip() if subject else None,
            chapter=chapter.strip() if chapter else None,
        )
        document = service.get_document(outcome.document_id)
        if outcome.duplicate:
            response.status_code = status.HTTP_200_OK
        return document_upload_response(
            document, duplicate=outcome.duplicate, message=outcome.message
        )
    except RAGError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


@router.get("", response_model=DocumentListResponse)
def list_documents(service: RAGServiceDep, limit: int = 100) -> DocumentListResponse:
    documents = service.list_documents(limit=max(1, min(limit, 500)))
    return DocumentListResponse(
        documents=[document_response(document) for document in documents],
        total=len(documents),
    )


@router.get("/{document_id}", response_model=DocumentDetailResponse)
def get_document(document_id: str, service: RAGServiceDep) -> DocumentDetailResponse:
    try:
        document = service.get_document(document_id)
    except RAGError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return document_detail_response(document)


@router.delete("/{document_id}", response_model=DocumentDeleteResponse)
def delete_document(document_id: str, service: RAGServiceDep) -> DocumentDeleteResponse:
    try:
        result = service.delete_document(document_id)
    except RAGError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return DocumentDeleteResponse(**result)
