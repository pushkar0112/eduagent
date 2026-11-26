"""PDF ingestion, metadata, hashing, and edge-case tests."""

from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest

from app.rag.errors import (
    EmptyDocumentError,
    EncryptedPDFError,
    FileTooLargeError,
    InvalidPDFError,
    UnsupportedFileTypeError,
)
from app.rag.ingestion import compute_sha256, extract_pdf, validate_pdf_file
from tests.support.pdf import (
    make_empty_pdf,
    make_encrypted_pdf,
    make_image_only_pdf,
    make_text_pdf,
)


def test_extraction_preserves_page_numbers(tmp_path: Path) -> None:
    path = make_text_pdf(
        tmp_path / "three_pages.pdf",
        [
            "Chapter 1 introduces computer networks and their basic components.",
            "Chapter 2 explains the transport layer and reliable delivery.",
            "Chapter 3 discusses routing algorithms and forwarding tables.",
        ],
    )
    extracted = extract_pdf(path, document_id="doc-1", document_name=path.name)

    assert extracted.page_count == 3
    assert [page.page_number for page in extracted.pages] == [1, 2, 3]
    assert "computer networks" in extracted.pages[0].text
    assert "transport layer" in extracted.pages[1].text
    assert "routing algorithms" in extracted.pages[2].text
    assert extracted.sha256 == compute_sha256(path)
    assert extracted.file_size_bytes == path.stat().st_size


def test_pdf_metadata_is_captured(tmp_path: Path) -> None:
    path = make_text_pdf(
        tmp_path / "metadata.pdf",
        ["A sufficiently long page of content for metadata extraction."],
        title="Networks Notes",
        author="Instructor",
    )
    extracted = extract_pdf(path, document_id="doc-2", document_name=path.name)
    assert extracted.pdf_metadata["title"] == "Networks Notes"
    assert extracted.pdf_metadata["author"] == "Instructor"


def test_empty_and_image_only_pages_are_flagged(tmp_path: Path) -> None:
    path = tmp_path / "mixed.pdf"
    document = pymupdf.open()
    page_one = document.new_page()
    page_one.insert_text((60, 70), "This page has real extractable text content.", fontsize=12)
    document.new_page()  # genuinely empty page
    image_page = document.new_page()
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 30, 30), False)
    pixmap.set_rect(pixmap.irect, (20, 120, 200))
    image_page.insert_image(pymupdf.Rect(60, 60, 300, 300), pixmap=pixmap)
    document.save(path)
    document.close()

    extracted = extract_pdf(path, document_id="doc-3", document_name=path.name)
    assert extracted.empty_page_numbers == (2, 3)
    assert extracted.image_only_pages == (3,)
    assert extracted.text_page_count == 1


def test_encrypted_pdf_is_rejected_cleanly(tmp_path: Path) -> None:
    path = make_encrypted_pdf(tmp_path / "encrypted.pdf")
    with pytest.raises(EncryptedPDFError, match="Password-protected"):
        extract_pdf(path, document_id="doc-4", document_name=path.name)


def test_malformed_pdf_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "malformed.pdf"
    path.write_bytes(b"this is not a pdf at all")
    with pytest.raises(InvalidPDFError, match="PDF header"):
        extract_pdf(path, document_id="doc-5", document_name=path.name)


def test_unsupported_extension_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "notes.txt"
    path.write_text("plain text", encoding="utf-8")
    with pytest.raises(UnsupportedFileTypeError):
        validate_pdf_file(path)


def test_file_size_limit_is_enforced(tmp_path: Path) -> None:
    path = make_text_pdf(tmp_path / "large.pdf", ["Some content for the size check."])
    with pytest.raises(FileTooLargeError):
        validate_pdf_file(path, max_size_mb=0)


def test_image_only_document_has_no_extractable_text(tmp_path: Path) -> None:
    path = make_image_only_pdf(tmp_path / "image_only.pdf")
    with pytest.raises(EmptyDocumentError):
        extract_pdf(path, document_id="doc-6", document_name=path.name)


def test_blank_document_has_no_extractable_text(tmp_path: Path) -> None:
    path = make_empty_pdf(tmp_path / "blank.pdf")
    with pytest.raises(EmptyDocumentError):
        extract_pdf(path, document_id="doc-7", document_name=path.name)


def test_hash_is_stable_for_identical_bytes(tmp_path: Path) -> None:
    first = make_text_pdf(tmp_path / "first.pdf", ["Identical content for hashing."])
    second = tmp_path / "second.pdf"
    second.write_bytes(first.read_bytes())
    assert compute_sha256(first) == compute_sha256(second)
