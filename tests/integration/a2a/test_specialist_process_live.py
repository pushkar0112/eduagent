"""Integration tests running the A2A Specialist in an actual separate OS process.

Demonstrates:
- Separate OS process (distinct PID)
- HTTP discovery of Agent Card on localhost:9000
- Real A2A protocol JSON-RPC call over TCP/HTTP
- Structured task response
"""

from __future__ import annotations

import os
import subprocess
import sys
import time

import httpx
import pytest

from app.a2a.specialist_client import SpecialistClient
from app.a2a.specialist_schemas import (
    EvidenceItem,
    VerificationRequest,
    VerificationVerdict,
)

SERVER_PORT = 9000
BASE_URL = f"http://127.0.0.1:{SERVER_PORT}"


@pytest.fixture(scope="module")
def specialist_process():
    """Spawn a real Uvicorn server in a separate OS process for the A2A specialist."""
    cmd = [
        sys.executable,
        "-m",
        "uvicorn",
        "app.a2a.specialist_server:create_specialist_app",
        "--host",
        "127.0.0.1",
        "--port",
        str(SERVER_PORT),
        "--factory",
    ]
    env = os.environ.copy()
    env["PYTHONPATH"] = "."
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        text=True,
    )

    # Wait for the server to be healthy
    started = False
    start_time = time.time()
    while time.time() - start_time < 15.0:
        try:
            r = httpx.get(f"{BASE_URL}/health", timeout=1.0)
            if r.status_code == 200:
                started = True
                break
        except Exception:
            time.sleep(0.3)

    if not started:
        proc.terminate()
        try:
            _, err = proc.communicate(timeout=2)
        except Exception:
            err = "Timeout waiting for process"
        pytest.fail(f"Specialist process failed to start within 15 seconds. Error:\n{err}")

    yield proc

    # Teardown
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()


@pytest.mark.asyncio
async def test_live_separate_process_a2a_communication(specialist_process: subprocess.Popen):
    """Test actual separate-process A2A communication over real HTTP network socket."""
    parent_pid = os.getpid()
    specialist_pid = specialist_process.pid

    # Prove different process IDs
    assert parent_pid != specialist_pid, "Parent and specialist must have distinct PIDs"
    assert specialist_process.poll() is None, "Specialist process must be currently running"

    client = SpecialistClient(base_url=BASE_URL)

    # 1. Discover Agent Card over HTTP
    card = await client.get_agent_card()
    assert card["name"] == "Question Verification Specialist"
    assert card["version"] == "1.0.0"
    assert card["skills"][0]["id"] == "verify_academic_question"
    assert card["supportedInterfaces"][0]["protocolBinding"] == "JSONRPC"

    # 2. Send actual A2A verification request over HTTP / JSON-RPC
    req = VerificationRequest(
        request_id="proc-test-req-01",
        question_id="Q-LIVE-OSPF",
        question_text="Which algorithm does OSPF use to compute shortest paths?",
        options=[
            "Dijkstra algorithm",
            "Bellman-Ford algorithm",
            "Floyd-Warshall algorithm",
            "Kruskal algorithm",
        ],
        correct_answer="Dijkstra algorithm",
        passages=[
            EvidenceItem(
                chunk_id="chunk-ospf-01",
                text="OSPF is an interior gateway routing protocol that calculates shortest paths using Dijkstra algorithm.",
                page_number=14,
                section_name="OSPF Routing",
                citation="[Computer Networks, Page 14]",
            )
        ],
        citations=["[Computer Networks, Page 14]"],
    )

    resp = await client.verify_question(req)

    # 3. Assert on actual response
    assert resp.request_id == "proc-test-req-01"
    assert resp.overall_verdict == VerificationVerdict.SUPPORTED
    assert resp.requires_escalation is False
    assert len(resp.results) == 1
    assert resp.results[0].is_supported is True
    assert "[Computer Networks, Page 14]" in resp.results[0].supporting_citations
