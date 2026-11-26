"""Citation formatting and verification.

Citations are derived exclusively from stored chunk metadata. No function in
this module invents a page number, document name, or section.
"""

from __future__ import annotations

from collections.abc import Iterable

from app.rag.types import Citation, RetrievedPassage, TextChunk


def _clean_document_name(document_name: str) -> str:
    name = (document_name or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    if not name:
        raise ValueError("document_name is required to build a citation")
    return name


def _clean_section(section_name: str | None) -> str | None:
    if section_name is None:
        return None
    cleaned = " ".join(section_name.split()).strip()
    return cleaned or None


def format_citation(document_name: str, page_number: int, section_name: str | None = None) -> str:
    """Build the canonical citation string.

    ``[Source: Computer_Networks.pdf, Page 24, Section: Routing Algorithms]``
    or, when no section is available,
    ``[Source: Computer_Networks.pdf, Page 24]``.
    """
    if isinstance(page_number, bool) or not isinstance(page_number, int):
        raise ValueError("page_number must be an integer")
    if page_number < 1:
        raise ValueError("page_number must be >= 1")

    name = _clean_document_name(document_name)
    section = _clean_section(section_name)
    if section:
        return f"[Source: {name}, Page {page_number}, Section: {section}]"
    return f"[Source: {name}, Page {page_number}]"


def citation_from_chunk(chunk: TextChunk) -> Citation:
    """Create a citation object from a chunk's actual metadata."""
    return Citation(
        citation=format_citation(chunk.document_name, chunk.page_number, chunk.section_name),
        document_id=chunk.document_id,
        document_name=chunk.document_name,
        page_number=chunk.page_number,
        section_name=chunk.section_name,
        chunk_id=chunk.chunk_id,
    )


def citation_from_passage(passage: RetrievedPassage) -> Citation:
    return Citation(
        citation=format_citation(passage.document_name, passage.page_number, passage.section_name),
        document_id=passage.document_id,
        document_name=passage.document_name,
        page_number=passage.page_number,
        section_name=passage.section_name,
        chunk_id=passage.chunk_id,
    )


def citations_from_passages(
    passages: Iterable[RetrievedPassage], *, deduplicate: bool = True
) -> list[Citation]:
    citations = [citation_from_passage(passage) for passage in passages]
    return deduplicate_citations(citations) if deduplicate else citations


def deduplicate_citations(citations: Iterable[Citation]) -> list[Citation]:
    """Keep the first citation for each unique source/page/section."""
    seen: set[tuple[str, int, str | None]] = set()
    unique: list[Citation] = []
    for citation in citations:
        key = (citation.document_name, citation.page_number, citation.section_name)
        if key in seen:
            continue
        seen.add(key)
        unique.append(citation)
    return unique


def format_citation_list(citations: Iterable[Citation]) -> str:
    """Format multiple unique citations as one semicolon-separated string."""
    unique = deduplicate_citations(citations)
    return "; ".join(citation.citation for citation in unique)


def verify_citation_matches_chunk(citation: Citation, chunk: TextChunk) -> bool:
    """Verify that a citation is traceable to a specific chunk's metadata."""
    return (
        citation.chunk_id == chunk.chunk_id
        and citation.document_id == chunk.document_id
        and citation.document_name == chunk.document_name
        and citation.page_number == chunk.page_number
        and citation.section_name == chunk.section_name
        and citation.citation
        == format_citation(chunk.document_name, chunk.page_number, chunk.section_name)
    )


def build_citation_report(chunks: Iterable[TextChunk]) -> list[dict[str, object]]:
    """Produce an auditable citation-to-chunk verification report."""
    report: list[dict[str, object]] = []
    for chunk in chunks:
        citation = citation_from_chunk(chunk)
        report.append(
            {
                "citation": citation.citation,
                "document_id": citation.document_id,
                "document_name": citation.document_name,
                "page_number": citation.page_number,
                "section_name": citation.section_name,
                "chunk_id": citation.chunk_id,
                "verified": verify_citation_matches_chunk(citation, chunk),
            }
        )
    return report
