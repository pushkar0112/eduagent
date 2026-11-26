# EduAgent - Multi-Agent Study Material & Quiz Generator with RAG

> **Assignment:** Multi-Agent Systems with RAG
> **Problem statement 2:** Study Material and Quiz Generator
> **Status:** Phase 1 of 10 complete - foundation, configuration, database base, API shell, and tests. RAG, agents, LangGraph, A2A, n8n, email, and UI follow in Phases 2-10.

EduAgent is an end-to-end educational application in which a teacher uploads a
course PDF and receives grounded study notes plus MCQ and descriptive questions.
Three CrewAI agents collaborate under LangGraph orchestration, an independent
A2A specialist verifies questionable answers, and nothing is finalized or
emailed until the teacher explicitly approves it.

The project is built to be **demonstrable with real evidence**: real Gemini
calls, real Chroma retrieval, real A2A HTTP traffic between separate processes,
real n8n executions, and real email verified in an inbox via IMAP.

---

## 1. Problem statement

Teachers need study material and assessments that are faithful to their own
course documents. Generic LLM output is fast but frequently hallucinated,
uncited, and hard to audit. EduAgent addresses this with:

- retrieval-grounded generation over the uploaded PDF,
- mandatory citations with document, page, and section,
- an adversarial reviewer agent that rejects unsupported questions,
- external specialist verification over A2A,
- explicit conflict handling instead of arbitrary answers,
- and a human teacher who must approve the final material.

---

## 2. Feature status

| Capability | Target | Status |
|---|---|---|
| Python 3.11 project, typed settings, logging, SQLite base | Phase 1 | **Implemented** |
| FastAPI app with health, request tracing, structured errors | Phase 1 | **Implemented** |
| Teacher API-key authorization (approval endpoints) | Phase 1 | **Implemented** |
| Pytest unit suite + isolated test configuration | Phase 1 | **Implemented** |
| PDF ingestion with PyMuPDF, page-preserving chunks | Phase 2 | Planned |
| Gemini embeddings + persistent ChromaDB | Phase 2 | Planned |
| Similarity retrieval, top-k, metadata filters, citations | Phase 2 | Planned |
| CrewAI Content Analyst / Quiz Creator / Accuracy Reviewer | Phase 3 | Planned |
| LangGraph typed state, conditional edges, revision loop, checkpoints | Phase 4 | Planned |
| A2A specialist server + client in separate processes | Phase 5 | Planned |
| Conflict scenarios, escalation, human approval interrupt/resume | Phase 6 | Planned |
| n8n workflow export, real Gmail SMTP + IMAP receipt verification | Phase 7 | Planned |
| Streamlit dashboard (8 pages) | Phase 8 | Planned |
| Integration tests and curated evidence | Phase 9 | Planned |
| Final documentation, diagram, GitHub submission | Phase 10 | Planned |

Only the rows marked **Implemented** are claimed as working today. Everything
else is tracked openly rather than presented as complete.

---

## 3. Agent responsibilities (Phase 3 target)

| Agent | Responsibility | Hard rule |
|---|---|---|
| **Content Analyst** | Retrieve passages, identify topics/subtopics, write structured notes with source citations | No claim without retrieved evidence |
| **Quiz Creator** | Produce MCQs and descriptive questions at Easy/Medium/Hard with answers, explanations, citations | Every question cites retrieved passages |
| **Accuracy Reviewer** | Verify answers against evidence, check options, detect ambiguity/missing citations/conflicts, request revisions, consult A2A specialist, escalate | Unsupported questions can never be silently accepted |

The specialist runs separately:

| Service | Responsibility |
|---|---|
| **Question Verification Specialist** (A2A, port 9000) | Independently judge whether an answer is supported by supplied evidence and return a structured verdict |

---

## 4. Architecture

The full target diagram (Mermaid) lives in [`docs/architecture.md`](docs/architecture.md).
High-level flow:

```mermaid
flowchart LR
    T[Teacher] --> ST[Streamlit]
    ST --> API[FastAPI :8000]
    N8N[n8n] --> API
    API --> LG[LangGraph orchestrator]
    LG --> CA[Content Analyst]
    CA --> QC[Quiz Creator]
    QC --> AR[Accuracy Reviewer]
    AR <-->|A2A over HTTP| SP[Specialist :9000]
    LG --> RAG[RAG + ChromaDB]
    LG --> DB[(SQLite)]
    LG --> AP[Teacher approval]
    AP --> EM[Email + IMAP receipt proof]
```

Key design commitments:

1. Every generated artifact carries a verifiable citation.
2. Unsupported content triggers a **bounded** revision loop, then escalation.
3. Conflicting evidence is surfaced with both sources, never silently resolved.
4. Finalization and email are impossible without a persisted teacher approval.
5. A2A, n8n, and email receipt are real integrations, not mocks.

---

## 5. Technology stack

| Component | Technology | Version installed (Phase 1) |
|---|---|---|
| Language | Python | 3.11.17 |
| Agent framework | CrewAI | 1.15.45 |
| Orchestration | LangGraph | 1.2.24 |
| A2A | Official `a2a-sdk` | 1.3.1 |
| LLM | Google Gemini `gemini-2.5-flash` | `google-genai` 3.6.1 |
| Embeddings | Gemini `gemini-embedding-001` | `langchain-google-genai` 4.5.3 |
| Vector DB | ChromaDB | 1.5.9 |
| PDF | PyMuPDF | 2.2 |
| Backend | FastAPI | 0.165.0 |
| Frontend | Streamlit | 1.67.0 |
| Automation | n8n | Docker image `n8nio/n8n` |
| Database | SQLite + SQLAlchemy | 2.1.9 |
| Email | Gmail SMTP + IMAP verification | stdlib `smtplib` / `imaplib` |
| Validation | Pydantic / pydantic-settings | 2.12.5 / 2.16.3 |
| Testing | Pytest | 9.2.0 |
| Containers | Docker + Compose | Docker 29.8, Compose v5.6 |

Exact pinned versions are in [`requirements.txt`](requirements.txt) and
[`requirements-dev.txt`](requirements-dev.txt). The unconstrained direct
dependencies live in `requirements.in` / `requirements-dev.in`.

> **Compatibility note:** package versions above are the ones resolved and
> import-verified on this machine in November 2026. Where a library's API has
> changed (for example CrewAI 1.x, LangGraph 1.x, `a2a-sdk` 1.x), later phases
> inspect the installed SDK rather than assuming older APIs.

---

## 6. Repository structure

```text
EduAgent/
├── app/
│   ├── main.py               # FastAPI factory, middleware, error handlers
│   ├── config.py             # Pydantic Settings (all env vars, no secrets in code)
│   ├── logging_config.py     # console + rotating file logging
│   ├── version.py
│   ├── api/
│   │   ├── deps.py           # teacher API-key auth, n8n shared-secret auth
│   │   └── health.py         # /api/health, /api/auth/me
│   ├── db/
│   │   ├── base.py           # declarative base, UUID + timestamp mixins
│   │   └── session.py        # engine, session factory, SQLite pragmas
│   ├── models/               # SQLAlchemy models (Phase 2+)
│   ├── schemas/              # Pydantic request/response schemas
│   ├── rag/                  # ingestion, embeddings, retrieval, citations (Phase 2)
│   ├── agents/               # CrewAI agents (Phase 3)
│   ├── workflow/             # LangGraph state + graph (Phase 4)
│   ├── a2a/                  # specialist server/client (Phase 5)
│   ├── services/             # email, n8n, evidence writers (Phase 6-7)
│   └── utils/
├── frontend/                 # Streamlit app (Phase 8)
├── n8n/                      # exported workflow JSON (Phase 7)
├── sample_documents/         # original sample PDFs (Phase 2)
├── evidence/                 # real execution artifacts, by category
│   ├── rag_citations/
│   ├── a2a_exchange/
│   ├── conflict_resolution/
│   ├── human_approval/
│   └── email_receipt/
├── tests/
│   ├── unit/                 # fast, credential-free tests
│   └── integration/          # multi-process / live tests (Phase 5+)
├── docs/architecture.md
├── scripts/check_env.py
├── Dockerfile
├── docker-compose.yml
├── requirements.in / requirements.txt
├── requirements-dev.in / requirements-dev.txt
├── .env.example
├── pyproject.toml
├── Makefile
└── README.md
```

---

## 7. Phase 1 - what is genuinely implemented

1. **Python 3.11 environment** created with `uv` (`.venv`, Python 3.11.17).
2. **Pinned dependency set** compiled with `uv pip compile`; all mandatory
   libraries import successfully (`crewai`, `langgraph`, `a2a`, `chromadb`,
   `pymupdf`, `fastapi`, `streamlit`, ...).
3. **Typed configuration** (`app/config.py`) covering Gemini, Chroma, SQLite,
   LangGraph checkpoints, A2A, teacher auth, SMTP, IMAP, n8n, upload limits, and
   revision limits. Secrets use `SecretStr`; `public_summary()` never exposes
   them.
4. **Logging** to console and rotating `logs/eduagent.log`.
5. **Database foundation**: SQLAlchemy 2.x declarative base, UUID and timestamp
   mixins, SQLite engine with foreign keys + WAL, session dependency.
6. **FastAPI application** with:
   - `GET /api/health` - real database and storage checks, integration
     configuration status,
   - `GET /api/auth/me` - teacher authentication smoke test,
   - request IDs (`X-Request-ID`) and timing (`X-Process-Time-Ms`),
   - structured JSON errors for HTTP, validation, and unhandled exceptions,
   - CORS for the future Streamlit frontend.
7. **Teacher authorization** via `X-Teacher-API-Key` or
   `Authorization: Bearer <key>` using constant-time comparison. Approval
   endpoints will depend on this.
8. **Test isolation**: every test gets a temporary SQLite DB and temporary
   upload/chroma/log/evidence directories.
9. **Docker foundation**: slim Python 3.11 image, non-root user,
   healthcheck, and a Compose stack with the API and n8n.
10. **Documentation**: this README, architecture diagram, evidence policy,
    environment template, and Makefile.

Not implemented yet (deliberately): PDF ingestion, embeddings, retrieval,
CrewAI agents, LangGraph graph, A2A service, approval UI, n8n workflow JSON,
email, Streamlit pages. See the roadmap.

---

## 8. Installation

### Prerequisites

- Python **3.11** (required; the project rejects 3.12+ for reproducibility)
- [`uv`](https://docs.astral.sh/uv/) (recommended) or plain `venv` + `pip`
- Docker + Docker Compose (optional, for the containerized stack and n8n)
- A Google AI Studio API key (needed from Phase 2)
- A Gmail account with an App Password (needed in Phase 7)

### Option A - uv (recommended)

```bash
git clone <your-repo-url> EduAgent-Multi-Agent-RAG
cd EduAgent-Multi-Agent-RAG

uv python install 3.11
uv venv --python 3.11 .venv
source .venv/bin/activate
uv pip install -r requirements-dev.txt
```

Or simply:

```bash
make setup
```

### Option B - standard venv

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
```

### Verify the environment

```bash
python --version                 # Python 3.11.x
python scripts/check_env.py      # prints non-secret config status
```

---

## 9. Configuration

```bash
cp .env.example .env
```

Edit `.env`. Never commit it. Key variables:

| Variable | Purpose | Phase |
|---|---|---|
| `GOOGLE_API_KEY` | Gemini generation + embeddings | 2 |
| `GEMINI_MODEL` / `GEMINI_EMBEDDING_MODEL` | Model selection (`gemini-2.5-flash`, `gemini-embedding-001`) | 2 |
| `CHROMA_PERSIST_DIR`, `CHROMA_COLLECTION` | Persistent vector store | 2 |
| `RETRIEVAL_TOP_K`, `RETRIEVAL_MIN_SCORE` | Retrieval tuning | 2 |
| `CHUNK_SIZE`, `CHUNK_OVERLAP` | Chunking | 2 |
| `DATABASE_URL` | SQLite connection string | 1 |
| `CHECKPOINT_DB_PATH` | LangGraph checkpoint database | 4 |
| `A2A_SPECIALIST_URL` | Specialist process URL (`http://localhost:9000`) | 5 |
| `TEACHER_API_KEY` | Required for approval/rejection | 1 |
| `SMTP_*`, `EMAIL_TEST_INBOX` | Gmail SMTP delivery | 7 |
| `IMAP_*` | Actual inbox receipt verification | 7 |
| `N8N_WEBHOOK_URL`, `N8N_SHARED_SECRET` | n8n integration | 7 |
| `MAX_REVISION_ATTEMPTS` | Bounded conflict loop | 4 |

Generate a strong teacher key:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Configuration is validated at startup (for example `CHUNK_OVERLAP` must be
smaller than `CHUNK_SIZE`). Invalid configuration fails fast with a clear error.

---

## 10. Running the backend

```bash
make run
# or
.venv/bin/uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Check it:

```bash
curl -s http://localhost:8000/api/health | python -m json.tool
curl -s http://localhost:8000/api/auth/me \
  -H "X-Teacher-API-Key: $TEACHER_API_KEY"
```

- Swagger UI: <http://localhost:8000/docs>
- Health: <http://localhost:8000/api/health>
- OpenAPI: <http://localhost:8000/openapi.json>

Without credentials, `/api/health` reports `gemini`, `email`, and `inbox`
components as `not_configured`. That is expected in Phase 1 and does not make
the service unhealthy.

### Docker

```bash
cp .env.example .env
docker compose up --build
```

This starts the API on `:8000` and n8n on `:5678`. The Streamlit and A2A
services are added to Compose in Phases 5 and 8.

---

## 11. Testing

```bash
make test          # unit tests only (no credentials, fast)
make test-all      # full suite as it grows
```

Phase 1 result:

```text
21 passed
```

Covered:

- health endpoint shape, real DB check, storage check, config flags,
- request-ID propagation and generated IDs,
- teacher auth: missing key, wrong key, header key, bearer token,
- structured 404 errors,
- settings validation (chunk overlap, revision limits, log level, empty values),
- `.env.example` is loadable exactly as shipped,
- production refuses the default teacher key,
- CORS parsing (comma-separated and JSON),
- secret redaction in `public_summary()`,
- evidence directory creation,
- root metadata endpoint.

Live integration tests (Gemini, A2A, n8n, email/IMAP) will be marked
`@pytest.mark.live` / `@pytest.mark.integration` and separated from unit tests.

---

## 12. Roadmap

| Phase | Deliverable | Exit criteria |
|---|---|---|
| 1 | Foundation | Env, config, API shell, tests green (**done**) |
| 2 | RAG | Real PDF ingestion, page-preserving chunks, Gemini embeddings, Chroma retrieval, verified citations, insufficient-evidence handling |
| 3 | Agents | Three CrewAI agents produce structured, cited outputs |
| 4 | LangGraph | Typed state, conditional edges, bounded revision loop, SQLite checkpointer |
| 5 | A2A | Separate specialist process, real HTTP task exchange, evidence logs |
| 6 | Conflicts + approval | Two conflict scenarios, interrupt/resume approval, rejection rework |
| 7 | n8n + email | Exported workflow, approval gate, real email, IMAP receipt proof |
| 8 | Frontend | Eight Streamlit pages backed entirely by API state |
| 9 | Integration + evidence | Live tests and curated artifacts in `evidence/` |
| 10 | Documentation | Final README, diagram, repository hygiene |

Each phase ends with inspection, implementation, tests, fixes, an honest
completion report, and a list of any manual/credential actions still required.

---

## 13. Evidence policy

`evidence/` is reserved for **real** artifacts produced by running the system:

- retrieved passages and citations,
- actual A2A request/response pairs between processes,
- reviewer/specialist conflict decisions,
- teacher approval and rejection records/screenshots,
- sent-email metadata plus IMAP-verified inbox receipt.

No fabricated screenshots, no hand-written "logs", no mocks presented as
integrations. If a credential is missing, the relevant evidence stays marked
pending. See [`evidence/README.md`](evidence/README.md).

---

## 14. Security and privacy

- All secrets come from environment variables; `.env` is gitignored.
- `SecretStr` prevents accidental logging of keys and passwords.
- Teacher approval requires a constant-time-compared API key.
- n8n requests will require a shared secret.
- Uploaded documents are stored outside version control (`data/uploads/`).
- Evidence is redacted before commit (no tokens, app passwords, or unrelated
  personal data).
- The Docker image runs as a non-root user.

Before publishing, verify with:

```bash
git status --ignored
git grep -nE "(AIza[0-9A-Za-z_-]{20,}|app_password|BEGIN PRIVATE KEY)"
```

---

## 15. Limitations (current)

- Only Phase 1 exists; generation, retrieval, agents, approval, n8n, email, and
  UI are not yet available.
- SQLite is used for local/academic deployment; it is not intended for
  high-concurrency production use.
- Gemini model availability, quotas, and SDK behavior can change; models are
  configurable via environment variables.
- Email verification depends on IMAP access to the test inbox; Gmail requires
  an App Password and IMAP enabled.
- Sample documents and evidence are produced in later phases.

---

## 16. License

MIT. Sample educational content is original and authored for this assignment.
