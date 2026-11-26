"""Live verification script running both Main API and Specialist as real separate OS processes.

Demonstrates and records:
1. Main API process PID (port 8000).
2. Specialist process PID (port 9000).
3. Live HTTP Agent Card resolution on http://127.0.0.1:9000/.well-known/agent-card.json.
4. Live A2A JSON-RPC communication on http://127.0.0.1:9000/rpc for:
   - Scenario A (Supported OSPF question)
   - Scenario B (Unsupported question)
   - Scenario C (Conflicting evidence from sample documents)
5. Overwrites/regenerates evidence in evidence/a2a_exchange/ with real live process PIDs and timestamps.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

from app.a2a.specialist_client import SpecialistClient
from app.a2a.specialist_schemas import (
    EvidenceItem,
    VerificationRequest,
    VerificationVerdict,
)

EVIDENCE_DIR = Path("evidence/a2a_exchange")
EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)

API_PORT = 8000
SPECIALIST_PORT = 9000

API_URL = f"http://127.0.0.1:{API_PORT}"
SPECIALIST_URL = f"http://127.0.0.1:{SPECIALIST_PORT}"


def start_process(cmd: list[str]) -> subprocess.Popen:
    env = os.environ.copy()
    env["PYTHONPATH"] = "."
    return subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        text=True,
    )


def wait_for_url(url: str, timeout: float = 15.0) -> bool:
    start = time.time()
    while time.time() - start < timeout:
        try:
            r = httpx.get(url, timeout=1.0)
            if r.status_code == 200:
                return True
        except Exception:
            pass
        time.sleep(0.3)
    return False


async def run_audit():
    print("=== Phase 5 Separate-Process Verification Audit ===")
    t_start = datetime.now(UTC)

    # 1. Start Main API
    api_cmd = [
        sys.executable,
        "-m",
        "uvicorn",
        "app.main:app",
        "--host",
        "127.0.0.1",
        "--port",
        str(API_PORT),
    ]
    api_proc = start_process(api_cmd)
    print(f"Main API process launched. PID: {api_proc.pid}")

    # 2. Start Specialist
    spec_cmd = [
        sys.executable,
        "-m",
        "uvicorn",
        "app.a2a.specialist_server:create_specialist_app",
        "--host",
        "127.0.0.1",
        "--port",
        str(SPECIALIST_PORT),
        "--factory",
    ]
    spec_proc = start_process(spec_cmd)
    print(f"Specialist process launched. PID: {spec_proc.pid}")

    try:
        # Wait for both
        api_ready = wait_for_url(f"{API_URL}/api/health")
        spec_ready = wait_for_url(f"{SPECIALIST_URL}/health")
        assert api_ready, "Main API failed to start on port 8000"
        assert spec_ready, "Specialist server failed to start on port 9000"
        print("Both servers healthy and accepting connections.")

        client = SpecialistClient(base_url=SPECIALIST_URL)

        # 3. Discover Agent Card
        print(f"Fetching Agent Card from {SPECIALIST_URL}/.well-known/agent-card.json...")
        card = await client.get_agent_card()
        with open(EVIDENCE_DIR / "agent_card.json", "w") as f:
            json.dump(card, f, indent=2)
        print(f"Agent Card verified: {card.get('name')} (v{card.get('version')})")

        # 4. Scenario A: Supported
        print("Running Scenario A: Supported Question (OSPF)...")
        req_a = VerificationRequest(
            request_id="audit-scenario-a-supported",
            question_id="Q-OSPF-01",
            question_text="Which algorithm does OSPF use to compute shortest paths?",
            options=[
                "Dijkstra algorithm",
                "Bellman-Ford algorithm",
                "Distance vector logic",
                "Random walk",
            ],
            correct_answer="Dijkstra algorithm",
            passages=[
                EvidenceItem(
                    chunk_id="chunk-net-ospf",
                    text="OSPF is an interior gateway link-state routing protocol that utilizes Dijkstra algorithm to calculate shortest paths across network topologies.",
                    page_number=14,
                    section_name="OSPF Routing",
                    citation="[Computer Networks Chapter, Page 14]",
                )
            ],
            citations=["[Computer Networks Chapter, Page 14]"],
        )
        with open(EVIDENCE_DIR / "scenario_a_request.json", "w") as f:
            json.dump(req_a.model_dump(), f, indent=2)

        resp_a = await client.verify_question(req_a)
        with open(EVIDENCE_DIR / "scenario_a_response.json", "w") as f:
            json.dump(resp_a.model_dump(), f, indent=2)
        print(
            f"Scenario A Verdict: {resp_a.overall_verdict.value} (is_supported={resp_a.results[0].is_supported})"
        )
        assert resp_a.overall_verdict == VerificationVerdict.SUPPORTED

        # 5. Scenario B: Unsupported
        print("Running Scenario B: Unsupported Question (Unpresent knowledge)...")
        req_b = VerificationRequest(
            request_id="audit-scenario-b-unsupported",
            question_id="Q-QUANTUM-01",
            question_text="How many vacuum tubes are used in modern IBM quantum computers?",
            options=[
                "10,000 vacuum tubes",
                "5,000 vacuum tubes",
                "Zero",
                "100 valves",
            ],
            correct_answer="5,000 vacuum tubes",
            passages=[
                EvidenceItem(
                    chunk_id="chunk-eniac-01",
                    text="The historical ENIAC machine constructed in 1945 utilized 18,000 vacuum tubes.",
                    page_number=2,
                    section_name="Early Computing",
                    citation="[Insufficient Evidence Computing, Page 2]",
                )
            ],
            citations=["[Insufficient Evidence Computing, Page 2]"],
        )
        with open(EVIDENCE_DIR / "scenario_b_request.json", "w") as f:
            json.dump(req_b.model_dump(), f, indent=2)

        resp_b = await client.verify_question(req_b)
        with open(EVIDENCE_DIR / "scenario_b_response.json", "w") as f:
            json.dump(resp_b.model_dump(), f, indent=2)
        print(
            f"Scenario B Verdict: {resp_b.overall_verdict.value} (is_supported={resp_b.results[0].is_supported})"
        )
        assert resp_b.overall_verdict in (
            VerificationVerdict.UNSUPPORTED,
            VerificationVerdict.INSUFFICIENT_EVIDENCE,
        )

        # 6. Scenario C: Conflicting Evidence
        print("Running Scenario C: Conflicting Evidence (Contradictory TCP/UDP benchmark)...")
        req_c = VerificationRequest(
            request_id="audit-scenario-c-conflict",
            question_id="Q-CONFLICT-TCP",
            question_text="Is TCP a connection-oriented or connectionless protocol?",
            options=[
                "Connection-oriented",
                "Connectionless",
                "Both depending on document statement set",
                "Neither",
            ],
            correct_answer="TCP is connection-oriented.",
            passages=[
                EvidenceItem(
                    chunk_id="chunk-conf-p1",
                    text="According to Statement Set A, TCP is a connectionless protocol that does not guarantee delivery. Statement Set A also claims that UDP is connection-oriented and reliable.",
                    page_number=1,
                    section_name="Statement Set A",
                    citation="[Conflicting Statements: Transport Protocols, Page 1]",
                ),
                EvidenceItem(
                    chunk_id="chunk-conf-p2",
                    text="According to Statement Set B, TCP is connection-oriented and provides reliable, ordered delivery. Statement Set B also claims that UDP is connectionless. Statement Set A and Statement Set B directly contradict each other.",
                    page_number=2,
                    section_name="Statement Set B",
                    citation="[Conflicting Statements: Transport Protocols, Page 2]",
                ),
            ],
            citations=[
                "[Conflicting Statements: Transport Protocols, Page 1]",
                "[Conflicting Statements: Transport Protocols, Page 2]",
            ],
        )
        with open(EVIDENCE_DIR / "scenario_c_request.json", "w") as f:
            json.dump(req_c.model_dump(), f, indent=2)

        resp_c = await client.verify_question(req_c)
        with open(EVIDENCE_DIR / "scenario_c_response.json", "w") as f:
            json.dump(resp_c.model_dump(), f, indent=2)
        print(
            f"Scenario C Verdict: {resp_c.overall_verdict.value} (requires_escalation={resp_c.requires_escalation})"
        )
        assert resp_c.overall_verdict == VerificationVerdict.CONFLICTING_EVIDENCE
        assert resp_c.requires_escalation is True

        t_end = datetime.now(UTC)

        # 7. Write complete execution report
        report = {
            "audit_timestamp": datetime.now(UTC).isoformat(),
            "start_time": t_start.isoformat(),
            "completion_time": t_end.isoformat(),
            "duration_seconds": (t_end - t_start).total_seconds(),
            "processes": {
                "main_api": {
                    "pid": api_proc.pid,
                    "url": API_URL,
                    "health_status": "healthy",
                },
                "specialist": {
                    "pid": spec_proc.pid,
                    "url": SPECIALIST_URL,
                    "health_status": "healthy",
                    "agent_card_url": f"{SPECIALIST_URL}/.well-known/agent-card.json",
                    "rpc_url": f"{SPECIALIST_URL}/rpc",
                },
            },
            "agent_card": {
                "name": card.get("name"),
                "version": card.get("version"),
                "provider": card.get("provider", {}).get("organization"),
                "skills": [s.get("id") for s in card.get("skills", [])],
                "interfaces": card.get("supportedInterfaces", []),
            },
            "scenarios": [
                {
                    "scenario": "A",
                    "title": "Supported OSPF Question",
                    "request_id": req_a.request_id,
                    "question_id": req_a.question_id,
                    "verdict": resp_a.overall_verdict.value,
                    "is_supported": resp_a.results[0].is_supported,
                    "requires_escalation": resp_a.requires_escalation,
                    "citations": resp_a.results[0].supporting_citations,
                },
                {
                    "scenario": "B",
                    "title": "Unsupported Question",
                    "request_id": req_b.request_id,
                    "question_id": req_b.question_id,
                    "verdict": resp_b.overall_verdict.value,
                    "is_supported": resp_b.results[0].is_supported,
                    "requires_escalation": resp_b.requires_escalation,
                    "recommended_action": resp_b.results[0].recommended_action,
                },
                {
                    "scenario": "C",
                    "title": "Conflicting Evidence (Contradictory Networking)",
                    "request_id": req_c.request_id,
                    "question_id": req_c.question_id,
                    "verdict": resp_c.overall_verdict.value,
                    "is_supported": resp_c.results[0].is_supported,
                    "conflict_detected": resp_c.results[0].conflict_detected,
                    "requires_escalation": resp_c.requires_escalation,
                    "conflicting_citations": resp_c.results[0].conflicting_citations,
                },
            ],
            "status": "ALL_PASSED",
        }
        with open(EVIDENCE_DIR / "a2a_execution_report.json", "w") as f:
            json.dump(report, f, indent=2)
        print(
            f"Recorded verified separate-process audit report in {EVIDENCE_DIR / 'a2a_execution_report.json'}"
        )

    finally:
        print("Cleaning up processes...")
        api_proc.terminate()
        spec_proc.terminate()
        try:
            api_proc.wait(timeout=3)
        except Exception:
            api_proc.kill()
        try:
            spec_proc.wait(timeout=3)
        except Exception:
            spec_proc.kill()
        print("Both processes cleanly stopped.")


if __name__ == "__main__":
    asyncio.run(run_audit())
