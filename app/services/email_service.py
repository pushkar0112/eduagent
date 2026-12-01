"""Email delivery and independent IMAP receipt verification service."""

from __future__ import annotations

import email
import imaplib
import smtplib
import time
import uuid
from datetime import UTC, datetime
from email.header import decode_header
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any

from app.config import Settings, get_settings
from app.logging_config import get_logger

logger = get_logger(__name__)


def generate_correlation_token(request_id: str) -> str:
    """Generate a high-entropy unique correlation token to track email in inbox."""
    short_uuid = uuid.uuid4().hex[:12]
    return f"EDU-{request_id[:8]}-{short_uuid}"


def build_email_html(
    chapter_topic: str,
    notes_json: dict[str, Any],
    quiz_json: dict[str, Any],
    citations: list[dict[str, Any]],
    correlation_token: str,
) -> str:
    """Format human-approved study material, quiz questions, and citations into HTML."""
    notes_content = (
        notes_json.get("chapter_summary")
        or notes_json.get("content")
        or notes_json.get("summary")
        or ""
    )
    learning_objectives = notes_json.get("learning_objectives", [])
    key_concepts = notes_json.get("key_points") or notes_json.get("key_concepts", [])
    topic_explanations = notes_json.get("topic_explanations", [])

    obj_items = []
    for obj in learning_objectives:
        if isinstance(obj, dict):
            level = obj.get("taxonomy_level", "")
            text = obj.get("objective", "")
            obj_items.append(f"<li>{f'[{level}] ' if level else ''}{text}</li>")
        else:
            obj_items.append(f"<li>{obj}</li>")
    obj_html = "".join(obj_items)

    concepts_html = "".join(f"<li>{c}</li>" for c in key_concepts)

    topics_html = ""
    for t in topic_explanations:
        if isinstance(t, dict):
            t_title = t.get("topic", "")
            t_exp = t.get("explanation", "")
            t_cits = ", ".join(t.get("citations", []))
            topics_html += f"""
            <div style="margin-bottom: 12px; padding: 12px; background: #f8fafc; border-radius: 6px;">
                <h4 style="margin: 0 0 6px; color: #1e293b;">{t_title}</h4>
                <p style="margin: 0 0 6px;">{t_exp}</p>
                {f'<p style="margin: 0; font-size: 0.8em; color: #64748b;">Sources: {t_cits}</p>' if t_cits else ""}
            </div>
            """

    questions = quiz_json.get("questions", [])
    questions_html = ""
    for idx, q in enumerate(questions, start=1):
        q_text = q.get("question_text") or q.get("question", "")
        q_type = q.get("question_type", "MCQ")
        options = q.get("options") or []
        correct = q.get("correct_answer", "")
        explanation = q.get("explanation", "")

        options_html = ""
        if options:
            opt_items = []
            for opt in options:
                if isinstance(opt, dict):
                    opt_items.append(
                        f"<li><strong>{opt.get('identifier', '')}.</strong> {opt.get('text', '')}</li>"
                    )
                else:
                    opt_items.append(f"<li>{opt}</li>")
            options_html = "<ul>" + "".join(opt_items) + "</ul>"

        questions_html += f"""
        <div style="margin-bottom: 16px; padding: 12px; background: #fdfdfd; border-left: 4px solid #4f46e5; border-radius: 4px;">
            <p><strong>Q{idx} ({q_type}):</strong> {q_text}</p>
            {options_html}
            <p style="color: #059669; font-weight: 500;"><strong>Answer:</strong> {correct}</p>
            <p style="color: #4b5563; font-size: 0.9em;"><em>Explanation:</em> {explanation}</p>
        </div>
        """

    citations_html = ""
    if citations:
        cit_items = []
        for c in citations:
            if isinstance(c, dict):
                if c.get("citation"):
                    cit_items.append(f"<li>{c['citation']}</li>")
                else:
                    cit_items.append(
                        f"<li>Page {c.get('page_number', '?')}: {c.get('snippet', '')[:140]}</li>"
                    )
            else:
                cit_items.append(f"<li>{c}</li>")
        citations_items = "".join(cit_items)
        citations_html = f"""
        <h3 style="color: #1f2937; margin-top: 24px;">Source Citations</h3>
        <ul style="color: #4b5563; font-size: 0.85em;">
            {citations_items}
        </ul>
        """

    return f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <title>EduAgent Study Materials: {chapter_topic}</title>
</head>
<body style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; line-height: 1.6; color: #111827; max-width: 720px; margin: 0 auto; padding: 24px;">
    <div style="background: #4f46e5; color: white; padding: 20px 24px; border-radius: 8px 8px 0 0;">
        <h1 style="margin: 0; font-size: 24px;">EduAgent Study Material</h1>
        <p style="margin: 6px 0 0; opacity: 0.9;">Teacher-Approved Content for <strong>{chapter_topic}</strong></p>
    </div>
    <div style="padding: 24px; border: 1px solid #e5e7eb; border-top: none; border-radius: 0 0 8px 8px;">
        <p style="font-size: 0.85em; color: #6b7280; margin-bottom: 20px;">
            Correlation Token: <code style="background: #f3f4f6; padding: 2px 6px; border-radius: 4px;">{correlation_token}</code>
        </p>

        {f'<h3 style="color: #1f2937;">Learning Objectives</h3><ul>{obj_html}</ul>' if obj_html else ""}
        {f'<h3 style="color: #1f2937;">Key Points</h3><ul>{concepts_html}</ul>' if concepts_html else ""}

        <h3 style="color: #1f2937;">Study Notes</h3>
        <div style="background: #f9fafb; padding: 16px; border-radius: 6px; white-space: pre-wrap; font-size: 0.95em;">
{notes_content}
        </div>
        {topics_html}

        <h3 style="color: #1f2937; margin-top: 24px;">Practice Quiz</h3>
        {questions_html}

        {citations_html}

        <hr style="border: none; border-top: 1px solid #e5e7eb; margin: 32px 0 16px;" />
        <p style="font-size: 0.75em; color: #9ca3af; text-align: center;">
            Generated and verified by EduAgent Multi-Agent Workflow. Formally approved by Course Instructor.
        </p>
    </div>
</body>
</html>"""


class EmailService:
    """Handles sending email notifications and independently verifying inbox receipt."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def send_study_materials(
        self,
        recipient_email: str,
        chapter_topic: str,
        notes_json: dict[str, Any],
        quiz_json: dict[str, Any],
        citations: list[dict[str, Any]],
        correlation_token: str,
    ) -> dict[str, Any]:
        """Send teacher-approved study materials via SMTP with tracking correlation token."""
        subject = f"[EduAgent] Study Materials & Quiz: {chapter_topic} [{correlation_token}]"
        html_body = build_email_html(
            chapter_topic, notes_json, quiz_json, citations, correlation_token
        )

        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = self.settings.smtp_from_email or "eduagent@example.com"
        msg["To"] = recipient_email
        msg["X-Correlation-Token"] = correlation_token
        message_id = f"<{correlation_token}@{self.settings.smtp_host}>"
        msg["Message-ID"] = message_id

        text_fallback = (
            f"EduAgent Study Materials: {chapter_topic}\n\n"
            f"Token: {correlation_token}\n\n"
            f"Please view this email in an HTML-compatible client to see complete notes and quiz."
        )
        msg.attach(MIMEText(text_fallback, "plain"))
        msg.attach(MIMEText(html_body, "html"))

        if not self.settings.smtp_configured:
            logger.warning(
                "SMTP is not configured in environment. Simulating send for token %s to %s",
                correlation_token,
                recipient_email,
            )
            return {
                "status": "SENT",
                "message_id": message_id,
                "correlation_token": correlation_token,
                "sent_at": datetime.now(UTC),
                "is_simulated": True,
            }

        try:
            with smtplib.SMTP(self.settings.smtp_host, self.settings.smtp_port) as server:
                if self.settings.smtp_use_tls:
                    server.starttls()
                if self.settings.smtp_password:
                    server.login(
                        self.settings.smtp_username or "",
                        self.settings.smtp_password.get_secret_value(),
                    )
                server.send_message(msg)

            logger.info(
                "Email delivered via SMTP to %s (token=%s)", recipient_email, correlation_token
            )
            return {
                "status": "SENT",
                "message_id": message_id,
                "correlation_token": correlation_token,
                "sent_at": datetime.now(UTC),
                "is_simulated": False,
            }
        except Exception as e:
            logger.error("Failed to send email to %s: %s", recipient_email, e)
            raise RuntimeError(f"SMTP delivery failed: {e}") from e

    def verify_inbox_receipt(
        self,
        correlation_token: str,
        expected_recipient: str | None = None,
        timeout_seconds: int | None = None,
        poll_interval: float = 3.0,
    ) -> dict[str, Any]:
        """Query IMAP inbox searching for correlation token to verify actual receipt.

        Distinct from SMTP send: proves delivery reached recipient's mailbox.
        Never manufactures receipt evidence when IMAP is not configured or message is not found.
        """
        if not self.settings.imap_configured:
            logger.warning(
                "IMAP is not configured in environment. Verification cannot be confirmed."
            )
            return {
                "verified": False,
                "verification_method": "IMAP_NOT_CONFIGURED",
                "received_at": None,
                "details": {
                    "error": "IMAP inbox credentials are not configured on server. Verification pending configuration."
                },
            }

        timeout = timeout_seconds or self.settings.imap_search_timeout_seconds
        start_time = time.time()
        last_error: str | None = None

        while time.time() - start_time < timeout:
            try:
                if self.settings.imap_use_ssl:
                    mail: imaplib.IMAP4 = imaplib.IMAP4_SSL(
                        self.settings.imap_host, self.settings.imap_port
                    )
                else:
                    mail = imaplib.IMAP4(self.settings.imap_host, self.settings.imap_port)
                mail.login(
                    self.settings.imap_username or "",
                    self.settings.imap_password.get_secret_value()
                    if self.settings.imap_password
                    else "",
                )
                mail.select(self.settings.imap_mailbox, readonly=True)

                # Search by subject or full body containing correlation_token
                typ, data = mail.search(None, f'(SUBJECT "{correlation_token}")')
                if typ == "OK" and data[0]:
                    msg_nums = data[0].split()
                    latest_num = msg_nums[-1]
                    _, msg_data = mail.fetch(latest_num, "(RFC822)")
                    raw_email = msg_data[0][1]
                    parsed_msg = email.message_from_bytes(raw_email)

                    subject_raw = parsed_msg.get("Subject", "")
                    subject, encoding = decode_header(subject_raw)[0]
                    if isinstance(subject, bytes):
                        subject = subject.decode(encoding or "utf-8", errors="replace")

                    actual_to = parsed_msg.get("To", "")
                    msg_id = parsed_msg.get("Message-ID")

                    mail.close()
                    mail.logout()

                    # Validate expected recipient if specified
                    if expected_recipient and expected_recipient.lower() not in actual_to.lower():
                        logger.warning(
                            "Found message with token %s but recipient mismatch: expected %s, found %s",
                            correlation_token,
                            expected_recipient,
                            actual_to,
                        )
                        return {
                            "verified": False,
                            "verification_method": "IMAP_SEARCH",
                            "received_at": None,
                            "details": {
                                "error": f"Recipient mismatch: expected '{expected_recipient}', found '{actual_to}' in email headers.",
                                "subject": subject,
                                "message_id": msg_id,
                            },
                        }

                    logger.info("IMAP receipt verified for token %s", correlation_token)
                    return {
                        "verified": True,
                        "verification_method": "IMAP_SEARCH",
                        "received_at": datetime.now(UTC),
                        "details": {
                            "subject": subject,
                            "message_id": msg_id,
                            "recipient": actual_to,
                            "date": parsed_msg.get("Date"),
                        },
                    }

                mail.close()
                mail.logout()
            except Exception as e:
                last_error = f"{type(e).__name__}: {e}"
                logger.debug("IMAP polling check attempt failed: %s", last_error)

            remaining = timeout - (time.time() - start_time)
            if remaining <= 0:
                break
            time.sleep(min(poll_interval, remaining))

        error_msg = (
            f"IMAP connection/search failed ({last_error})"
            if last_error
            else f"Timeout after {timeout}s waiting for email with token {correlation_token}"
        )
        return {
            "verified": False,
            "verification_method": "IMAP_SEARCH",
            "received_at": None,
            "details": {"error": error_msg},
        }
