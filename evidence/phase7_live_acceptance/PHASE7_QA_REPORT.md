# EduAgent – Phase 7 Live Integration & Acceptance QA Report

**Audit Date:** 2026-12-01  
**Project Directory:** `/Users/pushkarbhuyar/Documents/eduagent`  
**Pending Teacher Approval ID (Stopped Before Email Delivery):** `4cfb6cc7-c8bc-4265-a948-a074596dba94`  

> [!IMPORTANT]
> **STOP CONDITION ENFORCED:** Real study material was generated and paused at the Human-in-the-Loop teacher approval stage (`waiting_for_approval`). It has **NOT** been auto-approved, the n8n delivery webhook was **NOT** triggered for approved delivery, and **NO** real or test emails have been sent. Final live SMTP + IMAP end-to-end delivery verification remains gated on explicit user authorization.

---

## 1. Component Verification Summary Table

| Component | Test | Result | Evidence |
|---|---|---|---|
| **RAG** | Live PDF ingestion, Gemini embeddings (`768` dims), retrieval, page citations, insufficient-evidence threshold | **PASS** | `evidence/phase7_live_acceptance/02_rag_and_insufficient_evidence.json`; `tests/integration/rag/test_live_gemini.py` (3/3 passed) |
| **CrewAI** | Live 3-agent (`gemini-3.5-flash-lite`) `Content Analyst`, `Quiz Creator`, `Accuracy Reviewer` execution via CrewAI + RAG tool | **PASS** | `evidence/phase7_live_acceptance/04_live_generation_pending_approval.json`; `tests/integration/agents/test_live_agents.py` (1/1 passed) |
| **LangGraph** | Compiled `StateGraph` synchronous execution (`SqliteSaver` checkpoints, conditional routing, bounded revision loop, `interrupt()`) | **PASS** | `evidence/phase7_live_acceptance/04_live_generation_pending_approval.json`; `evidence/phase7_live_acceptance/05_hitl_revision_and_rejection.json` |
| **A2A** | Separate-container HTTP Agent Card discovery & JSON-RPC (`api` -> `a2a-specialist:9000`); conflict detection escalation | **PASS** | `evidence/phase7_live_acceptance/01_env_and_docker_health.json`; `evidence/phase7_live_acceptance/03_conflicting_evidence_a2a_escalation.json` |
| **Approval (HITL)** | Pending approval creation (`waiting_for_approval`), `REQUEST_REVISION` loopback, `REJECT` terminal state, delivery block (`403`) on pending/rejected/escalated; `APPROVE` path verified in isolated tests | **PASS** (Stopped at Pending for Live Run) | `evidence/phase7_live_acceptance/04_live_generation_pending_approval.json`; `05_hitl_revision_and_rejection.json`; `tests/integration/approvals/test_approval_integration.py` |
| **n8n** | Live Docker container `n8nio/n8n:2.49.9` running published workflow `eduagent-delivery` (`headerAuth` enabled, 17 synced nodes); auth rejection (`403`) & payload validation tested; **approved delivery trigger NOT run yet pending user authorization** | **PARTIAL / BLOCKED ON AUTHORIZATION** | `evidence/phase7_live_acceptance/01_env_and_docker_health.json`; `06_failure_and_security_checks.json`; `n8n/workflows/eduagent_approved_content_delivery.json` |
| **SMTP** | TLS handshake to `smtp.gmail.com:587` (`EHLO 250`, `STARTTLS 220`); n8n credential `SMTP account` (`FXmW3LBdjZBvjVN8`) present; backend `.env` `SMTP_*` unset; **no email sent yet** | **BLOCKED (Awaiting User Email Confirmation)** | `evidence/phase7_live_acceptance/01_env_and_docker_health.json` |
| **IMAP** | Live SSL login to `imap.gmail.com:993` (`OK`, `INBOX` `2319` messages); missing-token search verified returning `verified=false` (`IMAP_SEARCH`); **live sent-email receipt pending real send confirmation** | **PARTIAL (Connectivity & Negative Search PASS; Live Receipt BLOCKED on Send Authorization)** | `evidence/phase7_live_acceptance/01_env_and_docker_health.json`; `06_failure_and_security_checks.json` |

---

## 2. Genuine Defects Discovered & Remediated During Testing

1. **LangGraph Sync/Async Node Mismatch (`app/workflow/nodes.py`, `app/workflow/graph.py`):**
   - `specialist_verification_node` was `async def`, which failed synchronous `graph.invoke(...)` execution with `SqliteSaver`. Added `specialist_verification_sync_node` wrapper and fixed `QuizGeneration.questions` attribute extraction (`question_text`, `MCQOption`).
2. **Docker Inter-Container URLs & A2A Agent Card Advertisement (`docker-compose.yml`, `app/a2a/specialist_server.py`):**
   - `eduagent-a2a-specialist-1` advertised `http://127.0.0.1:9000/rpc` in its Agent Card, causing `api` container JSON-RPC calls to fail on loopback. Updated `create_specialist_app` to use `settings.a2a_specialist_url` and configured `http://a2a-specialist:9000` / `http://n8n:5678/webhook/eduagent-delivery` in `docker-compose.yml`.
3. **n8n Shared-Secret Propagation & Webhook Authentication (`docker-compose.yml`, `n8n/workflows/eduagent_approved_content_delivery.json`, running n8n):**
   - `N8N_SHARED_SECRET` was missing in `eduagent-n8n-1`, and the running workflow used an auto-generated UUID webhook path with unauthenticated trigger. Enabled `headerAuth` on `Webhook Trigger` and `httpHeaderAuth` (`Header Auth account`) across all API nodes, synced path `eduagent-delivery`, and republished workflow `zdBT4fTjOe9Y1ghC`.
4. **`ApprovedContentResponse` Citations Schema (`app/services/automation_service.py`):**
   - Normalized `list[str]` citations from `StudyNotes` (`topic_explanations` / `citations`) into `list[dict[str, Any]]` so `GET /api/automation/approved-content/{request_id}` never fails validation on real generated outputs.
5. **Email Formatter Schema Compatibility (`n8n/workflows/eduagent_approved_content_delivery.json`, `app/services/email_service.py`):**
   - Updated both n8n JS code (`Format Email & Token`) and `build_email_html` to render `StudyNotes` (`chapter_summary`, `learning_objectives`, `topic_explanations`, `key_points`) and `QuizGeneration` (`question_text`, `options: [{identifier, text}]`) cleanly.
6. **Bounded IMAP Receipt Polling & Failure Reporting (`n8n/workflows/eduagent_approved_content_delivery.json`, `app/services/automation_service.py`):**
   - Replaced single-shot wait with a 3-attempt bounded polling loop (`Prepare Poll State` -> `Wait for Ingestion` -> `Call Inbox Verification API` -> `Is Receipt Verified?` -> `Can Retry Verification?` -> `Increment Poll Attempt`), serialized payloads with `specifyBody: "json"`, removed synthetic `@eduagent.internal` fallback `message_id`, and transitioned failed/unreachable webhook triggers to `FAILED`.
7. **Removed Unsafe `student@example.com` Fallback (`app/services/approval_service.py`, `app/services/automation_service.py`):**
   - Missing recipient configuration (`EMAIL_TEST_INBOX`) now explicitly blocks automated delivery rather than falling back to `student@example.com`.
8. **HITL `REQUEST_REVISION` Status Sync (`app/services/approval_service.py`):**
   - Updated `ApprovalService.submit_decision` to inspect `post_snapshot.next` so re-interrupted revised requests transition cleanly to `waiting_for_approval` instead of remaining stuck in `reviewing`.

---

## 3. Evidence Classification

All saved under `evidence/phase7_live_acceptance/`:
- **Live Execution Evidence (Docker + Live Gemini + Live A2A + Live Gmail IMAP):**
  - `01_env_and_docker_health.json` (Live Docker containers, health endpoints, SMTP TLS handshake without send, live IMAP INBOX login)
  - `02_rag_and_insufficient_evidence.json` (Live Gemini embeddings & page citations, insufficient-evidence threshold check)
  - `03_conflicting_evidence_a2a_escalation.json` (Live CrewAI + separate-container A2A Specialist contradiction escalation + `403` delivery block)
  - `04_live_generation_pending_approval.json` (Live CrewAI + LangGraph + A2A generated study material paused at `waiting_for_approval` ID `4cfb6cc7-c8bc-4265-a948-a074596dba94`, plus `403` delivery block while pending)
  - `05_hitl_revision_and_rejection.json` (Live `REQUEST_REVISION` + `REJECT` lifecycle on `a8d83322-0673-40d4-9b20-1fe8696d6248` + `403` delivery block)
  - `06_failure_and_security_checks.json` (Live n8n webhook auth `403`, payload guard, API auth/validation errors, real Gmail IMAP missing-token check returning `verified=false`)
- **Automated Unit / Mocked Integration Evidence (Pytest):**
  - `tests/unit/` and `tests/integration/approvals/`, `tests/integration/automation/`, `tests/integration/workflow/` (including mocked IMAP mismatch, IMAP connection failure, unreachable n8n webhook, `APPROVE` workflow resumption without sending emails).

---

## 4. Remaining Blockers Before Marking Phase 7 Fully Accepted

1. **User Designated Test Recipient & Authorization:** `EMAIL_TEST_INBOX` is unset and no live email send has been authorized yet. Once the user confirms the recipient address and authorizes the live email test, `POST /api/approvals/4cfb6cc7-c8bc-4265-a948-a074596dba94/decision` (`APPROVE`) will trigger the published n8n workflow, send the real email via n8n's `SMTP account`, verify actual inbox receipt via `POST /api/automation/verify-receipt` + Gmail IMAP, and capture the real `n8n_execution_id`, `Message-ID`, and `received_at` timestamp.
