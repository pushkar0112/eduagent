"""Citation formatting, deduplication, and traceability tests."""

from __future__ import annotations

import pytest

from app.rag.citations import (
    build_citation_report,
    citation_from_chunk,
    citations_from_passages,
    deduplicate_citations,
    format_citation,
    format_citation_list,
    verify_citation_matches_chunk,
)
from app.rag.types import RetrievedPassage
from tests.support.factories import make_chunk


def test_citation_with_section() -> None:
    assert (
        format_citation("Computer_Networks.pdf", 24, "Routing Algorithms")
        == "[Source: Computer_Networks.pdf, Page 24, Section: Routing Algorithms]"
    )


def test_citation_without_section() -> None:
    assert (
        format_citation("Computer_Networks.pdf", 24) == "[Source: Computer_Networks.pdf, Page 24]"
    )
    assert (
        format_citation("Computer_Networks.pdf", 24, "   ")
        == "[Source: Computer_Networks.pdf, Page 24]"
    )


def test_citation_rejects_invalid_pages() -> None:
    with pytest.raises(ValueError):
        format_citation("notes.pdf", 0)
    with pytest.raises(ValueError):
        format_citation("notes.pdf", True)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        format_citation("", 1)


def test_citation_uses_basename_not_internal_path() -> None:
    citation = format_citation("/private/tmp/data/uploads/doc.pdf", 2)
    assert citation == "[Source: doc.pdf, Page 2]"
    assert "/private" not in citation


def test_citation_is_traceable_to_chunk() -> None:
    chunk = make_chunk(page_number=7, section_name="Trees")
    citation = citation_from_chunk(chunk)
    assert citation.chunk_id == chunk.chunk_id
    assert citation.page_number == 7
    assert verify_citation_matches_chunk(citation, chunk) is True


def test_citation_report_marks_all_entries_verified() -> None:
    chunks = [
        make_chunk(document_id="doc-1", chunk_index=0, page_number=1),
        make_chunk(document_id="doc-1", chunk_index=1, page_number=2),
    ]
    report = build_citation_report(chunks)
    assert len(report) == 2
    assert all(entry["verified"] is True for entry in report)
    assert report[0]["chunk_id"] == chunks[0].chunk_id


def test_duplicate_citations_are_removed() -> None:
    passages = [
        RetrievedPassage(
            chunk_id="a",
            document_id="doc",
            document_name="notes.pdf",
            page_number=3,
            section_name="Routing",
            text="one",
            score=0.9,
            distance=0.1,
            citation=format_citation("notes.pdf", 3, "Routing"),
        ),
        RetrievedPassage(
            chunk_id="b",
            document_id="doc",
            document_name="notes.pdf",
            page_number=3,
            section_name="Routing",
            text="two",
            score=0.8,
            distance=0.2,
            citation=format_citation("notes.pdf", 3, "Routing"),
        ),
        RetrievedPassage(
            chunk_id="c",
            document_id="doc",
            document_name="notes.pdf",
            page_number=4,
            section_name="Routing",
            text="three",
            score=0.7,
            distance=0.3,
            citation=format_citation("notes.pdf", 4, "Routing"),
        ),
    ]
    citations = citations_from_passages(passages)
    assert len(citations) == 2
    assert len(deduplicate_citations(citations)) == 2
    assert format_citation_list(citations).count("[Source:") == 2
