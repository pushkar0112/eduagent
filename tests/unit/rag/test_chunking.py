"""Page-aware chunking tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.rag.chunking import chunk_document
from app.rag.citations import format_citation
from app.rag.ingestion import extract_pdf


def test_chunks_preserve_pages_sections_and_citations(networks_pdf_copy: Path) -> None:
    extracted = extract_pdf(
        networks_pdf_copy,
        document_id="doc-net",
        document_name=networks_pdf_copy.name,
        subject="Computer Networks",
    )
    result = chunk_document(extracted, chunk_size=400, chunk_overlap=50)

    assert result.chunk_count > 0
    assert all(chunk.document_id == "doc-net" for chunk in result.chunks)
    assert all(chunk.document_name == networks_pdf_copy.name for chunk in result.chunks)
    assert all(1 <= chunk.page_number <= 6 for chunk in result.chunks)
    assert all(len(chunk.chunk_text) <= 400 for chunk in result.chunks)
    assert all(
        chunk.citation
        == format_citation(chunk.document_name, chunk.page_number, chunk.section_name)
        for chunk in result.chunks
    )

    ospf_chunks = [chunk for chunk in result.chunks if "OSPF" in chunk.chunk_text]
    assert ospf_chunks
    assert any(chunk.section_name == "2.3 Link State Routing" for chunk in ospf_chunks)
    assert any(chunk.page_number == 3 for chunk in ospf_chunks)


def test_chunks_never_mix_pages(networks_pdf_copy: Path) -> None:
    extracted = extract_pdf(
        networks_pdf_copy, document_id="doc-pages", document_name=networks_pdf_copy.name
    )
    result = chunk_document(extracted, chunk_size=500, chunk_overlap=80)
    for chunk in result.chunks:
        markers = {
            page
            for page in range(1, extracted.page_count + 1)
            if f"Page {page} of {extracted.page_count}" in chunk.chunk_text
        }
        assert markers <= {chunk.page_number}


def test_chunk_ids_are_stable(networks_pdf_copy: Path) -> None:
    extracted = extract_pdf(
        networks_pdf_copy, document_id="doc-stable", document_name=networks_pdf_copy.name
    )
    first = chunk_document(extracted, chunk_size=500, chunk_overlap=100)
    second = chunk_document(extracted, chunk_size=500, chunk_overlap=100)
    assert [chunk.chunk_id for chunk in first.chunks] == [chunk.chunk_id for chunk in second.chunks]
    assert [chunk.chunk_text for chunk in first.chunks] == [
        chunk.chunk_text for chunk in second.chunks
    ]


def test_chunk_size_and_overlap_are_configurable(networks_pdf_copy: Path) -> None:
    extracted = extract_pdf(
        networks_pdf_copy, document_id="doc-config", document_name=networks_pdf_copy.name
    )
    small = chunk_document(extracted, chunk_size=300, chunk_overlap=40)
    large = chunk_document(extracted, chunk_size=1200, chunk_overlap=100)
    assert small.chunk_count > large.chunk_count
    assert all(len(chunk.chunk_text) <= 300 for chunk in small.chunks)
    assert all(len(chunk.chunk_text) <= 1200 for chunk in large.chunks)


def test_invalid_overlap_is_rejected(networks_pdf_copy: Path) -> None:
    extracted = extract_pdf(
        networks_pdf_copy, document_id="doc-invalid", document_name=networks_pdf_copy.name
    )
    with pytest.raises(ValueError, match="chunk_overlap"):
        chunk_document(extracted, chunk_size=100, chunk_overlap=100)
