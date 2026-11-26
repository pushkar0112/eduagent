# Integration tests

Reserved for tests that exercise real multi-process and external integrations:

- A2A specialist process discovery and task exchange (Phase 5)
- LangGraph interrupt/resume with persistent checkpoints (Phase 6)
- n8n webhook trigger and result recording (Phase 7)
- Real SMTP delivery plus IMAP inbox receipt verification (Phase 7)

These tests are marked `@pytest.mark.integration` / `@pytest.mark.live` and are
skipped automatically when required credentials or services are absent. They
are never replaced by mocks in the final evidence run.
