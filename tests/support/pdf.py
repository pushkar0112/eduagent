"""Helpers for generating small synthetic PDFs in tests."""

from __future__ import annotations

from pathlib import Path

import pymupdf


def make_text_pdf(
    path: Path,
    pages: list[str],
    *,
    title: str = "Test Document",
    author: str = "EduAgent Tests",
) -> Path:
    """Create a PDF where each list item is one page."""
    path.parent.mkdir(parents=True, exist_ok=True)
    document = pymupdf.open()
    for index, text in enumerate(pages, start=1):
        page = document.new_page(width=595, height=842)
        page.insert_text((60, 70), f"Page {index}", fontsize=10, fontname="helv")
        page.insert_textbox(
            pymupdf.Rect(60, 95, 535, 780),
            text,
            fontsize=11,
            fontname="helv",
            lineheight=1.4,
        )
    document.set_metadata({"title": title, "author": author})
    document.save(path)
    document.close()
    return path


def make_encrypted_pdf(path: Path, *, password: str = "secret") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((60, 70), "Encrypted content", fontsize=12)
    document.save(
        path,
        encryption=pymupdf.PDF_ENCRYPT_AES_256,
        owner_pw="owner-password",
        user_pw=password,
    )
    document.close()
    return path


def make_image_only_pdf(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    document = pymupdf.open()
    page = document.new_page(width=300, height=300)
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 40, 40), False)
    pixmap.set_rect(pixmap.irect, (40, 120, 200))
    page.insert_image(pymupdf.Rect(50, 50, 250, 250), pixmap=pixmap)
    document.save(path)
    document.close()
    return path


def make_empty_pdf(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    document = pymupdf.open()
    document.new_page()
    document.save(path)
    document.close()
    return path
