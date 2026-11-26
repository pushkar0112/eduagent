"""Unit tests for the A2A SpecialistClient with mock and transport fixtures."""

from __future__ import annotations

import httpx
import pytest

from app.a2a.specialist_client import SpecialistClient
from app.a2a.specialist_schemas import (
    EvidenceItem,
    VerificationRequest,
    VerificationVerdict,
)
from app.a2a.specialist_server import create_specialist_app


@pytest.fixture
def a2a_test_client() -> SpecialistClient:
    app = create_specialist_app(base_url="http://testserver")
    transport = httpx.ASGITransport(app=app)
    custom_httpx = httpx.AsyncClient(transport=transport, base_url="http://testserver")
    return SpecialistClient(base_url="http://testserver", httpx_client=custom_httpx)


@pytest.mark.asyncio
async def test_client_fetch_agent_card(a2a_test_client: SpecialistClient) -> None:
    """Client successfully fetches and parses the specialist's Agent Card."""
    card = await a2a_test_client.get_agent_card()
    assert card["name"] == "Question Verification Specialist"
    assert "skills" in card
    assert card["skills"][0]["id"] == "verify_academic_question"


@pytest.mark.asyncio
async def test_client_verify_question_supported(a2a_test_client: SpecialistClient) -> None:
    """Client performs full A2A JSON-RPC round-trip for supported question."""
    req = VerificationRequest(
        request_id="client-test-1",
        question_id="Q1",
        question_text="What is Dijkstra algorithm used for in routing?",
        correct_answer="Computing the shortest paths between nodes in a graph.",
        passages=[
            EvidenceItem(
                chunk_id="c1",
                text="Dijkstra algorithm computes shortest paths from a source to all other nodes in weighted graphs.",
                citation="[Algo Page 1]",
            )
        ],
    )
    resp = await a2a_test_client.verify_question(req)
    assert resp.overall_verdict == VerificationVerdict.SUPPORTED
    assert resp.results[0].is_supported is True
    assert resp.requires_escalation is False


@pytest.mark.asyncio
async def test_client_connection_failure_fails_safe() -> None:
    """Client never silently approves when service is unavailable; it escalates."""
    unreachable_client = SpecialistClient(base_url="http://127.0.0.1:59999", timeout_seconds=1.0)
    req = VerificationRequest(
        request_id="unreachable-test",
        question_id="Q1",
        question_text="Sample question",
        correct_answer="Sample answer",
        passages=[EvidenceItem(text="Some text", citation="[P1]")],
    )
    resp = await unreachable_client.verify_question(req)
    assert resp.requires_escalation is True
    assert resp.overall_verdict == VerificationVerdict.INSUFFICIENT_EVIDENCE
    assert "failure" in resp.summary.lower()
