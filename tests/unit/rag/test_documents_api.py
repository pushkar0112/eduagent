"""Document API tests: auth, validation, upload, list, detail, delete."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.rag.vector_store import ChromaVectorStore
from tests.conftest import TEST_TEACHER_KEY
from tests.support.pdf import make_empty_pdf, make_encrypted_pdf, make_text_pdf

AUTH = {"X-Teacher-API-Key": TEST_TEACHER_KEY}


def _pdf_bytes(path: Path) -> bytes:
    return path.read_bytes()


def test_document_endpoints_require_teacher_auth(rag_client: TestClient) -> None:
    assert rag_client.get("/api/documents").status_code == 401
    assert rag_client.get("/api/documents/anything").status_code == 401
    assert rag_client.delete("/api/documents/anything").status_code == 401
    response = rag_client.post(
        "/api/documents/upload",
        files={"file": ("notes.pdf", b"%PDF-1.7\n", "application/pdf")},
    )
    assert response.status_code == 401


def test_bearer_token_also_authorizes(rag_client: TestClient) -> None:
    response = rag_client.get(
        "/api/documents", headers={"Authorization": f"Bearer {TEST_TEACHER_KEY}"}
    )
    assert response.status_code == 200


def test_upload_list_detail_and_delete(
    rag_client: TestClient,
    networks_pdf_copy: Path,
    vector_store: ChromaVectorStore,
) -> None:
    response = rag_client.post(
        "/api/documents/upload",
        headers=AUTH,
        files={
            "file": (
                "Computer_Networks_Chapter.pdf",
                _pdf_bytes(networks_pdf_copy),
                "application/pdf",
            )
        },
        data={"subject": "Computer Networks", "chapter": "Chapter 1"},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    document_id = body["id"]
    assert body["filename"] == "Computer_Networks_Chapter.pdf"
    assert body["status"] == "ready"
    assert body["page_count"] == 6
    assert body["chunk_count"] > 0
    assert body["duplicate"] is False
    assert "stored_path" not in body
    assert "sha256" not in body

    listing = rag_client.get("/api/documents", headers=AUTH)
    assert listing.status_code == 200
    assert listing.json()["total"] == 1
    assert listing.json()["documents"][0]["id"] == document_id

    detail = rag_client.get(f"/api/documents/{document_id}", headers=AUTH)
    assert detail.status_code == 200
    detail_body = detail.json()
    assert detail_body["subject"] == "Computer Networks"
    assert detail_body["chapter"] == "Chapter 1"
    assert detail_body["sections"]
    assert "2.3 Link State Routing" in detail_body["sections"]
    assert "stored_path" not in detail_body

    deleted = rag_client.delete(f"/api/documents/{document_id}", headers=AUTH)
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True
    assert deleted.json()["vectors_deleted"] == body["chunk_count"]
    assert vector_store.count() == 0

    missing = rag_client.get(f"/api/documents/{document_id}", headers=AUTH)
    assert missing.status_code == 404
    assert rag_client.delete(f"/api/documents/{document_id}", headers=AUTH).status_code == 404


def test_duplicate_upload_returns_200_and_same_document(
    rag_client: TestClient, networks_pdf_copy: Path
) -> None:
    payload = _pdf_bytes(networks_pdf_copy)
    first = rag_client.post(
        "/api/documents/upload",
        headers=AUTH,
        files={"file": ("networks.pdf", payload, "application/pdf")},
    )
    assert first.status_code == 201

    second = rag_client.post(
        "/api/documents/upload",
        headers=AUTH,
        files={"file": ("networks-copy.pdf", payload, "application/pdf")},
    )
    assert second.status_code == 200, second.text
    body = second.json()
    assert body["duplicate"] is True
    assert body["id"] == first.json()["id"]
    assert body["chunk_count"] == first.json()["chunk_count"]
    assert rag_client.get("/api/documents", headers=AUTH).json()["total"] == 1


def test_non_pdf_upload_is_rejected(rag_client: TestClient) -> None:
    response = rag_client.post(
        "/api/documents/upload",
        headers=AUTH,
        files={"file": ("notes.txt", b"plain text", "text/plain")},
    )
    assert response.status_code == 415


def test_malformed_pdf_is_rejected(rag_client: TestClient) -> None:
    response = rag_client.post(
        "/api/documents/upload",
        headers=AUTH,
        files={"file": ("broken.pdf", b"this is not a pdf", "application/pdf")},
    )
    assert response.status_code == 422


def test_empty_pdf_is_rejected(rag_client: TestClient) -> None:
    response = rag_client.post(
        "/api/documents/upload",
        headers=AUTH,
        files={"file": ("empty.pdf", b"", "application/pdf")},
    )
    assert response.status_code == 422


def test_pdf_without_extractable_text_is_rejected(rag_client: TestClient, tmp_path: Path) -> None:
    path = make_empty_pdf(tmp_path / "blank.pdf")
    response = rag_client.post(
        "/api/documents/upload",
        headers=AUTH,
        files={"file": ("blank.pdf", _pdf_bytes(path), "application/pdf")},
    )
    assert response.status_code == 422
    assert "No extractable text" in response.json()["error"]["message"]


def test_encrypted_pdf_is_rejected(rag_client: TestClient, tmp_path: Path) -> None:
    path = make_encrypted_pdf(tmp_path / "encrypted.pdf")
    response = rag_client.post(
        "/api/documents/upload",
        headers=AUTH,
        files={"file": ("encrypted.pdf", _pdf_bytes(path), "application/pdf")},
    )
    assert response.status_code == 422
    assert "Password-protected" in response.json()["error"]["message"]


def test_oversized_upload_is_rejected(
    rag_client: TestClient,
    networks_pdf_copy: Path,
    test_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(test_settings, "max_upload_mb", 0)
    response = rag_client.post(
        "/api/documents/upload",
        headers=AUTH,
        files={
            "file": (
                "networks.pdf",
                _pdf_bytes(networks_pdf_copy),
                "application/pdf",
            )
        },
    )
    assert response.status_code == 413


def test_upload_with_form_metadata_filters_chunks(rag_client: TestClient, tmp_path: Path) -> None:
    path = make_text_pdf(
        tmp_path / "short.pdf",
        ["Chapter 1 Networks\nA computer network connects devices using protocols."],
    )
    response = rag_client.post(
        "/api/documents/upload",
        headers=AUTH,
        files={"file": ("short.pdf", _pdf_bytes(path), "application/pdf")},
        data={"subject": "  Computer Networks  "},
    )
    assert response.status_code == 201
    assert response.json()["subject"] == "Computer Networks"
