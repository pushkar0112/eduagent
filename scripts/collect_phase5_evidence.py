"""Collect real Phase 5 A2A evidence by running the specialist in a separate OS process.

Executes:
1. Starts specialist server on port 9000 in a real separate OS process via subprocess.Popen.
2. Waits for health endpoint to respond.
3. Fetches and saves `evidence/a2a_exchange/agent_card.json`.
4. Executes Scenario A (Supported question): saves request and response.
5. Executes Scenario B (Unsupported question): saves request and response.
6. Executes Scenario C (Conflicting evidence): saves request and response.
7. Saves comprehensive execution report `evidence/a2a_exchange/a2a_execution_report.json`.
8. Shuts down the specialist server cleanly.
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

EVIDENCE_DIR = Path("evidence/a2a_exchange")
EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)

SPECIALIST_PORT = 9000
SPECIALIST_URL = f"http://127.0.0.1:{SPECIALIST_PORT}"


def start_specialist_server() -> subprocess.Popen:
    """Launch the specialist server in an independent OS process."""
    cmd = [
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
    env = os.environ.copy()
    env["PYTHONPATH"] = "."
    print(f"Starting A2A specialist subprocess on port {SPECIALIST_PORT}...")
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        text=True,
    )
    return proc


def wait_for_server(timeout: float = 15.0) -> bool:
    """Poll the /health endpoint until server is ready."""
    start_time = time.time()
    while time.time() - start_time < timeout:
        try:
            resp = httpx.get(f"{SPECIALIST_URL}/health", timeout=1.0)
            if resp.status_code == 200:
                print("Specialist server is healthy and responding.")
                return True
        except Exception:
            pass
        time.sleep(0.3)
    return False


async def collect_evidence(proc: subprocess.Popen) -> None:
    """Run all three evaluation scenarios against the running separate-process specialist."""
    from app.a2a.specialist_client import SpecialistClient
    from app.a2a.specialist_schemas import EvidenceItem, VerificationRequest

    client = SpecialistClient(base_url=SPECIALIST_URL)

    # 1. Fetch Agent Card
    print("1. Fetching A2A Agent Card...")
    card_dict = await client.get_agent_card()
    card_file = EVIDENCE_DIR / "agent_card.json"
    with open(card_file, "w") as f:
        json.dump(card_dict, f, indent=2)
    print(f"Saved Agent Card to {card_file}")

    # 2. Scenario A: Supported Question
    print("2. Executing Scenario A: Supported Question...")
    req_a = VerificationRequest(
        request_id="req-scenario-a-supported",
        question_id="Q-OSPF-01",
        question_text="What is the primary function of OSPF in computer networks?",
        options=[
            "Link-state routing protocol using Dijkstra shortest path algorithm",
            "Distance vector protocol based on Bellman-Ford",
            "Application layer file transfer protocol",
            "Data link layer framing protocol",
        ],
        correct_answer="Link-state routing protocol using Dijkstra shortest path algorithm",
        passages=[
            EvidenceItem(
                chunk_id="chunk-net-001",
                text="OSPF (Open Shortest Path First) is an interior gateway link-state routing protocol that utilizes Dijkstra shortest path algorithm to compute loop-free network topologies.",
                page_number=12,
                section_name="Routing Protocols",
                citation="[Computer Networks Chapter, Page 12]",
            )
        ],
        citations=["[Computer Networks Chapter, Page 12]"],
    )
    with open(EVIDENCE_DIR / "scenario_a_request.json", "w") as f:
        json.dump(req_a.model_dump(), f, indent=2)

    resp_a = await client.verify_question(req_a)
    with open(EVIDENCE_DIR / "scenario_a_response.json", "w") as f:
        json.dump(resp_a.model_dump(), f, indent=2)
    print(f"Scenario A Verdict: {resp_a.overall_verdict.value}")

    # 3. Scenario B: Unsupported Question (Hallucinated / Insufficient evidence)
    print("3. Executing Scenario B: Unsupported Question...")
    req_b = VerificationRequest(
        request_id="req-scenario-b-unsupported",
        question_id="Q-QUANTUM-01",
        question_text="How many vacuum tubes are used in modern IBM quantum computers?",
        options=[
            "Approximately 5,000 vacuum tubes",
            "None, quantum computers utilize superconducting transmon qubits cooled to millikelvin temperatures",
            "100,000 triode valves",
            "12 miniature pentodes",
        ],
        correct_answer="Approximately 5,000 vacuum tubes",  # Deliberate hallucinated/incorrect answer
        passages=[
            EvidenceItem(
                chunk_id="chunk-computing-005",
                text="The ENIAC built in 1945 contained nearly 18,000 vacuum tubes and consumed 150 kW of electricity for basic ballistics computation.",
                page_number=3,
                section_name="Early Computing",
                citation="[Insufficient Evidence Computing, Page 3]",
            )
        ],
        citations=["[Insufficient Evidence Computing, Page 3]"],
    )
    with open(EVIDENCE_DIR / "scenario_b_request.json", "w") as f:
        json.dump(req_b.model_dump(), f, indent=2)

    resp_b = await client.verify_question(req_b)
    with open(EVIDENCE_DIR / "scenario_b_response.json", "w") as f:
        json.dump(resp_b.model_dump(), f, indent=2)
    print(f"Scenario B Verdict: {resp_b.overall_verdict.value}")

    # 4. Scenario C: Conflicting Evidence (Deliberate contradictory benchmark)
    print("4. Executing Scenario C: Conflicting Evidence...")
    req_c = VerificationRequest(
        request_id="req-scenario-c-conflict",
        question_id="Q-TCP-UDP-CONFLICT",
        question_text="Which transport layer protocol provides connectionless delivery without reliability guarantees?",
        options=[
            "TCP",
            "UDP",
            "Both TCP and UDP depending on the statement set",
            "Neither",
        ],
        correct_answer="UDP is connectionless and TCP is connection-oriented.",
        passages=[
            EvidenceItem(
                chunk_id="chunk-conflict-01",
                text="According to Statement Set A, TCP is a connectionless protocol that does not guarantee delivery. In this account, TCP sends independent datagrams without a handshake. Statement Set A also claims UDP is connection-oriented and reliable with a three-way handshake.",
                page_number=1,
                section_name="Statement Set A",
                citation="[Conflicting Statements: Transport Protocols, Page 1]",
            ),
            EvidenceItem(
                chunk_id="chunk-conflict-02",
                text="According to Statement Set B, TCP is connection-oriented and provides reliable, ordered delivery with a three-way handshake. Statement Set B also claims UDP is connectionless and does not guarantee delivery. Statement Set A and Statement Set B directly contradict each other.",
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
        f"Scenario C Verdict: {resp_c.overall_verdict.value} (Escalation: {resp_c.requires_escalation})"
    )

    # 5. Build Execution Report
    report = {
        "phase": "Phase 5 – A2A Protocol and External Specialist Integration",
        "timestamp": datetime.now(UTC).isoformat(),
        "specialist_metadata": {
            "name": card_dict.get("name"),
            "version": card_dict.get("version"),
            "provider": card_dict.get("provider", {}).get("organization"),
            "url": SPECIALIST_URL,
            "process_pid": proc.pid,
            "a2a_protocol_binding": "JSONRPC",
            "a2a_protocol_version": "1.0",
        },
        "evaluation_scenarios": [
            {
                "scenario": "A",
                "description": "Supported Question against course evidence",
                "request_id": req_a.request_id,
                "question_id": req_a.question_id,
                "verdict": resp_a.overall_verdict.value,
                "confidence_score": resp_a.results[0].confidence_score,
                "is_supported": resp_a.results[0].is_supported,
                "requires_escalation": resp_a.requires_escalation,
                "artifacts": ["scenario_a_request.json", "scenario_a_response.json"],
            },
            {
                "scenario": "B",
                "description": "Unsupported / Hallucinated Question",
                "request_id": req_b.request_id,
                "question_id": req_b.question_id,
                "verdict": resp_b.overall_verdict.value,
                "confidence_score": resp_b.results[0].confidence_score,
                "is_supported": resp_b.results[0].is_supported,
                "requires_escalation": resp_b.requires_escalation,
                "artifacts": ["scenario_b_request.json", "scenario_b_response.json"],
            },
            {
                "scenario": "C",
                "description": "Conflicting Evidence requiring escalation",
                "request_id": req_c.request_id,
                "question_id": req_c.question_id,
                "verdict": resp_c.overall_verdict.value,
                "confidence_score": resp_c.results[0].confidence_score,
                "is_supported": resp_c.results[0].is_supported,
                "conflict_detected": resp_c.results[0].conflict_detected,
                "requires_escalation": resp_c.requires_escalation,
                "artifacts": ["scenario_c_request.json", "scenario_c_response.json"],
            },
        ],
        "summary": "All three A2A protocol scenarios successfully executed over HTTP/JSON-RPC against independent specialist OS process.",
    }
    report_file = EVIDENCE_DIR / "a2a_execution_report.json"
    with open(report_file, "w") as f:
        json.dump(report, f, indent=2)
    print(f"Saved complete execution report to {report_file}")


def main() -> None:
    proc = start_specialist_server()
    try:
        if not wait_for_server(15.0):
            stdout, stderr = proc.communicate(timeout=2)
            print("Server failed to start:\n", stderr)
            sys.exit(1)

        asyncio.run(collect_evidence(proc))
        print("Evidence collection successfully finished.")
    finally:
        print("Stopping specialist server process...")
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        print("Specialist server stopped.")


if __name__ == "__main__":
    main()
