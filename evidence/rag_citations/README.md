# RAG citation evidence (pending Phase 2)

Expected artifacts once Phase 2 is complete:

- `ingestion_report.json` - document, page count, chunk count, metadata sample.
- `retrieval_examples.json` - query, top-k passages, similarity scores, chunk IDs.
- `citation_examples.md` - generated note/question with verified
  `[Source: file.pdf, Page N, Section: ...]` citations traced back to chunks.
- `insufficient_evidence_example.json` - query that returns no adequate evidence
  and the explicit "insufficient evidence" response (no invented citation).

Populate by running the real ingestion + retrieval pipeline. Do not hand-write.
