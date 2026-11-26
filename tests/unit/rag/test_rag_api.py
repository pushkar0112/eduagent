"""RAG API tests: retrieval, citations, insufficiency, isolation, validation."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from tests.conftest import TEST_TEACHER_KEY

AUTH = {"X-Teacher-API-Key": TEST_TEACHER_KEY}


def _upload(
    client: TestClient,
    path: Path,
    *,
    filename: str | None = None,
    subject: str | None = None,
) -> dict[str, object]:
    data = {"subject": subject} if subject else None
    response = client.post(
        "/api/documents/upload",
        headers=AUTH,
        files={
            "file": (
                filename or path.name,
                path.read_bytes(),
                "application/pdf",
            )
        },
        data=data,
    )
    assert response.status_code in (200, 201), response.text
    return response.json()


def test_rag_endpoints_require_teacher_auth(rag_client: TestClient) -> None:
    assert rag_client.post("/api/rag/retrieve", json={"query": "OSPF"}).status_code == 401
    assert rag_client.post("/api/rag/ask", json={"query": "OSPF"}).status_code == 401


def test_retrieve_relevant_question_returns_exact_citation(
    rag_client: TestClient, networks_pdf_copy: Path
) -> None:
    _upload(rag_client, networks_pdf_copy, subject="Computer Networks")

    response = rag_client.post(
        "/api/rag/retrieve",
        headers=AUTH,
        json={
            "query": "What algorithm does OSPF use to compute shortest paths?",
            "top_k": 4,
            "min_score": 0.1,
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["sufficient_evidence"] is True
    assert body["passages"]
    best = body["passages"][0]
    assert best["document_name"] == "Computer_Networks_Chapter.pdf"
    assert best["page_number"] == 3
    assert best["section_name"] == "2.3 Link State Routing"
    assert best["citation"] == (
        "[Source: Computer_Networks_Chapter.pdf, Page 3, Section: 2.3 Link State Routing]"
    )
    assert best["citation"] in body["citation_strings"]
    assert body["citations"][0]["chunk_id"] == best["chunk_id"]


def test_ask_returns_verbatim_grounded_extract(
    rag_client: TestClient, networks_pdf_copy: Path
) -> None:
    _upload(rag_client, networks_pdf_copy)

    response = rag_client.post(
        "/api/rag/ask",
        headers=AUTH,
        json={
            "query": "What algorithm does OSPF use to compute shortest paths?",
            "top_k": 3,
            "min_score": 0.1,
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["sufficient_evidence"] is True
    assert body["answer_type"] == "extractive_grounded_extract"
    assert body["answer"]
    assert "Dijkstra" in body["answer"]
    assert "[Source: Computer_Networks_Chapter.pdf, Page 3" in body["answer"]
    assert body["context"].startswith("[1] [Source:")


def test_irrelevant_question_is_insufficient_without_invented_citations(
    rag_client: TestClient, networks_pdf_copy: Path
) -> None:
    _upload(rag_client, networks_pdf_copy)

    response = rag_client.post(
        "/api/rag/ask",
        headers=AUTH,
        json={"query": "What is the boiling point of mercury?", "min_score": 0.2},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["sufficient_evidence"] is False
    assert body["answer"] is None
    assert body["citations"] == []
    assert body["citation_strings"] == []
    assert body["passages"] == []
    assert body["context"].startswith("INSUFFICIENT_EVIDENCE")
    assert "Source:" not in body["context"]


def test_multiple_pages_produce_multiple_citations(
    rag_client: TestClient, networks_pdf_copy: Path
) -> None:
    _upload(rag_client, networks_pdf_copy)

    response = rag_client.post(
        "/api/rag/retrieve",
        headers=AUTH,
        json={
            "query": "How does OSPF routing choose paths, and what port does DNS use?",
            "top_k": 6,
            "min_score": 0.1,
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    pages = {passage["page_number"] for passage in body["passages"]}
    assert {3, 5} <= pages
    citations = " ".join(body["citation_strings"])
    assert "Page 3" in citations
    assert "Page 5" in citations


def test_document_isolation_via_api(
    rag_client: TestClient, networks_pdf_copy: Path, data_structures_pdf_copy: Path
) -> None:
    networks = _upload(rag_client, networks_pdf_copy)
    structures = _upload(rag_client, data_structures_pdf_copy)

    wrong = rag_client.post(
        "/api/rag/retrieve",
        headers=AUTH,
        json={
            "query": "What is a binary search tree?",
            "document_id": networks["id"],
            "min_score": 0.15,
        },
    )
    assert wrong.status_code == 200
    assert wrong.json()["sufficient_evidence"] is False
    assert wrong.json()["passages"] == []

    right = rag_client.post(
        "/api/rag/retrieve",
        headers=AUTH,
        json={
            "query": "What is a binary search tree?",
            "document_id": structures["id"],
            "min_score": 0.1,
        },
    )
    assert right.status_code == 200
    body = right.json()
    assert body["sufficient_evidence"] is True
    assert all(passage["document_id"] == structures["id"] for passage in body["passages"])
    assert all(
        passage["document_name"] == "Data_Structures_Chapter.pdf" for passage in body["passages"]
    )


def test_metadata_filter_is_applied(rag_client: TestClient, networks_pdf_copy: Path) -> None:
    _upload(rag_client, networks_pdf_copy, subject="Computer Networks")

    matching = rag_client.post(
        "/api/rag/retrieve",
        headers=AUTH,
        json={
            "query": "What is OSPF?",
            "filters": {"subject": "Computer Networks"},
            "min_score": 0.1,
        },
    )
    assert matching.status_code == 200
    assert matching.json()["sufficient_evidence"] is True

    missing = rag_client.post(
        "/api/rag/retrieve",
        headers=AUTH,
        json={
            "query": "What is OSPF?",
            "filters": {"subject": "Biology"},
            "min_score": 0.1,
        },
    )
    assert missing.status_code == 200
    assert missing.json()["sufficient_evidence"] is False


def test_unknown_document_returns_404(rag_client: TestClient) -> None:
    response = rag_client.post(
        "/api/rag/retrieve",
        headers=AUTH,
        json={"query": "What is OSPF?", "document_id": "does-not-exist"},
    )
    assert response.status_code == 404


def test_no_documents_returns_insufficient_evidence(rag_client: TestClient) -> None:
    response = rag_client.post("/api/rag/ask", headers=AUTH, json={"query": "What is OSPF?"})
    assert response.status_code == 200
    body = response.json()
    assert body["sufficient_evidence"] is False
    assert body["answer"] is None
    assert "No indexed documents" in body["reason"]


def test_invalid_request_payloads_are_rejected(rag_client: TestClient) -> None:
    assert rag_client.post("/api/rag/retrieve", headers=AUTH, json={"query": ""}).status_code == 422
    assert (
        rag_client.post(
            "/api/rag/retrieve", headers=AUTH, json={"query": "x", "top_k": 0}
        ).status_code
        == 422
    )
    assert (
        rag_client.post(
            "/api/rag/retrieve", headers=AUTH, json={"query": "x", "min_score": 2}
        ).status_code
        == 422
    )
