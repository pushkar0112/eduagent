# n8n workflows

The exported, importable workflow is added in **Phase 7** as
`eduagent_workflow.json`.

Planned flow:

1. **Webhook Trigger** (`POST /webhook/eduagent-generate`) with shared-secret
   header validation.
2. **Validate** required fields (document ID, chapter, difficulty, question
   count, request ID).
3. **HTTP Request** to the FastAPI backend (`POST /api/generate`).
4. **Result tracking** (`GET /api/requests/{request_id}`) until the workflow
   reaches the approval gate.
5. **Approval check** (`GET /api/requests/{request_id}/approval`) - abort email
   if not approved.
6. **Gmail/SMTP** delivery of the approved study material and quiz.
7. **Record execution** back to the backend and write an execution record.

Credentials are configured in n8n's credential manager and referenced by name.
The exported JSON must not contain passwords, tokens, or API keys.
