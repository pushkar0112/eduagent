"""PDF validation, extraction, metadata, hashing, and heading detection.

The extractor keeps one-based PDF page numbers and never renumbers pages. Empty
and image-only pages are recorded explicitly instead of being silently dropped.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

from app.logging_config import get_logger
from app.rag.errors import (
    EmptyDocumentError,
    EncryptedPDFError,
    FileTooLargeError,
    InvalidPDFError,
    UnsupportedFileTypeError,
)

logger = get_logger(__name__)

MIN_PAGE_TEXT_CHARS = 20
_HASH_BLOCK_SIZE = 1024 * 1024

_HEADING_PREFIX = re.compile(r"^(chapter|unit|section|part|module|topic)\b", re.IGNORECASE)
_NUMBERED_HEADING = re.compile(r"^\d+(?:\.\d+){0,3}\s+\S")
_ALLCAPS_HEADING = re.compile(r"^[A-Z][A-Z0-9 &'()\-:/]{3,70}$")
_PAGE_FOOTER = re.compile(r"^(?:page\s+)?\d+(?:\s*(?:of|/)\s*\d+)?$", re.IGNORECASE)


@dataclass(frozen=True)
class Heading:
    """A heading and its character offset within the normalized page text."""

    text: str
    offset: int


@dataclass(frozen=True)
class ExtractedPage:
    """One PDF page with its original one-based page number."""

    page_number: int
    text: str
    char_count: int
    is_empty: bool
    has_images: bool
    image_only: bool
    headings: tuple[Heading, ...] = ()
    extraction_error: str | None = None


@dataclass(frozen=True)
class ExtractedDocument:
    """A fully extracted PDF, ready for chunking."""

    document_id: str
    document_name: str
    source_path: Path
    sha256: str
    file_size_bytes: int
    page_count: int
    pages: tuple[ExtractedPage, ...]
    pdf_metadata: dict[str, str] = field(default_factory=dict)
    subject: str | None = None
    chapter: str | None = None
    empty_page_numbers: tuple[int, ...] = ()
    image_only_pages: tuple[int, ...] = ()

    @property
    def text_page_count(self) -> int:
        return sum(1 for page in self.pages if not page.is_empty)

    @property
    def sections(self) -> list[str]:
        seen: list[str] = []
        for page in self.pages:
            for heading in page.headings:
                if heading.text not in seen:
                    seen.append(heading.text)
        return seen


def compute_sha256(path: Path) -> str:
    """Compute a streaming SHA-256 hash for duplicate detection."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while block := handle.read(_HASH_BLOCK_SIZE):
            digest.update(block)
    return digest.hexdigest()


def validate_pdf_file(
    path: Path,
    *,
    original_filename: str | None = None,
    max_size_mb: int | None = None,
) -> None:
    """Validate extension, size, existence, and PDF magic bytes."""
    display_name = original_filename or path.name
    if Path(display_name).suffix.lower() != ".pdf":
        raise UnsupportedFileTypeError("Only PDF files are supported.")
    if not path.exists() or not path.is_file():
        raise InvalidPDFError("Uploaded file could not be found.")
    size = path.stat().st_size
    if size <= 0:
        raise InvalidPDFError("Uploaded PDF is empty.")
    if max_size_mb is not None and size > max_size_mb * 1024 * 1024:
        raise FileTooLargeError(f"PDF exceeds the {max_size_mb} MB upload limit.")

    with path.open("rb") as handle:
        header = handle.read(1024)
    if b"%PDF-" not in header:
        raise InvalidPDFError("File does not contain a valid PDF header.")


def _normalise_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.rstrip() for line in text.split("\n")]
    return "\n".join(lines).strip()


def _dominant_span_size(spans: list[dict]) -> float:
    weights: dict[float, int] = {}
    for span in spans:
        text = str(span.get("text", ""))
        if not text.strip():
            continue
        size = round(float(span.get("size", 0.0)) * 2) / 2
        weights[size] = weights.get(size, 0) + len(text)
    if not weights:
        return 0.0
    return max(weights.items(), key=lambda item: item[1])[0]


def _line_metrics(page: pymupdf.Page) -> list[tuple[str, float, bool]]:
    """Return (text, max font size, any bold span) for each text line."""
    try:
        page_dict = page.get_text("dict", sort=True)
    except Exception:  # pragma: no cover - defensive against damaged pages
        logger.warning("Could not read structured text for page %s", page.number + 1)
        return []

    metrics: list[tuple[str, float, bool]] = []
    for block in page_dict.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            spans = line.get("spans", [])
            text = "".join(str(span.get("text", "")) for span in spans).strip()
            if not text:
                continue
            max_size = max((float(span.get("size", 0.0)) for span in spans), default=0.0)
            bold = any(
                "bold" in str(span.get("font", "")).lower() or bool(int(span.get("flags", 0)) & 16)
                for span in spans
            )
            metrics.append((text, max_size, bold))
    return metrics


def _locate_heading(page_text: str, heading: str, cursor: int) -> int:
    index = page_text.find(heading, cursor)
    if index >= 0:
        return index
    # Fall back to the first 50 characters in case of trailing punctuation or
    # span joins that differ from the plain-text extraction.
    return page_text.find(heading[:50], cursor)


def detect_headings(page: pymupdf.Page, page_text: str) -> tuple[Heading, ...]:
    """Detect likely section headings using font size, weight, and patterns."""
    if not page_text:
        return ()

    metrics = _line_metrics(page)
    if not metrics:
        return ()

    try:
        page_dict = page.get_text("dict", sort=True)
        all_spans = [
            span
            for block in page_dict.get("blocks", [])
            if block.get("type") == 0
            for line in block.get("lines", [])
            for span in line.get("spans", [])
        ]
    except Exception:  # pragma: no cover - defensive
        all_spans = []
    body_size = _dominant_span_size(all_spans)

    headings: list[Heading] = []
    cursor = 0
    for text, max_size, bold in metrics:
        if len(text) < 3 or len(text) > 110:
            continue
        if _PAGE_FOOTER.match(text):
            continue
        if sum(char.isalpha() for char in text) < 3:
            continue

        pattern_match = bool(
            _HEADING_PREFIX.match(text)
            or _NUMBERED_HEADING.match(text)
            or _ALLCAPS_HEADING.match(text)
        )
        size_match = body_size > 0 and max_size >= body_size * 1.12
        bold_match = bold and body_size > 0 and max_size >= body_size * 0.95
        if not (pattern_match or size_match or bold_match):
            continue
        if text.endswith((".", ",", ";")) and not pattern_match:
            continue
        if len(text.split()) > 16 and not pattern_match:
            continue

        offset = _locate_heading(page_text, text, cursor)
        if offset < 0:
            continue
        cursor = offset + len(text)
        if any(existing.offset == offset for existing in headings):
            continue
        headings.append(Heading(text=text, offset=offset))

    headings.sort(key=lambda heading: heading.offset)
    return tuple(headings)


def _extract_pdf_metadata(document: pymupdf.Document) -> dict[str, str]:
    raw = document.metadata or {}
    metadata: dict[str, str] = {}
    for key in (
        "title",
        "author",
        "subject",
        "keywords",
        "creator",
        "producer",
        "creationDate",
        "modDate",
    ):
        value = raw.get(key)
        if value:
            metadata[key] = str(value)
    return metadata


def extract_pdf(
    path: Path,
    *,
    document_id: str,
    document_name: str,
    subject: str | None = None,
    chapter: str | None = None,
    max_size_mb: int | None = None,
) -> ExtractedDocument:
    """Extract text and page-level metadata from a PDF."""
    validate_pdf_file(path, original_filename=document_name, max_size_mb=max_size_mb)
    sha256 = compute_sha256(path)
    file_size = path.stat().st_size
    safe_name = Path(document_name.replace("\\", "/")).name

    try:
        document = pymupdf.open(path)
    except Exception as exc:
        raise InvalidPDFError("The uploaded file is not a readable PDF.") from exc

    try:
        if document.needs_pass:
            raise EncryptedPDFError(
                "Password-protected PDFs are not supported. Upload an unlocked copy."
            )
        if document.page_count <= 0:
            raise InvalidPDFError("PDF contains no pages.")

        pdf_metadata = _extract_pdf_metadata(document)
        pages: list[ExtractedPage] = []
        empty_pages: list[int] = []
        image_only_pages: list[int] = []

        for index, page in enumerate(document, start=1):
            extraction_error: str | None = None
            try:
                text = _normalise_text(page.get_text("text"))
            except Exception as exc:  # pragma: no cover - damaged page
                logger.warning("Text extraction failed on page %s: %s", index, exc)
                text = ""
                extraction_error = "Text extraction failed on this page."

            try:
                has_images = bool(page.get_images(full=True))
            except Exception:  # pragma: no cover - defensive
                has_images = False

            is_empty = len(text) < MIN_PAGE_TEXT_CHARS
            image_only = is_empty and has_images
            headings = detect_headings(page, text) if text else ()

            if is_empty:
                empty_pages.append(index)
                if image_only:
                    image_only_pages.append(index)

            pages.append(
                ExtractedPage(
                    page_number=index,
                    text=text,
                    char_count=len(text),
                    is_empty=is_empty,
                    has_images=has_images,
                    image_only=image_only,
                    headings=headings,
                    extraction_error=extraction_error,
                )
            )

        if not any(not page.is_empty for page in pages):
            raise EmptyDocumentError(
                "No extractable text found. The PDF may contain only scanned images; "
                "OCR is not supported in this phase."
            )

        logger.info(
            "Extracted %s pages (%s with text, empty=%s, image_only=%s) from %s",
            len(pages),
            sum(1 for page in pages if not page.is_empty),
            empty_pages,
            image_only_pages,
            safe_name,
        )
        return ExtractedDocument(
            document_id=document_id,
            document_name=safe_name,
            source_path=path,
            sha256=sha256,
            file_size_bytes=file_size,
            page_count=len(pages),
            pages=tuple(pages),
            pdf_metadata=pdf_metadata,
            subject=subject,
            chapter=chapter,
            empty_page_numbers=tuple(empty_pages),
            image_only_pages=tuple(image_only_pages),
        )
    finally:
        document.close()
