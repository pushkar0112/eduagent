# A2A exchange evidence (pending Phase 5)

Expected artifacts once Phase 5 is complete:

- `agent_card.json` - card fetched from the running specialist at
  `http://localhost:9000/.well-known/agent-card.json` (or the SDK's current
  discovery path).
- `request_<task_id>.json` - task ID, context/request ID, sender identity,
  question, evidence passages, timestamp.
- `response_<task_id>.json` - specialist verdict, rationale, missing/conflicting
  evidence, task state, timestamp.
- `exchange_log.jsonl` - append-only log of real HTTP exchanges between the main
  process (port 8000) and the specialist process (port 9000).

Must be produced by two separate OS processes over HTTP. A local function call
is not acceptable evidence.
