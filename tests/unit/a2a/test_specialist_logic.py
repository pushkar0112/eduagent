"""Unit tests for A2A schemas, agent card generation, and specialist verification logic."""

from __future__ import annotations

from app.a2a.specialist_agent import (
    SPECIALIST_AGENT_NAME,
    SPECIALIST_SKILL_ID,
    create_specialist_agent_card,
)
from app.a2a.specialist_executor import SpecialistExecutorLogic, detect_contradictions
from app.a2a.specialist_schemas import (
    EvidenceItem,
    VerificationRequest,
    VerificationVerdict,
)


def test_agent_card_structure() -> None:
    """Verify that create_specialist_agent_card produces a valid, spec-compliant card."""
    card = create_specialist_agent_card("http://127.0.0.1:9000")
    assert card.name == SPECIALIST_AGENT_NAME
    assert card.version == "1.0.0"
    assert len(card.skills) == 1
    assert card.skills[0].id == SPECIALIST_SKILL_ID
    assert card.skills[0].tags == ["academic", "quiz", "verification", "rag", "fact-checking"]
    assert len(card.supported_interfaces) == 1
    assert card.supported_interfaces[0].url == "http://127.0.0.1:9000/rpc"
    assert card.supported_interfaces[0].protocol_binding == "JSONRPC"
    assert card.supported_interfaces[0].protocol_version == "1.0"


def test_detect_contradictions_on_transport_protocols() -> None:
    """Verify contradiction detection on mutually conflicting transport protocol claims."""
    passages = [
        EvidenceItem(
            chunk_id="1",
            text="According to Statement Set A, TCP is a connectionless protocol that does not guarantee delivery.",
            citation="[Doc Page 1]",
        ),
        EvidenceItem(
            chunk_id="2",
            text="According to Statement Set B, TCP is connection-oriented and provides reliable, ordered delivery.",
            citation="[Doc Page 2]",
        ),
    ]
    has_conflict, findings, citations = detect_contradictions(passages)
    assert has_conflict is True
    assert len(findings) >= 1
    assert any("TCP" in f for f in findings)
    assert "[Doc Page 1]" in citations
    assert "[Doc Page 2]" in citations


def test_detect_contradictions_none_on_consistent_passages() -> None:
    """Verify consistent passages do not trigger contradiction flags."""
    passages = [
        EvidenceItem(
            chunk_id="1",
            text="OSPF is an interior gateway protocol based on Dijkstra algorithm.",
            citation="[Net Page 10]",
        ),
        EvidenceItem(
            chunk_id="2",
            text="Routers in an OSPF area exchange link-state advertisements to build topological databases.",
            citation="[Net Page 11]",
        ),
    ]
    has_conflict, findings, citations = detect_contradictions(passages)
    assert has_conflict is False
    assert findings == []
    assert citations == []


def test_specialist_executor_scenario_a_supported() -> None:
    """Scenario A: Question and correct answer are supported by evidence."""
    logic = SpecialistExecutorLogic()
    req = VerificationRequest(
        request_id="test-sup",
        question_id="Q1",
        question_text="What algorithm does OSPF use to calculate shortest paths?",
        correct_answer="Dijkstra algorithm",
        passages=[
            EvidenceItem(
                chunk_id="c1",
                text="OSPF is a link-state routing protocol that utilizes the Dijkstra shortest path algorithm.",
                citation="[Page 4]",
            )
        ],
        citations=["[Page 4]"],
    )
    resp = logic.verify_question(req)
    assert resp.overall_verdict == VerificationVerdict.SUPPORTED
    assert resp.requires_escalation is False
    assert len(resp.results) == 1
    assert resp.results[0].is_supported is True
    assert resp.results[0].conflict_detected is False
    assert "[Page 4]" in resp.results[0].supporting_citations


def test_specialist_executor_scenario_b_unsupported() -> None:
    """Scenario B: Question or answer is not grounded in provided evidence."""
    logic = SpecialistExecutorLogic()
    req = VerificationRequest(
        request_id="test-unsup",
        question_id="Q2",
        question_text="Explain the operation of the quantum entanglement bus in ENIAC.",
        correct_answer="ENIAC relied on superconducting Josephson junctions.",
        passages=[
            EvidenceItem(
                chunk_id="c1",
                text="ENIAC was built using 18,000 vacuum tubes and patch cables.",
                citation="[History Page 2]",
            )
        ],
        citations=["[History Page 2]"],
    )
    resp = logic.verify_question(req)
    assert resp.overall_verdict == VerificationVerdict.UNSUPPORTED
    assert resp.requires_escalation is False
    assert resp.results[0].is_supported is False
    assert resp.results[0].recommended_action == "revise"


def test_specialist_executor_scenario_c_conflict() -> None:
    """Scenario C: Evidence contains direct contradiction, requiring escalation."""
    logic = SpecialistExecutorLogic()
    req = VerificationRequest(
        request_id="test-conflict",
        question_id="Q3",
        question_text="Is TCP reliable?",
        correct_answer="TCP is reliable and connection-oriented.",
        passages=[
            EvidenceItem(
                chunk_id="c1",
                text="Statement Set A: TCP is a connectionless protocol without reliability.",
                citation="[Page 1]",
            ),
            EvidenceItem(
                chunk_id="c2",
                text="Statement Set B: TCP is connection-oriented and provides reliable delivery.",
                citation="[Page 2]",
            ),
        ],
        citations=["[Page 1]", "[Page 2]"],
    )
    resp = logic.verify_question(req)
    assert resp.overall_verdict == VerificationVerdict.CONFLICTING_EVIDENCE
    assert resp.requires_escalation is True
    assert resp.results[0].conflict_detected is True
    assert resp.results[0].recommended_action == "escalate"


def test_specialist_executor_insufficient_passages() -> None:
    """Empty passages return INSUFFICIENT_EVIDENCE with escalation required."""
    logic = SpecialistExecutorLogic()
    req = VerificationRequest(
        request_id="test-empty",
        question_id="Q4",
        question_text="What is a hash table?",
        correct_answer="A data structure mapping keys to values.",
        passages=[],
    )
    resp = logic.verify_question(req)
    assert resp.overall_verdict == VerificationVerdict.INSUFFICIENT_EVIDENCE
    assert resp.requires_escalation is True
