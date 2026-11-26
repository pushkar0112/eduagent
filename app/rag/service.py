"""Unified RAG service used by the API and, later, by CrewAI agents."""

from __future__ import annotations

import shutil
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.base import new_uuid
from app.logging_config import get_logger
from app.models.document import Document, DocumentChunk
from app.rag.chunking import chunk_document
from app.rag.embeddings import EmbeddingProvider, GeminiEmbeddingProvider
from app.rag.errors import (
    DocumentNotFoundError,
    IngestionError,
    RAGError,
    RetrievalError,
    VectorStoreError,
)
from app.rag.ingestion import (
    compute_sha256,
    extract_pdf,
    validate_pdf_file,
)
from app.rag.retrieval import Retriever, build_grounded_context
from app.rag.types import (
    GroundedAnswer,
    GroundedContext,
    IngestionOutcome,
    RetrievalResult,
)
from app.rag.vector_store import ChromaVectorStore

logger = get_logger(__name__)


class RAGService:
    """Ingestion, retrieval, citation, and deletion orchestration."""

    def __init__(
        self,
        session: Session,
        *,
        settings: Settings | None = None,
        embedder: EmbeddingProvider | None = None,
        vector_store: ChromaVectorStore | None = None,
    ) -> None:
        self.session = session
        self.settings = settings or get_settings()
        self._embedder = embedder
        self._vector_store = vector_store
        self._retriever: Retriever | None = None

    @property
    def embedder(self) -> EmbeddingProvider:
        if self._embedder is None:
            self._embedder = GeminiEmbeddingProvider(self.settings)
        return self._embedder

    @property
    def vector_store(self) -> ChromaVectorStore:
        if self._vector_store is None:
            self._vector_store = ChromaVectorStore(self.settings)
        return self._vector_store

    @property
    def retriever(self) -> Retriever:
        if self._retriever is None:
            self._retriever = Retriever(self.embedder, self.vector_store, self.settings)
        return self._retriever

    # ------------------------------------------------------------- ingestion
    def ingest_pdf(
        self,
        path: Path,
        *,
        original_filename: str,
        content_type: str | None = "application/pdf",
        subject: str | None = None,
        chapter: str | None = None,
    ) -> IngestionOutcome:
        """Validate, extract, chunk, embed, and persist one PDF.

        Duplicate content (same SHA-256) is detected before any embedding work.
        """
        validate_pdf_file(
            path,
            original_filename=original_filename,
            max_size_mb=self.settings.max_upload_mb,
        )
        sha256 = compute_sha256(path)
        existing = self.session.scalar(select(Document).where(Document.sha256 == sha256))

        if existing is not None and existing.status == "ready":
            if path.resolve() != Path(existing.stored_path).resolve():
                path.unlink(missing_ok=True)
            logger.info(
                "Duplicate upload detected for %s (existing=%s)", original_filename, existing.id
            )
            return self._outcome(
                existing,
                duplicate=True,
                message="Duplicate upload detected. The existing indexed document was reused.",
            )

        if existing is not None and existing.status == "processing":
            if path.resolve() != Path(existing.stored_path).resolve():
                path.unlink(missing_ok=True)
            logger.info("Upload is already being processed (existing=%s)", existing.id)
            return self._outcome(
                existing,
                duplicate=True,
                message="This document is already being processed.",
            )

        if existing is not None and existing.status == "failed":
            # A failed record is replaced so the unique hash can be retried.
            try:
                self.vector_store.delete_document(existing.id)
            except VectorStoreError:
                logger.exception("Could not clean vectors for failed document %s", existing.id)
            self._delete_document_record(existing, delete_file=True)

        document_id = new_uuid()
        self.settings.upload_dir.mkdir(parents=True, exist_ok=True)
        final_path = self.settings.upload_dir / f"{document_id}.pdf"
        if path.resolve() != final_path.resolve():
            shutil.move(str(path), str(final_path))

        document = Document(
            id=document_id,
            original_filename=Path(original_filename.replace("\\", "/")).name,
            stored_path=str(final_path),
            content_type=content_type,
            sha256=sha256,
            file_size_bytes=final_path.stat().st_size,
            status="processing",
            subject=subject,
            chapter=chapter,
        )
        self.session.add(document)
        self.session.commit()
        logger.info(
            "Ingestion started for %s (document_id=%s)", document.original_filename, document_id
        )

        try:
            extracted = extract_pdf(
                final_path,
                document_id=document_id,
                document_name=document.original_filename,
                subject=subject,
                chapter=chapter,
                max_size_mb=self.settings.max_upload_mb,
            )
            chunking = chunk_document(
                extracted,
                chunk_size=self.settings.chunk_size,
                chunk_overlap=self.settings.chunk_overlap,
            )
            embeddings = self.embedder.embed_documents(
                [chunk.chunk_text for chunk in chunking.chunks]
            )
            stored = self.vector_store.upsert_chunks(chunking.chunks, embeddings)
            self.vector_store.delete_stale_chunks(
                document_id, [chunk.chunk_id for chunk in chunking.chunks]
            )

            for chunk in chunking.chunks:
                self.session.add(
                    DocumentChunk(
                        document_id=document_id,
                        chunk_id=chunk.chunk_id,
                        chunk_index=chunk.chunk_index,
                        page_number=chunk.page_number,
                        section_name=chunk.section_name,
                        chunk_text=chunk.chunk_text,
                        char_start=chunk.char_start,
                        char_end=chunk.char_end,
                        citation=chunk.citation,
                    )
                )

            document.page_count = extracted.page_count
            document.chunk_count = stored
            document.empty_pages = list(extracted.empty_page_numbers)
            document.image_only_pages = list(extracted.image_only_pages)
            document.sections = extracted.sections
            document.metadata_json = {
                "pdf_metadata": extracted.pdf_metadata,
                "text_page_count": extracted.text_page_count,
                "pages_skipped": chunking.pages_skipped,
                "chunk_size": self.settings.chunk_size,
                "chunk_overlap": self.settings.chunk_overlap,
                "embedding_model": self.embedder.model_name,
                "embedding_dimensions": self.embedder.dimensions,
                "sha256": sha256,
            }
            document.status = "ready"
            document.error_message = None
            document.processed_at = datetime.now(UTC)
            self.session.commit()
            logger.info(
                "Ingestion complete for %s: %s pages, %s chunks",
                document.original_filename,
                document.page_count,
                document.chunk_count,
            )
            return self._outcome(
                document,
                duplicate=False,
                message="Document ingested, embedded, and indexed successfully.",
            )
        except Exception as exc:
            self.session.rollback()
            try:
                self.vector_store.delete_document(document_id)
            except VectorStoreError:
                logger.exception("Could not clean partial vectors for %s", document_id)
            failed = self.session.get(Document, document_id)
            if failed is not None:
                failed.status = "failed"
                failed.error_message = (
                    exc.message if isinstance(exc, RAGError) else "Document ingestion failed."
                )[:2000]
                self.session.commit()
            logger.exception("Ingestion failed for %s", original_filename)
            if isinstance(exc, RAGError):
                raise
            raise IngestionError("Document ingestion failed unexpectedly.") from exc

    # -------------------------------------------------------------- queries
    def list_documents(self, *, limit: int = 100) -> list[Document]:
        return list(
            self.session.scalars(select(Document).order_by(Document.created_at.desc()).limit(limit))
        )

    def get_document(self, document_id: str) -> Document:
        document = self.session.get(Document, document_id)
        if document is None:
            raise DocumentNotFoundError(f"Document '{document_id}' was not found.")
        return document

    def get_document_chunks(self, document_id: str) -> list[DocumentChunk]:
        self.get_document(document_id)
        return list(
            self.session.scalars(
                select(DocumentChunk)
                .where(DocumentChunk.document_id == document_id)
                .order_by(DocumentChunk.chunk_index)
            )
        )

    def ready_document_count(self) -> int:
        return int(
            self.session.scalar(
                select(func.count()).select_from(Document).where(Document.status == "ready")
            )
            or 0
        )

    def delete_document(self, document_id: str) -> dict[str, object]:
        document = self.get_document(document_id)
        removed_vectors = self.vector_store.delete_document(document_id)
        self._delete_document_record(document, delete_file=True)
        logger.info("Deleted document %s and %s vectors", document_id, removed_vectors)
        return {"document_id": document_id, "deleted": True, "vectors_deleted": removed_vectors}

    def _delete_document_record(self, document: Document, *, delete_file: bool) -> None:
        stored_path = Path(document.stored_path)
        self.session.delete(document)
        self.session.commit()
        if delete_file:
            self._safe_unlink(stored_path)

    def _safe_unlink(self, path: Path) -> None:
        try:
            upload_root = self.settings.upload_dir.resolve()
            resolved = path.resolve()
            if upload_root in resolved.parents and resolved.is_file():
                resolved.unlink()
        except OSError:
            logger.warning("Could not remove stored upload file %s", path)

    # ------------------------------------------------------------ retrieval
    def retrieve(
        self,
        query: str,
        *,
        document_id: str | None = None,
        top_k: int | None = None,
        filters: dict[str, str | int | float | bool] | None = None,
        min_score: float | None = None,
    ) -> RetrievalResult:
        if not (query or "").strip():
            raise RetrievalError("Query must not be empty.")

        if document_id is not None:
            document = self.get_document(document_id)
            if document.status != "ready":
                raise RetrievalError(
                    f"Document '{document_id}' is not ready for retrieval "
                    f"(status={document.status})."
                )
        elif self.ready_document_count() == 0:
            return RetrievalResult(
                query=query.strip(),
                passages=[],
                citations=[],
                sufficient_evidence=False,
                reason="No indexed documents are available. Upload a PDF first.",
                top_k=top_k or self.settings.retrieval_top_k,
                min_score=(self.settings.retrieval_min_score if min_score is None else min_score),
                document_id=None,
                filters=dict(filters or {}),
            )

        return self.retriever.retrieve(
            query,
            document_id=document_id,
            top_k=top_k,
            filters=filters,
            min_score=min_score,
        )

    def ask(
        self,
        query: str,
        *,
        document_id: str | None = None,
        top_k: int | None = None,
        filters: dict[str, str | int | float | bool] | None = None,
        min_score: float | None = None,
    ) -> GroundedAnswer:
        """Return a verbatim, citation-backed extract (no LLM synthesis yet)."""
        result = self.retrieve(
            query,
            document_id=document_id,
            top_k=top_k,
            filters=filters,
            min_score=min_score,
        )
        return self.answer_from_result(result)

    def answer_from_result(self, result: RetrievalResult) -> GroundedAnswer:
        """Build an extractive answer from an existing retrieval result."""
        if not result.sufficient_evidence:
            return GroundedAnswer(
                query=result.query,
                answer=None,
                sufficient_evidence=False,
                reason=result.reason,
                citations=[],
                passages=[],
            )

        selected = result.passages[:2]
        answer = "\n\n".join(f"{passage.text.strip()}\n{passage.citation}" for passage in selected)
        return GroundedAnswer(
            query=result.query,
            answer=answer,
            sufficient_evidence=True,
            reason=result.reason,
            citations=result.citations,
            passages=result.passages,
        )

    def grounded_context(
        self,
        query: str,
        *,
        document_id: str | None = None,
        top_k: int | None = None,
        filters: dict[str, str | int | float | bool] | None = None,
        min_score: float | None = None,
        max_chars: int | None = None,
    ) -> GroundedContext:
        result = self.retrieve(
            query,
            document_id=document_id,
            top_k=top_k,
            filters=filters,
            min_score=min_score,
        )
        return build_grounded_context(result, max_chars=max_chars)

    @staticmethod
    def _outcome(document: Document, *, duplicate: bool, message: str) -> IngestionOutcome:
        return IngestionOutcome(
            document_id=document.id,
            document_name=document.original_filename,
            duplicate=duplicate,
            status=document.status,
            page_count=document.page_count,
            chunk_count=document.chunk_count,
            empty_pages=list(document.empty_pages or []),
            image_only_pages=list(document.image_only_pages or []),
            sections=list(document.sections or []),
            message=message,
        )
