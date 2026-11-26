# RAG citation evidence - Phase 2

This folder contains **real execution output** from the Phase 2 pipeline. It was
produced by running `scripts/collect_phase2_evidence.py` against the committed
sample PDFs.

## Status

| Evidence | Status | Notes |
|---|---|---|
| PDF ingestion and page metadata | **Complete** | Real PyMuPDF extraction, page numbers preserved |
| Page-aware chunking | **Complete** | Real chunks with stable IDs and sections |
| Citation verification | **Complete** | Every citation traced back to its chunk metadata |
| Duplicate-upload detection | **Complete** | Verified in the offline pipeline smoke run |
| Storage/retrieval/threshold smoke test | **Complete, offline only** | Deterministic lexical embedder, **not Gemini** |
| Real Gemini embeddings + semantic retrieval | **Pending credentials** | No `GOOGLE_API_KEY` / `GEMINI_API_KEY` configured |
| Live Gemini integration test | **Skipped** | `tests/integration/rag/test_live_gemini.py` |

## Files

| File | Contents |
|---|---|
| `ingestion_report.json` | Per-document SHA-256, page counts, empty/image-only pages, sections, every chunk with page/section/citation |
| `ingestion_report.md` | Human-readable ingestion summary and example citations |
| `citation_verification.json` | Every chunk's citation checked against the metadata it came from |
| `offline_pipeline_smoke.json` | Relevant, multi-page, insufficient-evidence, isolation, and duplicate-upload scenarios using a deterministic lexical embedder |
| `retrieval_status.json` | Explicit pending-credentials status for live Gemini evidence |

> **Do not cite `offline_pipeline_smoke.json` as Gemini semantic retrieval.**
> Its `embedding_provider` field states that it uses a deterministic lexical
> baseline. It proves the storage, filtering, threshold, citation, and
> insufficient-evidence code paths work; it does not prove Gemini quality.

## Reproduce

```bash
# Always: real ingestion, chunking, and citation evidence
.venv/bin/python scripts/collect_phase2_evidence.py

# Live Gemini evidence (only when a key exists)
GOOGLE_API_KEY=... .venv/bin/python scripts/collect_phase2_evidence.py
GOOGLE_API_KEY=... .venv/bin/python -m pytest tests/integration/rag -m live -v
```

When a real key is configured, the script writes
`live_retrieval_report.json` and sets `retrieval_status.json` to `completed`.
