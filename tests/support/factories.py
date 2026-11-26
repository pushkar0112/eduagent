"""Factory helpers for tests."""

from __future__ import annotations

from app.rag.citations import format_citation
from app.rag.types import TextChunk


def make_chunk(
    *,
    document_id: str = "doc-1",
    document_name: str = "notes.pdf",
    page_number: int = 1,
    chunk_index: int = 0,
    text: str = "Sample chunk text about OSPF and Dijkstra shortest paths.",
    section_name: str | None = "Routing",
    subject: str | None = "Computer Networks",
    chapter: str | None = "Chapter 1",
) -> TextChunk:
    chunk_id = f"{document_id}-p{page_number:04d}-c{chunk_index:04d}"
    return TextChunk(
        document_id=document_id,
        document_name=document_name,
        page_number=page_number,
        chunk_id=chunk_id,
        chunk_text=text,
        section_name=section_name,
        chunk_index=chunk_index,
        char_start=0,
        char_end=len(text),
        subject=subject,
        chapter=chapter,
        citation=format_citation(document_name, page_number, section_name),
    )
