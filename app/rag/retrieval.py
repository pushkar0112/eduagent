"""Semantic retrieval with an explicit evidence threshold.

Retrieval never pads results to reach top-k. If no passage meets the configured
relevance threshold, the result says so explicitly.
"""

from __future__ import annotations

from collections.abc import Mapping

from app.config import Settings, get_settings
from app.logging_config import get_logger
from app.rag.citations import citations_from_passages, format_citation
from app.rag.embeddings import EmbeddingProvider
from app.rag.errors import RetrievalError
from app.rag.types import GroundedContext, RetrievalResult, RetrievedPassage
from app.rag.vector_store import ChromaVectorStore

logger = get_logger(__name__)


class Retriever:
    """Combines query embedding with filtered Chroma similarity search."""

    def __init__(
        self,
        embedder: EmbeddingProvider,
        vector_store: ChromaVectorStore,
        settings: Settings | None = None,
    ) -> None:
        self.embedder = embedder
        self.vector_store = vector_store
        self.settings = settings or get_settings()

    def retrieve(
        self,
        query: str,
        *,
        document_id: str | None = None,
        top_k: int | None = None,
        filters: Mapping[str, str | int | float | bool] | None = None,
        min_score: float | None = None,
    ) -> RetrievalResult:
        cleaned_query = (query or "").strip()
        if not cleaned_query:
            raise RetrievalError("Query must not be empty.")

        effective_top_k = self.settings.retrieval_top_k if top_k is None else top_k
        effective_min_score = self.settings.retrieval_min_score if min_score is None else min_score
        if effective_top_k <= 0:
            raise RetrievalError("top_k must be greater than zero.")
        if not 0.0 <= effective_min_score <= 1.0:
            raise RetrievalError("min_score must be between 0 and 1.")
        filter_dict = dict(filters or {})

        query_embedding = self.embedder.embed_query(cleaned_query)
        matches = self.vector_store.query(
            query_embedding,
            top_k=effective_top_k,
            document_id=document_id,
            filters=filter_dict,
        )

        passages: list[RetrievedPassage] = []
        skipped_metadata = 0
        for match in matches:
            if match.score < effective_min_score:
                continue
            metadata = match.metadata
            document_name = str(metadata.get("document_name") or "").strip()
            try:
                page_number = int(metadata.get("page_number", 0))
            except (TypeError, ValueError):
                page_number = 0
            chunk_id = str(metadata.get("chunk_id") or match.chunk_id).strip()
            stored_document_id = str(metadata.get("document_id") or "").strip()
            if not document_name or page_number < 1 or not chunk_id or not stored_document_id:
                skipped_metadata += 1
                continue
            section = metadata.get("section_name")
            section_name = str(section).strip() if section else None
            passages.append(
                RetrievedPassage(
                    chunk_id=chunk_id,
                    document_id=stored_document_id,
                    document_name=document_name,
                    page_number=page_number,
                    section_name=section_name,
                    text=match.text,
                    score=round(match.score, 6),
                    distance=round(match.distance, 6),
                    citation=format_citation(document_name, page_number, section_name),
                )
            )

        if skipped_metadata:
            logger.warning("Skipped %s matches with incomplete citation metadata", skipped_metadata)

        if not passages:
            best = max((match.score for match in matches), default=None)
            if matches:
                reason = (
                    "No retrieved passage met the evidence threshold "
                    f"(min_score={effective_min_score:.2f}; best score="
                    f"{best:.3f}). The available material does not support an answer."
                )
            else:
                reason = (
                    "No passages matched the requested document or metadata filters. "
                    "The available material does not support an answer."
                )
            logger.info(
                "Insufficient evidence for query=%r document_id=%s matches=%s",
                cleaned_query,
                document_id,
                len(matches),
            )
            return RetrievalResult(
                query=cleaned_query,
                passages=[],
                citations=[],
                sufficient_evidence=False,
                reason=reason,
                top_k=effective_top_k,
                min_score=effective_min_score,
                document_id=document_id,
                filters=filter_dict,
            )

        citations = citations_from_passages(passages, deduplicate=True)
        logger.info(
            "Retrieved %s grounded passages for query=%r document_id=%s top_score=%.3f",
            len(passages),
            cleaned_query,
            document_id,
            passages[0].score,
        )
        return RetrievalResult(
            query=cleaned_query,
            passages=passages,
            citations=citations,
            sufficient_evidence=True,
            reason=f"{len(passages)} passage(s) met the evidence threshold.",
            top_k=effective_top_k,
            min_score=effective_min_score,
            document_id=document_id,
            filters=filter_dict,
        )


def build_grounded_context(
    result: RetrievalResult, *, max_chars: int | None = None
) -> GroundedContext:
    """Format retrieved passages into a citation-labelled context block."""
    if not result.sufficient_evidence:
        context = f"INSUFFICIENT_EVIDENCE: {result.reason}"
        return GroundedContext(
            query=result.query,
            context_text=context,
            passages=[],
            citations=[],
            sufficient_evidence=False,
            reason=result.reason,
        )

    blocks: list[str] = []
    used_chars = 0
    for index, passage in enumerate(result.passages, start=1):
        block = f"[{index}] {passage.citation}\n{passage.text.strip()}"
        if max_chars is not None and used_chars + len(block) > max_chars:
            remaining = max_chars - used_chars
            if remaining <= 0:
                break
            if remaining <= 200 and blocks:
                break
            truncated = block[:remaining].rstrip()
            if truncated:
                blocks.append(truncated + "\n[context truncated]")
            break
        blocks.append(block)
        used_chars += len(block) + 2

    context_text = "\n\n".join(blocks) if blocks else f"INSUFFICIENT_EVIDENCE: {result.reason}"
    return GroundedContext(
        query=result.query,
        context_text=context_text,
        passages=result.passages,
        citations=result.citations,
        sufficient_evidence=True,
        reason=result.reason,
    )
