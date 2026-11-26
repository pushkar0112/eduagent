"""Typed domain errors for the RAG pipeline.

Each error carries an HTTP status code so API routes can map failures without
leaking internal details.
"""

from __future__ import annotations


class RAGError(Exception):
    """Base class for recoverable RAG errors."""

    status_code: int = 400
    error_type: str = "rag_error"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class UnsupportedFileTypeError(RAGError):
    status_code = 415
    error_type = "unsupported_file_type"


class FileTooLargeError(RAGError):
    status_code = 413
    error_type = "file_too_large"


class InvalidPDFError(RAGError):
    status_code = 422
    error_type = "invalid_pdf"


class EncryptedPDFError(RAGError):
    status_code = 422
    error_type = "encrypted_pdf"


class EmptyDocumentError(RAGError):
    status_code = 422
    error_type = "empty_document"


class DocumentNotFoundError(RAGError):
    status_code = 404
    error_type = "document_not_found"


class EmbeddingConfigurationError(RAGError):
    status_code = 503
    error_type = "embedding_not_configured"


class EmbeddingError(RAGError):
    status_code = 502
    error_type = "embedding_error"


class EmbeddingDimensionError(EmbeddingError):
    error_type = "embedding_dimension_mismatch"


class VectorStoreError(RAGError):
    status_code = 500
    error_type = "vector_store_error"


class RetrievalError(RAGError):
    status_code = 400
    error_type = "retrieval_error"


class IngestionError(RAGError):
    status_code = 422
    error_type = "ingestion_error"
