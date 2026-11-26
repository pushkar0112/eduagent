"""Collect Phase 2 evidence with real execution output.

What this script always does (no credentials required):

* extracts text from every sample PDF with PyMuPDF,
* preserves one-based page numbers and records empty/image-only pages,
* chunks each document and writes every chunk with its citation,
* verifies every citation against the chunk metadata it came from,
* runs an offline storage/retrieval smoke test with an explicitly labelled
  deterministic lexical embedder (never presented as Gemini).

What it does only when ``GOOGLE_API_KEY`` (or ``GEMINI_API_KEY``) is configured:

* embeds and indexes the sample PDFs with the real Gemini embedding model,
* runs real semantic retrieval, multi-page retrieval, insufficient-evidence,
  duplicate-upload, and document-isolation scenarios,
* writes ``live_retrieval_report.json``.

If no key is configured, ``retrieval_status.json`` is written with
``status: pending_credentials``. No fake "live" output is produced.

Run with::

    .venv/bin/python scripts/collect_phase2_evidence.py
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import sys
import tempfile
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import Session, sessionmaker  # noqa: E402

import app.models  # noqa: E402,F401 - registers ORM models
from app.config import Settings  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.rag.chunking import chunk_document  # noqa: E402
from app.rag.citations import build_citation_report  # noqa: E402
from app.rag.embeddings import GeminiEmbeddingProvider  # noqa: E402
from app.rag.ingestion import ExtractedDocument, extract_pdf  # noqa: E402
from app.rag.service import RAGService  # noqa: E402
from app.rag.types import RetrievalResult  # noqa: E402
from app.rag.vector_store import ChromaVectorStore  # noqa: E402

SAMPLE_DOCUMENTS = [
    PROJECT_ROOT / "sample_documents" / "networks" / "Computer_Networks_Chapter.pdf",
    PROJECT_ROOT / "sample_documents" / "data_structures" / "Data_Structures_Chapter.pdf",
    PROJECT_ROOT / "sample_documents" / "conflicting" / "Conflicting_Statements_Networking.pdf",
    PROJECT_ROOT / "sample_documents" / "insufficient" / "Insufficient_Evidence_Computing.pdf",
]
NETWORKS_PDF = SAMPLE_DOCUMENTS[0]
DATA_STRUCTURES_PDF = SAMPLE_DOCUMENTS[1]
EVIDENCE_DIR = PROJECT_ROOT / "evidence" / "rag_citations"

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "can",
    "could",
    "did",
    "do",
    "does",
    "explain",
    "for",
    "from",
    "how",
    "in",
    "is",
    "it",
    "its",
    "may",
    "no",
    "not",
    "of",
    "on",
    "or",
    "please",
    "should",
    "that",
    "the",
    "this",
    "to",
    "was",
    "were",
    "what",
    "when",
    "where",
    "which",
    "who",
    "why",
    "will",
    "with",
    "would",
}


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _write_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    print(f"wrote {path.relative_to(PROJECT_ROOT)}")


class EvidenceLexicalEmbedder:
    """Deterministic lexical baseline used only for offline evidence smoke tests.

    This is **not** Gemini and is never used by the application. It exists so the
    storage, retrieval, citation, and insufficient-evidence code paths can be
    exercised without credentials.
    """

    model_name = "evidence-lexical-smoke (NOT Gemini)"
    dimensions = 768

    def _embed_one(self, text: str) -> list[float]:
        tokens = _TOKEN_RE.findall(text.lower())
        content = [token for token in tokens if token not in _STOPWORDS and len(token) > 1]
        features: list[tuple[str, float]] = [(token, 1.0) for token in content]
        features.extend(
            (f"{left}_{right}", 0.5) for left, right in zip(content, content[1:], strict=False)
        )
        if not features:
            features = [(token, 1.0) for token in tokens] or [("empty", 1.0)]

        vector = [0.0] * self.dimensions
        for feature, weight in features:
            digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
            vector[int.from_bytes(digest[:4], "big") % self.dimensions] += weight

        norm = math.sqrt(sum(value * value for value in vector))
        if norm == 0.0:
            vector[0] = 1.0
            return vector
        return [value / norm for value in vector]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed_one(text)


def _document_id(path: Path) -> str:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()[:12]
    return f"evidence-{digest}"


def _chunk_document(
    path: Path, *, chunk_size: int = 900, chunk_overlap: int = 150
) -> tuple[ExtractedDocument, Any]:
    extracted = extract_pdf(
        path,
        document_id=_document_id(path),
        document_name=path.name,
        subject=path.parent.name.replace("_", " ").title(),
    )
    chunking = chunk_document(extracted, chunk_size=chunk_size, chunk_overlap=chunk_overlap)
    return extracted, chunking


def collect_ingestion_evidence() -> tuple[dict[str, Any], dict[str, Any]]:
    """Extract and chunk every sample PDF, with no embedding provider involved."""
    documents: list[dict[str, Any]] = []
    all_citations: list[dict[str, Any]] = []

    for path in SAMPLE_DOCUMENTS:
        if not path.exists():
            raise SystemExit(
                f"Missing sample PDF {path}. Run scripts/generate_sample_pdfs.py first."
            )
        extracted, chunking = _chunk_document(path)
        per_page = Counter(chunk.page_number for chunk in chunking.chunks)
        citation_report = build_citation_report(chunking.chunks)
        all_citations.extend(citation_report)

        documents.append(
            {
                "sample_path": str(path.relative_to(PROJECT_ROOT)),
                "document_id": extracted.document_id,
                "document_name": extracted.document_name,
                "sha256": extracted.sha256,
                "file_size_bytes": extracted.file_size_bytes,
                "page_count": extracted.page_count,
                "text_page_count": extracted.text_page_count,
                "empty_pages": list(extracted.empty_page_numbers),
                "image_only_pages": list(extracted.image_only_pages),
                "pdf_metadata": extracted.pdf_metadata,
                "sections": extracted.sections,
                "chunk_count": chunking.chunk_count,
                "chunks_per_page": {str(page): count for page, count in sorted(per_page.items())},
                "chunks": [
                    {
                        "chunk_id": chunk.chunk_id,
                        "chunk_index": chunk.chunk_index,
                        "page_number": chunk.page_number,
                        "section_name": chunk.section_name,
                        "char_start": chunk.char_start,
                        "char_end": chunk.char_end,
                        "citation": chunk.citation,
                        "chunk_text": chunk.chunk_text,
                    }
                    for chunk in chunking.chunks
                ],
            }
        )

    verified = sum(1 for entry in all_citations if entry["verified"])
    ingestion_report = {
        "generated_at": _utc_now(),
        "phase": 2,
        "description": (
            "Real PyMuPDF extraction and page-aware chunking of the committed sample "
            "PDFs. No embedding provider was used for this report."
        ),
        "chunk_size": 900,
        "chunk_overlap": 150,
        "summary": {
            "documents": len(documents),
            "total_pages": sum(document["page_count"] for document in documents),
            "total_chunks": sum(document["chunk_count"] for document in documents),
            "citations_verified": verified,
            "citations_total": len(all_citations),
        },
        "documents": documents,
    }
    citation_report = {
        "generated_at": _utc_now(),
        "description": (
            "Every citation below was derived from stored chunk metadata and checked "
            "against that same chunk. No page number or section was invented."
        ),
        "summary": {
            "total": len(all_citations),
            "verified": verified,
            "failed": len(all_citations) - verified,
        },
        "citations": all_citations,
    }
    return ingestion_report, citation_report


def _settings(tmp_path: Path, *, api_key: str | None) -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        google_api_key=api_key,
        database_url=f"sqlite:///{tmp_path / 'evidence.db'}",
        chroma_persist_dir=tmp_path / "chroma",
        upload_dir=tmp_path / "uploads",
        evidence_dir=tmp_path / "evidence",
        teacher_api_key="evidence-script-teacher-key",
        chunk_size=900,
        chunk_overlap=150,
        retrieval_top_k=6,
        retrieval_min_score=0.25,
    )


def _session_for(settings: Settings) -> tuple[Session, Any]:
    engine = create_engine(settings.database_url, future=True)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False, future=True)
    return factory(), engine


def _passage_payload(result: RetrievalResult) -> dict[str, Any]:
    return {
        "query": result.query,
        "sufficient_evidence": result.sufficient_evidence,
        "reason": result.reason,
        "document_id": result.document_id,
        "top_k": result.top_k,
        "min_score": result.min_score,
        "filters": result.filters,
        "citations": [citation.citation for citation in result.citations],
        "passages": [
            {
                "chunk_id": passage.chunk_id,
                "document_id": passage.document_id,
                "document_name": passage.document_name,
                "page_number": passage.page_number,
                "section_name": passage.section_name,
                "score": passage.score,
                "distance": passage.distance,
                "citation": passage.citation,
                "text": passage.text,
            }
            for passage in result.passages
        ],
    }


def run_pipeline_scenarios(
    *,
    tmp_path: Path,
    api_key: str | None,
    embedder: Any,
    provider_label: str,
    min_score: float,
) -> dict[str, Any]:
    """Ingest sample PDFs and run retrieval scenarios with a real service instance."""
    settings = _settings(tmp_path, api_key=api_key)
    settings.retrieval_min_score = min_score
    session, engine = _session_for(settings)
    store = ChromaVectorStore(
        settings,
        persist_dir=settings.chroma_persist_dir / "evidence",
        collection_name=f"evidence_{tmp_path.name[:12]}",
    )
    service = RAGService(session, settings=settings, embedder=embedder, vector_store=store)

    try:
        networks_copy = tmp_path / NETWORKS_PDF.name
        structures_copy = tmp_path / DATA_STRUCTURES_PDF.name
        duplicate_copy = tmp_path / "duplicate" / NETWORKS_PDF.name
        duplicate_copy.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(NETWORKS_PDF, networks_copy)
        shutil.copy2(DATA_STRUCTURES_PDF, structures_copy)
        shutil.copy2(NETWORKS_PDF, duplicate_copy)

        networks = service.ingest_pdf(
            networks_copy,
            original_filename=NETWORKS_PDF.name,
            subject="Computer Networks",
        )
        structures = service.ingest_pdf(
            structures_copy,
            original_filename=DATA_STRUCTURES_PDF.name,
            subject="Data Structures",
        )
        duplicate = service.ingest_pdf(
            duplicate_copy,
            original_filename=NETWORKS_PDF.name,
            subject="Computer Networks",
        )

        relevant = service.retrieve(
            "What algorithm does OSPF use to compute shortest paths?",
            top_k=4,
            min_score=min_score,
        )
        multi_page = service.retrieve(
            "How does OSPF routing choose paths, and what port does DNS use?",
            top_k=6,
            min_score=min_score,
        )
        insufficient = service.retrieve(
            "What is the boiling point of mercury?",
            top_k=4,
            min_score=min_score,
        )
        wrong_document = service.retrieve(
            "What is a binary search tree?",
            document_id=networks.document_id,
            top_k=5,
            min_score=min_score,
        )
        right_document = service.retrieve(
            "What is a binary search tree?",
            document_id=structures.document_id,
            top_k=5,
            min_score=min_score,
        )
        answer = service.ask(
            "What algorithm does OSPF use to compute shortest paths?",
            top_k=3,
            min_score=min_score,
        )

        return {
            "generated_at": _utc_now(),
            "embedding_provider": provider_label,
            "min_score": min_score,
            "documents": [
                {
                    "document_id": networks.document_id,
                    "document_name": networks.document_name,
                    "page_count": networks.page_count,
                    "chunk_count": networks.chunk_count,
                    "sections": networks.sections,
                },
                {
                    "document_id": structures.document_id,
                    "document_name": structures.document_name,
                    "page_count": structures.page_count,
                    "chunk_count": structures.chunk_count,
                    "sections": structures.sections,
                },
            ],
            "vector_count": store.count(),
            "duplicate_upload": {
                "first_document_id": networks.document_id,
                "second_document_id": duplicate.document_id,
                "duplicate": duplicate.duplicate,
                "chunk_count": duplicate.chunk_count,
                "message": duplicate.message,
                "vector_count_after_duplicate": store.count(),
            },
            "scenarios": {
                "relevant_question": _passage_payload(relevant),
                "multiple_page_question": _passage_payload(multi_page),
                "insufficient_evidence": _passage_payload(insufficient),
                "document_isolation_wrong_document": _passage_payload(wrong_document),
                "document_isolation_right_document": _passage_payload(right_document),
            },
            "grounded_answer": {
                "query": answer.query,
                "answer": answer.answer,
                "sufficient_evidence": answer.sufficient_evidence,
                "reason": answer.reason,
                "citations": [citation.citation for citation in answer.citations],
            },
        }
    finally:
        session.close()
        engine.dispose()


def _markdown_summary(ingestion: dict[str, Any], citations: dict[str, Any]) -> str:
    lines = [
        "# Phase 2 RAG evidence (ingestion and citations)",
        "",
        f"Generated: `{ingestion['generated_at']}`",
        "",
        "This report contains real PyMuPDF extraction and page-aware chunking output",
        "for the committed sample PDFs. No embedding provider was involved.",
        "",
        "## Summary",
        "",
        f"- Documents: {ingestion['summary']['documents']}",
        f"- Pages: {ingestion['summary']['total_pages']}",
        f"- Chunks: {ingestion['summary']['total_chunks']}",
        (
            f"- Citations verified: {citations['summary']['verified']}"
            f"/{citations['summary']['total']}"
        ),
        "",
        "## Documents",
        "",
        "| Document | Pages | Text pages | Chunks | Empty pages | Image-only pages |",
        "|---|---:|---:|---:|---|---|",
    ]
    for document in ingestion["documents"]:
        lines.append(
            "| {name} | {pages} | {text_pages} | {chunks} | {empty} | {image_only} |".format(
                name=document["document_name"],
                pages=document["page_count"],
                text_pages=document["text_page_count"],
                chunks=document["chunk_count"],
                empty=document["empty_pages"] or "none",
                image_only=document["image_only_pages"] or "none",
            )
        )

    lines.extend(["", "## Example chunks and citations", ""])
    for document in ingestion["documents"]:
        lines.append(f"### {document['document_name']}")
        lines.append("")
        for chunk in document["chunks"][:3]:
            preview = " ".join(chunk["chunk_text"].split())[:220]
            lines.append(f"- `{chunk['citation']}`")
            lines.append(f"  - chunk: `{chunk['chunk_id']}`")
            lines.append(f"  - page: {chunk['page_number']}; section: {chunk['section_name']}")
            lines.append(f"  - text: {preview}...")
        lines.append("")
    return "\n".join(lines) + "\n"


def main() -> None:
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    ingestion, citations = collect_ingestion_evidence()
    _write_json(EVIDENCE_DIR / "ingestion_report.json", ingestion)
    _write_json(EVIDENCE_DIR / "citation_verification.json", citations)
    (EVIDENCE_DIR / "ingestion_report.md").write_text(
        _markdown_summary(ingestion, citations), encoding="utf-8"
    )
    print(f"wrote {(EVIDENCE_DIR / 'ingestion_report.md').relative_to(PROJECT_ROOT)}")

    api_key = os.environ.get("GOOGLE_API_KEY") or os.environ.get("GEMINI_API_KEY")
    if api_key:
        with tempfile.TemporaryDirectory(prefix="eduagent-live-evidence-") as raw_tmp:
            tmp_path = Path(raw_tmp)
            settings = _settings(tmp_path, api_key=api_key)
            report = run_pipeline_scenarios(
                tmp_path=tmp_path,
                api_key=api_key,
                embedder=GeminiEmbeddingProvider(settings),
                provider_label="Gemini gemini-embedding-001 (real API)",
                min_score=settings.retrieval_min_score,
            )
            report["provider_note"] = (
                "Real Gemini embeddings and real persistent ChromaDB retrieval."
            )
            _write_json(EVIDENCE_DIR / "live_retrieval_report.json", report)
            _write_json(
                EVIDENCE_DIR / "retrieval_status.json",
                {
                    "status": "completed",
                    "checked_at": _utc_now(),
                    "embedding_provider": "Gemini gemini-embedding-001",
                    "report": "live_retrieval_report.json",
                },
            )
        return

    with tempfile.TemporaryDirectory(prefix="eduagent-offline-evidence-") as raw_tmp:
        tmp_path = Path(raw_tmp)
        report = run_pipeline_scenarios(
            tmp_path=tmp_path,
            api_key=None,
            embedder=EvidenceLexicalEmbedder(),
            provider_label=(
                "evidence-lexical-smoke (NOT Gemini; deterministic offline smoke test)"
            ),
            min_score=0.15,
        )
        report["disclaimer"] = (
            "This is an offline smoke test with a deterministic lexical embedder. "
            "It exercises storage, filtering, retrieval thresholds, citations, and "
            "insufficient-evidence handling, but it is NOT a Gemini semantic-retrieval "
            "result. Live Gemini evidence is pending credentials."
        )
        _write_json(EVIDENCE_DIR / "offline_pipeline_smoke.json", report)

    _write_json(
        EVIDENCE_DIR / "retrieval_status.json",
        {
            "status": "pending_credentials",
            "checked_at": _utc_now(),
            "reason": (
                "GOOGLE_API_KEY / GEMINI_API_KEY is not configured in the environment "
                "or .env. Real Gemini embeddings and live semantic-retrieval evidence "
                "could not be produced."
            ),
            "live_gemini_integration_test": (
                "tests/integration/rag/test_live_gemini.py is skipped without a key."
            ),
            "offline_smoke_report": "offline_pipeline_smoke.json",
            "offline_smoke_warning": (
                "The offline smoke report uses a deterministic lexical embedder, not "
                "Gemini. Do not cite it as live semantic retrieval."
            ),
            "how_to_complete": (
                "Set GOOGLE_API_KEY in .env, then run: "
                ".venv/bin/python scripts/collect_phase2_evidence.py and "
                ".venv/bin/python -m pytest tests/integration/rag -m live -v"
            ),
        },
    )


if __name__ == "__main__":
    main()
