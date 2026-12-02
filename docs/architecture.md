# EduAgent architecture

> Status: **Phases 1–7 are implemented.** PDF ingestion, chunking, persistent ChromaDB,
> 3 CrewAI agents, LangGraph StateGraph, A2A Question Verification Specialist,
> Human-in-the-Loop teacher approval interrupt/resume, n8n delivery automation,
> Gmail SMTP delivery, and Gmail IMAP receipt verification are implemented. Phase 8 (Streamlit UI) follows next.

## Target system

```mermaid
flowchart TB
    subgraph Client["Presentation"]
        ST["Streamlit Dashboard<br/>(upload, notes, quiz, agents,<br/>A2A logs, approval, monitoring)"]
    end

    subgraph Automation["Automation (n8n, port 5678)"]
        N8N["n8n Workflow<br/>headerAuth webhook -> validate -> callbacks<br/>-> fetch approved -> format HTML -> SMTP<br/>-> bounded poll verify-receipt -> callback"]
    end

    subgraph Backend["FastAPI backend (port 8000)"]
        API["REST API<br/>documents / rag / generation /<br/>approvals / automation"]
        AUTH["Teacher API-key & X-N8N-Secret auth"]
        LG["LangGraph Orchestrator<br/>typed shared state + conditional edges<br/>+ bounded revision loop + checkpointer<br/>+ interrupt() & Command(resume=...)"]
        CREW["CrewAI Crew<br/>Content Analyst -> Quiz Creator -> Accuracy Reviewer"]
        RAG["RAG pipeline<br/>PyMuPDF -> chunking -> Gemini embeddings<br/>-> ChromaDB -> cited retrieval"]
        EMAIL["EmailService<br/>MIME-aware IMAP verification"]
        DB[("SQLite + SQLAlchemy<br/>documents, requests, agents,<br/>approvals, executions, deliveries")]
        CKPT[("LangGraph checkpoints")]
    end

    subgraph Specialist["A2A specialist (separate process, port 9000)"]
        A2AS["Question Verification Specialist<br/>official A2A SDK server<br/>agent card + JSON-RPC tasks"]
    end

    subgraph External["External services"]
        GEM["Gemini API<br/>gemini-3.5-flash-lite + gemini-embedding-001"]
        SMTP["Gmail SMTP<br/>approved material"]
        IMAP["Gmail IMAP<br/>recipient receipt verification"]
        CHROMA[("ChromaDB<br/>persistent vector store")]
    end

    ST --> API
    API -->|POST /webhook/eduagent-delivery| N8N
    N8N -->|X-N8N-Secret| API
    API --> AUTH
    API --> LG
    API --> EMAIL
    LG --> CREW
    LG --> RAG
    CREW --> GEM
    RAG --> GEM
    RAG --> CHROMA
    LG <-->|"A2A JSON-RPC"| A2AS
    LG --> DB
    LG --> CKPT
    N8N --> SMTP
    SMTP --> IMAP
    EMAIL --> IMAP
```

## LangGraph workflow with Human-in-the-Loop Interrupt

```mermaid
stateDiagram-v2
    [*] --> RAGRetrieval
    RAGRetrieval --> ContentAnalyst: sufficient evidence
    RAGRetrieval --> Escalation: insufficient evidence
    ContentAnalyst --> QuizCreator
    QuizCreator --> AccuracyReviewer
    AccuracyReviewer --> A2ASpecialistVerification
    A2ASpecialistVerification --> DecisionRouter
    DecisionRouter --> Revision: NEEDS_REVISION (attempts < max)
    DecisionRouter --> Escalation: ESCALATE / Conflicting Evidence
    DecisionRouter --> HumanApprovalInterrupt: APPROVED (agents agree)
    HumanApprovalInterrupt --> TeacherDecision: pause for teacher input
    TeacherDecision --> Completion: APPROVE
    TeacherDecision --> Rejection: REJECT
    TeacherDecision --> Revision: REQUEST_REVISION (attempts < max)
    TeacherDecision --> Escalation: REQUEST_REVISION (attempts >= max)
    Revision --> AccuracyReviewer
    Completion --> [*]
    Rejection --> [*]
    Escalation --> [*]
```

`TeacherApproval` is implemented with LangGraph `interrupt()` and a persistent
checkpointer, so approval survives process restarts and is resumed explicitly
via `POST /api/approvals/{approval_id}/decision`.

## Phase status

| Component | Phase | Status |
|---|---|---|
| Python 3.11 env, config, logging, SQLite base, FastAPI health, auth | 1 | **Implemented** |
| PDF ingestion, chunking, Gemini embeddings, Chroma retrieval, citations | 2 | **Implemented** |
| CrewAI agents and collaboration | 3 | **Implemented** |
| LangGraph state, conditional routing, revision loop, checkpointer | 4 | **Implemented** |
| A2A specialist server/client (separate process) | 5 | **Implemented** |
| Conflict scenarios, human approval interrupt/resume | 6 | **Implemented** |
| n8n workflow, Gmail SMTP delivery + IMAP receipt verification | 7 | **Implemented** |
| Streamlit dashboard | 8 | Planned |
| Integration tests + evidence collection | 9 | Planned |
| Documentation, architecture diagram, GitHub submission | 10 | Planned |

## Data flow guarantees (design commitments)

1. **Grounded output only** - every note, question, answer, and explanation
   carries a citation of the form
   `[Source: file.pdf, Page N, Section: ...]` derived from stored chunk
   metadata, never invented by the LLM.
2. **No silent acceptance** - the Accuracy Reviewer cannot pass an unsupported
   question; it either triggers a bounded revision or escalates.
3. **No unapproved finalization** - the workflow cannot reach email delivery
   without a persisted teacher approval.
4. **No simulated integrations** - A2A is a real HTTP process; email receipt is
   verified through IMAP, not inferred from an SMTP 250 response.
