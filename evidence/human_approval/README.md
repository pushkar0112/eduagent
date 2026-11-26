# Human approval evidence (pending Phase 6)

Expected artifacts:

- `approval_<request_id>.json` - request ID, teacher identity, decision
  (`approved`), timestamp, comments, workflow checkpoint/thread ID.
- `rejection_<request_id>.json` - decision (`rejected`), teacher comments,
  revision stage the request returned to, timestamp.
- `approval_screen.png` / `rejection_screen.png` - real screenshots of the
  Streamlit Teacher Approval page (Phase 8) during the recorded runs.
- `decision_log.jsonl` - append-only decision log.

The JSON records are written by the backend; screenshots must be captured from
the running UI. No synthetic or edited screenshots.
