# Email receipt evidence (pending Phase 7)

A successful SMTP handoff or an n8n "sent" status is **not** sufficient. This
folder must contain proof of actual inbox receipt.

Expected artifacts:

- `sent_email_<request_id>.json` - recipient, subject, message ID, SMTP/n8n
  timestamp, approval reference.
- `inbox_receipt_<request_id>.json` - IMAP search result proving the message is
  present in the test inbox: folder, UID, message ID, subject, from, to,
  received timestamp, matched headers.
- `inbox_receipt_<request_id>.png` - redacted screenshot of the received email.
- `verification_log.jsonl` - append-only verification attempts and outcomes.

Redact passwords, tokens, and unrelated personal information before committing.
Never commit Gmail app passwords or OAuth tokens.
