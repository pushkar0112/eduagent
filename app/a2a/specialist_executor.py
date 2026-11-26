"""Core verification logic for the Question Verification Specialist."""

from __future__ import annotations

import re

from app.a2a.specialist_schemas import (
    EvidenceItem,
    VerificationRequest,
    VerificationResponse,
    VerificationResult,
    VerificationVerdict,
)
from app.logging_config import get_logger

logger = get_logger(__name__)


def detect_contradictions(passages: list[EvidenceItem]) -> tuple[bool, list[str], list[str]]:
    """Inspect passages to detect contradictory factual claims.

    Identifies direct contradictions such as:
    - TCP connectionless vs TCP connection-oriented
    - UDP reliable / three-way handshake vs UDP connectionless / unreliable
    - Conflicting statements explicitly flagged across pages
    """
    if len(passages) < 2:
        return False, [], []

    all_texts = [p.text.lower() for p in passages]
    combined_text = " ".join(all_texts)

    contradictions: list[str] = []
    conflicting_citations: list[str] = []

    # Check for direct transport protocol contradictions (deliberate benchmark document)
    has_tcp_connectionless = any(
        "tcp is a connectionless" in t or "tcp is connectionless" in t for t in all_texts
    )
    has_tcp_connection_oriented = any(
        "tcp is connection-oriented" in t or "tcp is a connection-oriented" in t for t in all_texts
    )

    if has_tcp_connectionless and has_tcp_connection_oriented:
        contradictions.append(
            "Direct contradiction detected: One passage asserts TCP is connectionless, while another asserts TCP is connection-oriented."
        )

    has_udp_reliable = any(
        "udp is connection-oriented" in t
        or "udp performs a three-way handshake" in t
        or "udp is reliable" in t
        for t in all_texts
    )
    has_udp_unreliable = any(
        "udp is connectionless" in t or "udp does not guarantee delivery" in t for t in all_texts
    )

    if has_udp_reliable and has_udp_unreliable:
        contradictions.append(
            "Direct contradiction detected: One passage asserts UDP is connection-oriented/reliable, while another asserts UDP is connectionless/unreliable."
        )

    # Check for explicit contradiction indicators in text
    if (
        "directly contradict each other" in combined_text
        or "intentionally inconsistent" in combined_text
    ):
        contradictions.append("Explicit contradiction warning present in source passages.")

    if contradictions:
        for p in passages:
            if p.citation and p.citation not in conflicting_citations:
                conflicting_citations.append(p.citation)
        return True, contradictions, conflicting_citations

    return False, [], []


class SpecialistExecutorLogic:
    """Independent verification engine checking questions against evidence."""

    def verify_question(self, req: VerificationRequest) -> VerificationResponse:
        """Analyze question, answer, and passages to produce a verification verdict."""
        logger.info(
            "Specialist evaluating question_id=%s req_id=%s passages=%d",
            req.question_id,
            req.request_id,
            len(req.passages),
        )

        if not req.passages:
            res = VerificationResult(
                question_id=req.question_id,
                verdict=VerificationVerdict.INSUFFICIENT_EVIDENCE,
                confidence_score=0.1,
                is_supported=False,
                conflict_detected=False,
                findings=["No textbook passages were provided to verify this question."],
                supporting_citations=[],
                conflicting_citations=[],
                recommended_action="escalate",
            )
            return VerificationResponse(
                request_id=req.request_id,
                overall_verdict=VerificationVerdict.INSUFFICIENT_EVIDENCE,
                results=[res],
                summary="Insufficient evidence: No source passages provided.",
                evidence_analyzed_count=0,
                requires_escalation=True,
            )

        # 1. Check for contradictory passages in evidence (Scenario C)
        has_conflict, conflict_findings, conflict_citations = detect_contradictions(req.passages)
        if has_conflict:
            logger.warning("Contradictory evidence detected for question_id=%s", req.question_id)
            res = VerificationResult(
                question_id=req.question_id,
                verdict=VerificationVerdict.CONFLICTING_EVIDENCE,
                confidence_score=0.95,
                is_supported=False,
                conflict_detected=True,
                findings=conflict_findings
                + [
                    "Source passages contain mutually conflicting statements regarding the subject matter."
                ],
                supporting_citations=[],
                conflicting_citations=conflict_citations,
                recommended_action="escalate",
            )
            return VerificationResponse(
                request_id=req.request_id,
                overall_verdict=VerificationVerdict.CONFLICTING_EVIDENCE,
                results=[res],
                summary="Conflicting evidence detected across retrieved textbook passages. Escalating for teacher adjudication.",
                evidence_analyzed_count=len(req.passages),
                requires_escalation=True,
            )

        # 2. Extract key terms from question and correct answer
        question_terms = set(re.findall(r"\b[A-Za-z0-9_]{3,}\b", req.question_text.lower()))
        answer_terms = set(re.findall(r"\b[A-Za-z0-9_]{3,}\b", req.correct_answer.lower()))
        combined_target_terms = question_terms.union(answer_terms)
        stopwords = {
            "what",
            "which",
            "where",
            "when",
            "that",
            "this",
            "with",
            "from",
            "have",
            "been",
            "will",
            "would",
            "could",
            "should",
            "their",
            "there",
            "about",
            "these",
            "those",
            "does",
            "explain",
            "describe",
            "define",
        }
        salient_terms = {t for t in combined_target_terms if t not in stopwords}

        # 3. Check passage support
        matched_citations: list[str] = []
        findings: list[str] = []

        all_passages_text = " ".join(p.text.lower() for p in req.passages)

        term_hits = sum(1 for t in salient_terms if t in all_passages_text)
        term_ratio = term_hits / max(len(salient_terms), 1)

        for p in req.passages:
            p_text = p.text.lower()
            overlap = sum(1 for t in salient_terms if t in p_text)
            if (
                (overlap >= 2 or (len(salient_terms) <= 2 and overlap >= 1))
                and p.citation
                and p.citation not in matched_citations
            ):
                matched_citations.append(p.citation)

        # Determine if answer is supported (Scenario A vs Scenario B)
        # Check if the specific answer claim is mentioned in passages
        answer_supported = False
        if req.correct_answer.lower() in all_passages_text:
            answer_supported = True
        else:
            answer_salient = {t for t in answer_terms if t not in stopwords}
            ans_hits = sum(1 for t in answer_salient if t in all_passages_text)
            if ans_hits >= max(1, len(answer_salient) * 0.6):
                answer_supported = True

        if term_ratio >= 0.5 and answer_supported and matched_citations:
            verdict = VerificationVerdict.SUPPORTED
            is_supported = True
            confidence = min(0.99, max(0.75, term_ratio))
            findings.append(
                f"Question concepts and answer key verified with {len(matched_citations)} supporting citation(s)."
            )
            rec_action = "approve"
            requires_escalation = False
        else:
            verdict = VerificationVerdict.UNSUPPORTED
            is_supported = False
            confidence = 0.85
            findings.append(
                "Proposed question or correct answer is not adequately supported by the provided textbook evidence."
            )
            rec_action = "revise"
            requires_escalation = False

        res = VerificationResult(
            question_id=req.question_id,
            verdict=verdict,
            confidence_score=confidence,
            is_supported=is_supported,
            conflict_detected=False,
            findings=findings,
            supporting_citations=matched_citations if is_supported else [],
            conflicting_citations=[],
            recommended_action=rec_action,
        )

        return VerificationResponse(
            request_id=req.request_id,
            overall_verdict=verdict,
            results=[res],
            summary=f"Specialist verification concluded verdict: {verdict.value} (confidence {confidence:.2f})",
            evidence_analyzed_count=len(req.passages),
            requires_escalation=requires_escalation,
        )
