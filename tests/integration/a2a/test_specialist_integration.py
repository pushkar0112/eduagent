"""Integration tests for the A2A Question Verification Specialist."""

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
def specialist_client() -> SpecialistClient:
    app = create_specialist_app(base_url="http://specialist-test")
    transport = httpx.ASGITransport(app=app)
    custom_httpx = httpx.AsyncClient(transport=transport, base_url="http://specialist-test")
    return SpecialistClient(base_url="http://specialist-test", httpx_client=custom_httpx)


@pytest.mark.asyncio
async def test_specialist_server_endpoints(specialist_client: SpecialistClient) -> None:
    """Verify health and agent card discovery endpoints."""
    # Health endpoint
    resp = await specialist_client._custom_httpx.get("http://specialist-test/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "healthy"
    assert data["a2a_version"] == "1.0"

    # Agent card spec path
    card_spec = await specialist_client._custom_httpx.get(
        "http://specialist-test/.well-known/agent-card.json"
    )
    assert card_spec.status_code == 200
    assert card_spec.json()["name"] == "Question Verification Specialist"

    # Agent card alias path
    card_alias = await specialist_client._custom_httpx.get(
        "http://specialist-test/.well-known/agent.json"
    )
    assert card_alias.status_code == 200
    assert card_alias.json()["name"] == "Question Verification Specialist"


@pytest.mark.asyncio
async def test_specialist_all_three_scenarios(specialist_client: SpecialistClient) -> None:
    """Verify Scenarios A, B, and C over full A2A JSON-RPC interface."""
    # Scenario A: Supported
    req_a = VerificationRequest(
        request_id="integ-scenario-a",
        question_id="QA",
        question_text="What algorithm does OSPF use?",
        correct_answer="Dijkstra algorithm",
        passages=[
            EvidenceItem(
                chunk_id="c1",
                text="OSPF is an interior gateway protocol that uses Dijkstra algorithm.",
                citation="[Doc Page 1]",
            )
        ],
    )
    res_a = await specialist_client.verify_question(req_a)
    assert res_a.overall_verdict == VerificationVerdict.SUPPORTED
    assert res_a.results[0].is_supported is True

    # Scenario B: Unsupported
    req_b = VerificationRequest(
        request_id="integ-scenario-b",
        question_id="QB",
        question_text="Describe photon teleportation in vacuum tubes.",
        correct_answer="Vacuum tubes teleport photons instantaneously.",
        passages=[
            EvidenceItem(
                chunk_id="c2",
                text="Vacuum tubes thermionically emit electrons.",
                citation="[Physics Page 3]",
            )
        ],
    )
    res_b = await specialist_client.verify_question(req_b)
    assert res_b.overall_verdict == VerificationVerdict.UNSUPPORTED
    assert res_b.results[0].is_supported is False

    # Scenario C: Conflicting
    req_c = VerificationRequest(
        request_id="integ-scenario-c",
        question_id="QC",
        question_text="Is TCP connectionless?",
        correct_answer="TCP is connection-oriented.",
        passages=[
            EvidenceItem(
                chunk_id="c3",
                text="Statement Set A: TCP is a connectionless protocol that does not guarantee delivery.",
                citation="[Page 1]",
            ),
            EvidenceItem(
                chunk_id="c4",
                text="Statement Set B: TCP is connection-oriented and provides reliable delivery.",
                citation="[Page 2]",
            ),
        ],
    )
    res_c = await specialist_client.verify_question(req_c)
    assert res_c.overall_verdict == VerificationVerdict.CONFLICTING_EVIDENCE
    assert res_c.requires_escalation is True
    assert res_c.results[0].conflict_detected is True
