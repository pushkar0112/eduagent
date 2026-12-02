# EduAgent Frontend Architecture

## Overview

The EduAgent frontend is a multi-page **Streamlit** web application in `frontend/` backed exclusively by the existing FastAPI service (`app/`). No database connections, ChromaDB queries, LLM calls, or email operations happen directly in the browser layer.

```
Browser (localhost:8501)
   │
   ▼
Streamlit Multi-Page App (frontend/Home.py + frontend/pages/*.py)
   │
   ├── frontend/auth.py          (Session state, Student/Teacher role switch, request tracker)
   ├── frontend/api_client.py    (Centralized httpx client + structured APIError handling)
   ├── frontend/config.py        (Environment configuration: API_BASE_URL, timeouts)
   ├── frontend/styles/main.css  (Modern light academic SaaS theme)
   └── frontend/components/      (Sidebar, headers, KPI cards, badges, citations, quiz/notes renderers)
   │
   ▼  HTTP/JSON (API_BASE_URL=http://api:8000 in Docker, http://localhost:8000 locally)
FastAPI Backend (/api/*)
```

## Page Inventory

| Entrypoint | Purpose | Role / Auth | Primary Backend Endpoints |
| :--- | :--- | :--- | :--- |
| `Home.py` | Landing workspace overview & quick navigation | Public (`GET /api/health`) | `GET /api/health`, `GET /api/auth/me` |
| `1_Dashboard.py` | System readiness, recent docs & pending approvals | Public health + Teacher KPIs | `GET /api/health`, `GET /api/documents`, `GET /api/approvals/pending` |
| `2_Upload_Documents.py` | PDF upload, validation, indexing progress & inspection | Teacher required | `POST /api/documents/upload`, `GET /api/documents/{id}`, `GET /api/documents` |
| `3_Study_Materials.py` | Preview RAG retrieval, trigger generation, inspect notes & citations | Inspect/Preview public; Run requires Teacher | `POST /api/generation/preview`, `POST /api/generation/run`, `GET /api/generation/{id}/result` |
| `4_Quiz_Generator.py` | Generate MCQ/descriptive quizzes & inspect answer keys/A2A review | Inspect public; Run requires Teacher | `POST /api/generation/run`, `GET /api/generation/{id}/result` |
| `5_Take_Quiz.py` | One-question-at-a-time interactive quiz runner & MCQ score breakdown | Public (`result` endpoint) | `GET /api/generation/{id}/result` |
| `6_Teacher_Approvals.py` | HITL queue, grounded content/A2A review & Approve/Revision/Reject | Teacher required | `GET /api/approvals/pending`, `GET /api/approvals/{id}`, `POST /api/approvals/{id}/decision`, `GET /api/approvals/{id}/history`, `GET /api/automation/status/{id}` |
| `7_Workflow_Monitor.py` | Pipeline trace: RAG, CrewAI agents, LangGraph history, approvals & n8n status | Workflow/Agents public; History/Automation require Teacher | `GET /api/generation/{id}/workflow`, `GET /api/generation/{id}/agents`, `GET /api/approvals/{id}/history`, `GET /api/automation/status/{id}` |
| `8_Document_Library.py` | Searchable textbook library, metadata inspector & delete dialog | Teacher required | `GET /api/documents`, `GET /api/documents/{id}`, `DELETE /api/documents/{id}` |

## Security & Role Boundary

- **No Hardcoded Secrets:** `TEACHER_API_KEY` is never stored in `frontend/` source code, Dockerfiles, or environment variables.
- **Session-Scoped Credential Verification:** Teachers sign in from the sidebar form (`Verify & Sign In`), which verifies the key live against `GET /api/auth/me`.
- **Role Isolation:** Switching `Workspace Role` to **Student** stops `get_api_client()` from attaching `X-Teacher-API-Key` to any outgoing HTTP request, preventing access to teacher-protected routes (`/api/documents`, `/api/approvals`, `/api/automation`, `/api/generation/run`).

## Explicit Backend Gaps & Design Decisions

To preserve existing backend integrity without fabricating metrics or fake endpoints:

1. **No Global Generation Listing Endpoint (`GET /api/generation`):** The Dashboard displays exact counts from `GET /api/documents`, `GET /api/approvals/pending`, `GET /api/health`, and the active session's tracked request IDs rather than inventing historical totals.
2. **No Persisted Quiz Submission Endpoint (`POST /api/quiz/submit`):** `Take Quiz` evaluates MCQ answers locally against backend-verified `QuizQuestion.correct_answer` values and renders backend model answers + explanations for descriptive questions, clearly labeling this scope on the page.
3. **No Student Authentication:** Student view operates without credentials on public read/preview endpoints until student auth is introduced in a future backend phase.

## Testing & Verification

- **Unit Tests (`tests/unit/frontend/test_api_client_and_auth.py`):** Tests `FrontendConfig` environment parsing, `EduAgentAPIClient` headers/payloads/error normalization/timeouts using `httpx.MockTransport`, `auth.py` session boundaries, and HTML-escaped status badges.
- **FastAPI Integration Tests (`tests/integration/frontend/test_frontend_backend_integration.py`):** Exercises `EduAgentAPIClient` directly against an isolated FastAPI `create_app()` instance (`/api/health`, `/api/auth/me`, `/api/documents`, `/api/approvals/pending`, 401/404 error parsing).
- **UI Page Tests (`tests/integration/frontend/test_streamlit_pages.py`):** Uses `streamlit.testing.v1.AppTest` across `Home.py` and all 8 pages covering Student auth gates, Teacher views, quiz runner state/scoring, validation errors on empty rejection reasons, and document metadata inspection.
