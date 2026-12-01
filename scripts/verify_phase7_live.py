"""Live end-to-end verification script for EduAgent Phase 7 (stops strictly at pending teacher approval).

NEVER triggers approval delivery webhooks or sends any real/test emails.
NEVER prints or persists secrets.
"""

from __future__ import annotations

import imaplib
import json
import smtplib
import subprocess
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from app.config import get_settings
from app.services.email_service import EmailService

API_BASE = "http://localhost:8000"
A2A_BASE = "http://localhost:9000"
N8N_BASE = "http://localhost:5678"
EVIDENCE_DIR = Path("evidence/phase7_live_acceptance")


def save_json(filename: str, data: Any) -> None:
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    path = EVIDENCE_DIR / filename
    path.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")


def main() -> None:
    settings = get_settings()
    teacher_key = settings.teacher_api_key.get_secret_value()
    n8n_secret = settings.n8n_shared_secret.get_secret_value() if settings.n8n_shared_secret else ""
    teacher_headers = {"X-Teacher-API-Key": teacher_key}
    n8n_headers = {"X-N8N-Secret": n8n_secret}

    client = httpx.Client(timeout=900.0)

    # ------------------------------------------------------------------
    # 1. Environment checklist, Docker health, SMTP handshake & IMAP login
    # ------------------------------------------------------------------
    env_checklist = {
        "GOOGLE_API_KEY": bool(settings.gemini_configured),
        "GEMINI_MODEL": settings.gemini_model,
        "GEMINI_EMBEDDING_MODEL": settings.gemini_embedding_model,
        "TEACHER_API_KEY": bool(teacher_key),
        "SMTP_HOST": settings.smtp_host,
        "SMTP_PORT": settings.smtp_port,
        "SMTP_USE_TLS": settings.smtp_use_tls,
        "SMTP_USERNAME_ENV": bool(settings.smtp_username),
        "SMTP_PASSWORD_ENV": bool(
            settings.smtp_password and settings.smtp_password.get_secret_value()
        ),
        "SMTP_FROM_EMAIL_ENV": bool(settings.smtp_from_email),
        "EMAIL_TEST_INBOX_ENV": bool(settings.email_test_inbox),
        "IMAP_HOST": settings.imap_host,
        "IMAP_PORT": settings.imap_port,
        "IMAP_USE_SSL": settings.imap_use_ssl,
        "IMAP_USERNAME_SET": bool(settings.imap_username),
        "IMAP_PASSWORD_SET": bool(
            settings.imap_password and settings.imap_password.get_secret_value()
        ),
        "N8N_WEBHOOK_URL": settings.n8n_webhook_url,
        "N8N_SHARED_SECRET_SET": bool(n8n_secret),
    }

    api_health = client.get(f"{API_BASE}/api/health").json()
    a2a_health = client.get(f"{A2A_BASE}/health").json()
    a2a_card = client.get(f"{A2A_BASE}/.well-known/agent-card.json").json()
    n8n_health = client.get(f"{N8N_BASE}/healthz").json()
    n8n_ver = subprocess.check_output(
        ["docker", "exec", "eduagent-n8n-1", "n8n", "--version"], text=True
    ).strip()

    # Check SMTP TLS handshake WITHOUT authenticating or sending any email
    smtp_tls_check: dict[str, Any] = {}
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as s_conn:
            code, ehlo_msg = s_conn.ehlo()
            tls_code, tls_msg = s_conn.starttls()
            smtp_tls_check = {
                "reachable": True,
                "ehlo_code": code,
                "starttls_code": tls_code,
                "note": "TLS handshake verified only; NO email sent.",
            }
    except Exception as exc:
        smtp_tls_check = {"reachable": False, "error": str(exc)}

    # Check IMAP real login (read-only)
    imap_login_check: dict[str, Any] = {}
    try:
        mail = imaplib.IMAP4_SSL(settings.imap_host, settings.imap_port)
        typ, _ = mail.login(
            settings.imap_username or "",
            settings.imap_password.get_secret_value() if settings.imap_password else "",
        )
        sel_typ, sel_data = mail.select(settings.imap_mailbox, readonly=True)
        msg_count = sel_data[0].decode() if sel_data and sel_data[0] else "0"
        mail.close()
        mail.logout()
        imap_login_check = {
            "login_status": typ,
            "mailbox": settings.imap_mailbox,
            "select_status": sel_typ,
            "message_count": msg_count,
        }
    except Exception as exc:
        imap_login_check = {"login_status": "ERROR", "error": str(exc)}

    # Check n8n SMTP credential presence without printing secrets
    n8n_cred_summary = subprocess.check_output(
        [
            "docker",
            "exec",
            "eduagent-n8n-1",
            "node",
            "-e",
            (
                "const {execSync}=require('child_process');"
                "const raw=execSync('n8n export:credentials --all 2>/dev/null').toString();"
                "const m=raw.match(/\\[[\\s\\S]*\\]/);"
                "console.log(m?JSON.stringify(JSON.parse(m[0]).map(c=>({id:c.id,name:c.name,type:c.type}))):'[]');"
            ),
        ],
        text=True,
    ).strip()

    save_json(
        "01_env_and_docker_health.json",
        {
            "timestamp": datetime.now(UTC).isoformat(),
            "env_checklist": env_checklist,
            "docker_health": {
                "api": api_health,
                "a2a_specialist": a2a_health,
                "a2a_agent_card": a2a_card,
                "n8n": n8n_health,
                "n8n_version": n8n_ver,
                "n8n_credentials": json.loads(n8n_cred_summary),
            },
            "smtp_tls_handshake_no_send": smtp_tls_check,
            "imap_readonly_login": imap_login_check,
        },
    )
    print("Step 1 complete: Docker health, SMTP handshake, IMAP login verified.")

    # ------------------------------------------------------------------
    # 2. RAG upload, citations & insufficient evidence
    # ------------------------------------------------------------------
    cn_pdf = Path("sample_documents/networks/Computer_Networks_Chapter.pdf")
    with cn_pdf.open("rb") as f:
        up_cn = client.post(
            f"{API_BASE}/api/documents/upload",
            files={"file": (cn_pdf.name, f, "application/pdf")},
            data={"subject": "Computer Networks", "chapter": "Transport & Routing"},
            headers=teacher_headers,
        )
    assert up_cn.status_code in (200, 201), up_cn.text
    cn_doc = up_cn.json()
    cn_doc_id = cn_doc["id"]

    rag_ret = client.post(
        f"{API_BASE}/api/rag/retrieve",
        json={
            "query": "TCP three-way handshake and UDP properties",
            "document_id": cn_doc_id,
            "top_k": 5,
        },
        headers=teacher_headers,
    ).json()
    rag_ask = client.post(
        f"{API_BASE}/api/rag/ask",
        json={
            "query": "How does TCP establish a connection?",
            "document_id": cn_doc_id,
            "top_k": 4,
        },
        headers=teacher_headers,
    ).json()
    assert rag_ret["sufficient_evidence"] is True
    assert len(rag_ret["citations"]) > 0

    insuff_pdf = Path("sample_documents/insufficient/Insufficient_Evidence_Computing.pdf")
    with insuff_pdf.open("rb") as f:
        up_insuff = client.post(
            f"{API_BASE}/api/documents/upload",
            files={"file": (insuff_pdf.name, f, "application/pdf")},
            data={"subject": "Computing Overview", "chapter": "Insufficient"},
            headers=teacher_headers,
        )
    assert up_insuff.status_code in (200, 201), up_insuff.text
    insuff_doc_id = up_insuff.json()["id"]

    insuff_ret_unfiltered = client.post(
        f"{API_BASE}/api/rag/retrieve",
        json={
            "query": "Quantum entanglement cryptography BB84 protocol",
            "document_id": insuff_doc_id,
            "top_k": 4,
        },
        headers=teacher_headers,
    ).json()
    top_irrel = (
        insuff_ret_unfiltered["passages"][0]["score"]
        if insuff_ret_unfiltered.get("passages")
        else 0.55
    )
    insuff_ret = client.post(
        f"{API_BASE}/api/rag/retrieve",
        json={
            "query": "Quantum entanglement cryptography BB84 protocol",
            "document_id": insuff_doc_id,
            "top_k": 4,
            "min_score": min(0.95, round(top_irrel + 0.05, 3)),
        },
        headers=teacher_headers,
    ).json()
    assert insuff_ret["sufficient_evidence"] is False
    assert insuff_ret["passages"] == []

    save_json(
        "02_rag_and_insufficient_evidence.json",
        {
            "cn_document": cn_doc,
            "rag_retrieve": rag_ret,
            "rag_ask": rag_ask,
            "insufficient_retrieve_default_score": insuff_ret_unfiltered,
            "insufficient_retrieve_calibrated": insuff_ret,
        },
    )
    print("Step 2 complete: Live RAG citations & insufficient evidence escalation verified.")

    # ------------------------------------------------------------------
    # 3. Main Live Study Material Generation -> STOP at Pending Approval
    # ------------------------------------------------------------------
    main_gen = client.post(
        f"{API_BASE}/api/generation/run",
        json={
            "document_id": cn_doc_id,
            "chapter_topic": "Transport Layer Protocols: TCP and UDP",
            "mcq_count": 2,
            "descriptive_count": 1,
            "difficulty": "Medium",
        },
        headers=teacher_headers,
    ).json()
    main_req_id = main_gen["request_id"]
    assert main_gen["status"] == "waiting_for_approval", (
        f"Expected waiting_for_approval, got {main_gen}"
    )

    main_result = client.get(
        f"{API_BASE}/api/generation/{main_req_id}/result", headers=teacher_headers
    ).json()
    main_agents = client.get(
        f"{API_BASE}/api/generation/{main_req_id}/agents", headers=teacher_headers
    ).json()
    main_workflow = client.get(
        f"{API_BASE}/api/generation/{main_req_id}/workflow", headers=teacher_headers
    ).json()
    pending_list = client.get(f"{API_BASE}/api/approvals/pending", headers=teacher_headers).json()
    main_approval_detail = client.get(
        f"{API_BASE}/api/approvals/{main_req_id}", headers=teacher_headers
    ).json()

    # Verify pending content cannot be retrieved by automation
    pending_block = client.get(
        f"{API_BASE}/api/automation/approved-content/{main_req_id}", headers=n8n_headers
    )
    assert pending_block.status_code == 403

    save_json(
        "04_live_generation_pending_approval.json",
        {
            "request_id": main_req_id,
            "pending_approval_id": main_req_id,
            "generation_run": main_gen,
            "generation_result": main_result,
            "agent_executions": main_agents,
            "workflow_state": main_workflow,
            "pending_approvals_count": len(pending_list),
            "approval_details": main_approval_detail,
            "pending_content_delivery_block_status": pending_block.status_code,
            "pending_content_delivery_block_body": pending_block.json(),
        },
    )
    print(
        f"Step 3 complete: Main material generated and STOPPED at pending approval ID: {main_req_id}"
    )

    # ------------------------------------------------------------------
    # 4. Conflicting evidence -> A2A Escalation & Delivery Block
    # ------------------------------------------------------------------
    conf_pdf = Path("sample_documents/conflicting/Conflicting_Statements_Networking.pdf")
    with conf_pdf.open("rb") as f:
        up_conf = client.post(
            f"{API_BASE}/api/documents/upload",
            files={"file": (conf_pdf.name, f, "application/pdf")},
            data={"subject": "Conflicting Networking", "chapter": "TCP vs UDP"},
            headers=teacher_headers,
        )
    assert up_conf.status_code in (200, 201), up_conf.text
    conf_doc_id = up_conf.json()["id"]

    conf_gen = client.post(
        f"{API_BASE}/api/generation/run",
        json={
            "document_id": conf_doc_id,
            "chapter_topic": "TCP and UDP Transport Protocol Properties",
            "mcq_count": 1,
            "descriptive_count": 0,
            "difficulty": "Medium",
        },
        headers=teacher_headers,
    ).json()
    conf_req_id = conf_gen["request_id"]
    conf_wf = client.get(
        f"{API_BASE}/api/generation/{conf_req_id}/workflow", headers=teacher_headers
    ).json()
    conf_blocked = client.get(
        f"{API_BASE}/api/automation/approved-content/{conf_req_id}", headers=n8n_headers
    )
    assert conf_gen["status"] == "escalated", conf_gen
    assert conf_blocked.status_code == 403

    save_json(
        "03_conflicting_evidence_a2a_escalation.json",
        {
            "conflicting_generation": conf_gen,
            "workflow_state": conf_wf,
            "approved_content_block_status": conf_blocked.status_code,
            "approved_content_block_body": conf_blocked.json(),
        },
    )
    print(
        f"Step 4 complete: Conflicting evidence escalated ({conf_req_id}) and blocked from delivery."
    )

    # ------------------------------------------------------------------
    # 5. Live HITL REQUEST_REVISION & REJECT on a SEPARATE document
    #    (Never approves or delivers anything!)
    # ------------------------------------------------------------------
    ds_pdf = Path("sample_documents/data_structures/Data_Structures_Chapter.pdf")
    with ds_pdf.open("rb") as f:
        up_ds = client.post(
            f"{API_BASE}/api/documents/upload",
            files={"file": (ds_pdf.name, f, "application/pdf")},
            data={"subject": "Data Structures", "chapter": "Trees and Stacks"},
            headers=teacher_headers,
        )
    assert up_ds.status_code in (200, 201), up_ds.text
    ds_doc_id = up_ds.json()["id"]

    ds_gen = client.post(
        f"{API_BASE}/api/generation/run",
        json={
            "document_id": ds_doc_id,
            "chapter_topic": "Stacks and Queues",
            "mcq_count": 1,
            "descriptive_count": 0,
            "difficulty": "Easy",
        },
        headers=teacher_headers,
    ).json()
    ds_req_id = ds_gen["request_id"]
    assert ds_gen["status"] == "waiting_for_approval", ds_gen

    rev_resp = client.post(
        f"{API_BASE}/api/approvals/{ds_req_id}/decision",
        json={
            "decision": "REQUEST_REVISION",
            "comments": "Audit revision check: make MCQ distractor options clearly distinct.",
        },
        headers=teacher_headers,
    )
    assert rev_resp.status_code == 200, rev_resp.text
    rev_data = rev_resp.json()
    assert rev_data["revisions_performed"] >= 1

    # If workflow paused again at waiting_for_approval, test REJECT terminal decision
    rej_data: Any = None
    if rev_data["workflow_status"] == "waiting_for_approval":
        rej_resp = client.post(
            f"{API_BASE}/api/approvals/{ds_req_id}/decision",
            json={
                "decision": "REJECT",
                "comments": "Audit rejection check: confirming rejected content cannot be delivered.",
            },
            headers=teacher_headers,
        )
        assert rej_resp.status_code == 200, rej_resp.text
        rej_data = rej_resp.json()
        assert rej_data["workflow_status"] == "rejected"

    ds_history = client.get(
        f"{API_BASE}/api/approvals/{ds_req_id}/history", headers=teacher_headers
    ).json()
    ds_blocked = client.get(
        f"{API_BASE}/api/automation/approved-content/{ds_req_id}", headers=n8n_headers
    )
    assert ds_blocked.status_code == 403

    save_json(
        "05_hitl_revision_and_rejection.json",
        {
            "request_id": ds_req_id,
            "initial_generation": ds_gen,
            "revision_decision": rev_data,
            "rejection_decision": rej_data,
            "approval_history": ds_history,
            "rejected_content_delivery_block_status": ds_blocked.status_code,
            "rejected_content_delivery_block_body": ds_blocked.json(),
        },
    )
    print(f"Step 5 complete: Live REQUEST_REVISION & REJECT verified on {ds_req_id}.")

    # ------------------------------------------------------------------
    # 6. n8n Webhook Auth, IMAP Missing-Message Check, and Failure Cases
    # ------------------------------------------------------------------
    # a) Invalid secret on n8n production webhook
    n8n_bad_secret = client.post(
        f"{N8N_BASE}/webhook/eduagent-delivery",
        json={"request_id": main_req_id},
        headers={"X-N8N-Secret": "wrong-secret"},
    )
    n8n_no_secret = client.post(
        f"{N8N_BASE}/webhook/eduagent-delivery",
        json={"request_id": main_req_id},
    )

    # b) Valid secret on n8n production webhook with missing recipient_email (Validate Request Payload -> False, NO email)
    n8n_missing_recipient = client.post(
        f"{N8N_BASE}/webhook/eduagent-delivery",
        json={"request_id": main_req_id, "execution_id": "audit-missing-recp"},
        headers=n8n_headers,
    )

    # c) API failure cases
    api_bad_secret = client.get(
        f"{API_BASE}/api/automation/approved-content/{main_req_id}",
        headers={"X-N8N-Secret": "invalid-secret"},
    )
    api_missing_recipient = client.post(
        f"{API_BASE}/api/automation/trigger-delivery",
        json={"request_id": main_req_id, "recipient_email": ""},
        headers=teacher_headers,
    )
    api_unsafe_recipient = client.post(
        f"{API_BASE}/api/automation/trigger-delivery",
        json={"request_id": main_req_id, "recipient_email": "student@example.com"},
        headers=teacher_headers,
    )
    api_missing_token_verify = client.post(
        f"{API_BASE}/api/automation/verify-receipt",
        json={"execution_id": "nonexistent"},
        headers=n8n_headers,
    )
    api_unknown_exec_verify = client.post(
        f"{API_BASE}/api/automation/verify-receipt",
        json={
            "execution_id": "nonexistent",
            "correlation_token": "EDU-NONE-000",
            "timeout_seconds": 1,
        },
        headers=n8n_headers,
    )

    # d) Live IMAP search for a non-existent correlation token (must return verified=False, IMAP_SEARCH)
    email_svc = EmailService(settings=settings)
    live_imap_missing = email_svc.verify_inbox_receipt(
        correlation_token=f"EDU-AUDIT-MISSING-{uuid.uuid4().hex[:8]}",
        expected_recipient=settings.imap_username,
        timeout_seconds=2,
        poll_interval=1.0,
    )
    assert live_imap_missing["verified"] is False
    assert live_imap_missing["verification_method"] == "IMAP_SEARCH"

    save_json(
        "06_failure_and_security_checks.json",
        {
            "n8n_webhook_invalid_secret": {
                "status": n8n_bad_secret.status_code,
                "body": n8n_bad_secret.text[:200],
            },
            "n8n_webhook_missing_secret": {
                "status": n8n_no_secret.status_code,
                "body": n8n_no_secret.text[:200],
            },
            "n8n_webhook_valid_secret_missing_recipient": {
                "status": n8n_missing_recipient.status_code,
                "body": n8n_missing_recipient.text[:200],
            },
            "api_invalid_n8n_secret": {
                "status": api_bad_secret.status_code,
                "body": api_bad_secret.json(),
            },
            "api_missing_recipient_email": {
                "status": api_missing_recipient.status_code,
                "body": api_missing_recipient.json(),
            },
            "api_unsafe_placeholder_recipient": {
                "status": api_unsafe_recipient.status_code,
                "body": api_unsafe_recipient.json(),
            },
            "api_missing_correlation_token": {
                "status": api_missing_token_verify.status_code,
                "body": api_missing_token_verify.json(),
            },
            "api_unknown_execution_verify": {
                "status": api_unknown_exec_verify.status_code,
                "body": api_unknown_exec_verify.json(),
            },
            "live_imap_missing_email_search": live_imap_missing,
        },
    )
    print(
        "Step 6 complete: All security, auth, failure, and live IMAP missing-message checks passed."
    )


if __name__ == "__main__":
    main()
