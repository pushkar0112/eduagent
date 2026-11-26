"""Page-aware chunking with stable IDs and section preservation.

Chunks never span pages or documents. Each chunk keeps its original one-based
PDF page number and a citation derived from stored metadata.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.logging_config import get_logger
from app.rag.citations import format_citation
from app.rag.errors import EmptyDocumentError
from app.rag.ingestion import ExtractedDocument, Heading
from app.rag.types import TextChunk

logger = get_logger(__name__)


@dataclass(frozen=True)
class ChunkingResult:
    chunks: tuple[TextChunk, ...]
    pages_with_text: int
    pages_skipped: int
    sections: tuple[str, ...]

    @property
    def chunk_count(self) -> int:
        return len(self.chunks)


def _split_page_text(text: str, chunk_size: int, chunk_overlap: int) -> list[tuple[int, int]]:
    """Split one page into overlapping windows, preferring natural boundaries."""
    length = len(text)
    if length <= chunk_size:
        return [(0, length)]

    spans: list[tuple[int, int]] = []
    start = 0
    while start < length:
        hard_end = min(start + chunk_size, length)
        end = hard_end

        if hard_end < length:
            minimum_boundary = start + max(int(chunk_size * 0.55), chunk_size - chunk_overlap)
            for separator in ("\n\n", ". ", "! ", "? ", "\n"):
                index = text.rfind(separator, minimum_boundary, hard_end)
                if index >= 0:
                    end = index + len(separator)
                    break
            if end <= start:
                end = hard_end

        spans.append((start, end))
        if end >= length:
            break

        next_start = max(end - chunk_overlap, start + 1)
        # Avoid starting a chunk in the middle of a word.
        while (
            0 < next_start < end and text[next_start - 1].isalnum() and text[next_start].isalnum()
        ):
            next_start += 1
        if next_start >= end:
            next_start = start + 1
        start = next_start

    return spans


def _trim_span(text: str, start: int, end: int) -> tuple[int, int, str]:
    raw = text[start:end]
    left_trim = len(raw) - len(raw.lstrip())
    right_trim = len(raw) - len(raw.rstrip())
    trimmed_start = start + left_trim
    trimmed_end = end - right_trim
    # Overlap can begin on the punctuation that ended the previous chunk.
    while trimmed_start < trimmed_end and text[trimmed_start] in ".,;: \n\t":
        trimmed_start += 1
    return trimmed_start, trimmed_end, text[trimmed_start:trimmed_end]


def _page_segments(
    text: str, headings: tuple[Heading, ...], active_section: str | None
) -> list[tuple[int, int, str | None]]:
    """Split a page into section-aligned segments.

    Text before the first heading inherits the previous page's section. Each
    heading starts a new segment carrying that heading as its section name.
    """
    segments: list[tuple[int, int, str | None]] = []
    cursor = 0
    current_section = active_section

    for heading in headings:
        if heading.offset > cursor:
            segments.append((cursor, heading.offset, current_section))
        current_section = heading.text
        cursor = max(cursor, heading.offset)

    if cursor < len(text):
        segments.append((cursor, len(text), current_section))
    if not segments:
        segments.append((0, len(text), active_section))
    return segments


def chunk_document(
    extracted: ExtractedDocument,
    *,
    chunk_size: int,
    chunk_overlap: int,
) -> ChunkingResult:
    """Create page-bounded, section-aligned chunks for one document."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be >= 0 and smaller than chunk_size")

    chunks: list[TextChunk] = []
    chunk_index = 0
    pages_with_text = 0
    pages_skipped = 0
    active_section: str | None = None

    for page in extracted.pages:
        if page.is_empty or not page.text:
            pages_skipped += 1
            continue
        pages_with_text += 1

        for segment_start, segment_end, section_name in _page_segments(
            page.text, page.headings, active_section
        ):
            segment_text = page.text[segment_start:segment_end]
            if not segment_text.strip():
                continue
            for start, end in _split_page_text(segment_text, chunk_size, chunk_overlap):
                trimmed_start, trimmed_end, chunk_text = _trim_span(segment_text, start, end)
                if not chunk_text:
                    continue

                absolute_start = segment_start + trimmed_start
                absolute_end = segment_start + trimmed_end
                chunk_id = f"{extracted.document_id}-p{page.page_number:04d}-c{chunk_index:04d}"
                chunks.append(
                    TextChunk(
                        document_id=extracted.document_id,
                        document_name=extracted.document_name,
                        page_number=page.page_number,
                        chunk_id=chunk_id,
                        chunk_text=chunk_text,
                        section_name=section_name,
                        chunk_index=chunk_index,
                        char_start=absolute_start,
                        char_end=absolute_end,
                        subject=extracted.subject,
                        chapter=extracted.chapter,
                        citation=format_citation(
                            extracted.document_name, page.page_number, section_name
                        ),
                    )
                )
                chunk_index += 1

        if page.headings:
            active_section = page.headings[-1].text

    if not chunks:
        raise EmptyDocumentError("No chunkable text was found in the document.")

    logger.info(
        "Chunked %s into %s chunks across %s text pages (%s pages skipped)",
        extracted.document_name,
        len(chunks),
        pages_with_text,
        pages_skipped,
    )
    return ChunkingResult(
        chunks=tuple(chunks),
        pages_with_text=pages_with_text,
        pages_skipped=pages_skipped,
        sections=tuple(extracted.sections),
    )
