# n8n workflows

The exported, importable workflow is `n8n/workflows/eduagent_approved_content_delivery.json`.

Flow:

1. **Webhook Trigger** (`POST /webhook/eduagent-delivery`) with `X-N8N-Secret`
   header authentication (`httpHeaderAuth` credential).
2. **Validate Request Payload** (`request_id`, `recipient_email`, `execution_id`).
3. **Notify Execution Started** (`POST /api/automation/callbacks`).
4. **Fetch Approved Content** (`GET /api/automation/approved-content/{request_id}`)
   - strictly rejects unapproved, pending, or rejected materials.
5. **Verify Teacher Approval** IF node - notifies policy violation on failure.
6. **Format Email & Token** - renders `StudyNotes` and `QuizGeneration` HTML with unique correlation token `EDU-<id>-<rand>`.
7. **Send Email via SMTP** - authoritative email sender using n8n's SMTP credential.
8. **Notify Email Sent** (`POST /api/automation/callbacks`).
9. **Bounded IMAP Verification Loop** - waits for mailbox ingestion and calls `POST /api/automation/verify-receipt` (up to `max_attempts=3`), triggering `receipt-verified` only when verified or `execution-failed` upon timeout.

Credentials are configured in n8n's credential manager and referenced by name.
The exported JSON must not contain passwords, tokens, or API keys.
