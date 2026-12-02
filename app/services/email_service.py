"""Email delivery and independent IMAP receipt verification service."""

from __future__ import annotations

import contextlib
import email
import imaplib
import re
import smtplib
import time
import uuid
from datetime import UTC, datetime
from email.header import decode_header
from email.message import Message
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import getaddresses, parsedate_to_datetime
from typing import Any

from app.config import Settings, get_settings
from app.logging_config import get_logger

logger = get_logger(__name__)


def _decode_mime_header(raw_value: str | None) -> str:
    """Decode full multi-part RFC 2047 MIME headers and collapse folded whitespace."""
    if not raw_value:
        return ""
    parts: list[str] = []
    for chunk, charset in decode_header(raw_value):
        if isinstance(chunk, bytes):
            encoding = charset or "utf-8"
            try:
                parts.append(chunk.decode(encoding, errors="replace"))
            except LookupError:
                parts.append(chunk.decode("utf-8", errors="replace"))
        else:
            parts.append(str(chunk))
    return re.sub(r"\s+", " ", "".join(parts)).strip()


def _extract_text_bodies(msg: Message) -> str:
    """Extract decoded plain-text and HTML body segments from a MIME email."""
    chunks: list[str] = []
    parts = msg.walk() if msg.is_multipart() else [msg]
    for part in parts:
        if part.is_multipart():
            continue
        if part.get_content_type() not in ("text/plain", "text/html"):
            continue
        payload = part.get_payload(decode=True)
        if payload is None:
            raw_payload = part.get_payload()
            if isinstance(raw_payload, str):
                chunks.append(raw_payload)
            continue
        charset = part.get_content_charset() or "utf-8"
        try:
            chunks.append(payload.decode(charset, errors="replace"))
        except LookupError:
            chunks.append(payload.decode("utf-8", errors="replace"))
    return "\n".join(chunks)


def _extract_recipient_addresses(msg: Message) -> list[str]:
    """Parse normalized email addresses from recipient delivery headers."""
    header_vals: list[str] = []
    for header in ("To", "Cc", "Delivered-To", "X-Original-To"):
        header_vals.extend(msg.get_all(header) or [])
    parsed = getaddresses(header_vals)
    seen: list[str] = []
    for _, addr in parsed:
        clean = addr.strip().lower()
        if clean and clean not in seen:
            seen.append(clean)
    return seen


def _parse_received_timestamp(msg: Message) -> datetime:
    """Parse email Date header into UTC datetime, defaulting safely to now."""
    raw_date = msg.get("Date")
    if raw_date:
        try:
            dt = parsedate_to_datetime(raw_date)
            if dt.tzinfo is None:
                return dt.replace(tzinfo=UTC)
            return dt.astimezone(UTC)
        except Exception:
            pass
    return datetime.now(UTC)


def _is_outbound_sent_copy(
    msg: Message,
    folder: str,
    imap_username: str | None,
    expected_recipient: str | None,
) -> tuple[bool, str | None]:
    """Reject sender's own outbound Sent Mail copies so they never count as inbox receipt."""
    folder_lower = folder.lower()
    if "sent" in folder_lower:
        return True, "Message resides in outbound Sent folder, not recipient inbox."

    delivered_to = [
        addr.lower() for _, addr in getaddresses(msg.get_all("Delivered-To") or []) if addr
    ]
    x_orig_to = [
        addr.lower() for _, addr in getaddresses(msg.get_all("X-Original-To") or []) if addr
    ]
    inbound_headers = set(delivered_to + x_orig_to)

    if (
        expected_recipient
        and imap_username
        and expected_recipient.strip().lower() != imap_username.strip().lower()
        and expected_recipient.strip().lower() not in inbound_headers
    ):
        return (
            True,
            (
                f"Configured IMAP mailbox ('{imap_username}') does not match expected recipient "
                f"('{expected_recipient}'), and no inbound Delivered-To header matches '{expected_recipient}'."
            ),
        )

    if "[gmail]/all mail" in folder_lower:
        received_headers = " ".join(msg.get_all("Received") or []).lower()
        from_addrs = [addr.lower() for _, addr in getaddresses(msg.get_all("From") or []) if addr]
        if (
            imap_username
            and imap_username.strip().lower() in from_addrs
            and not inbound_headers
            and "esmtpsa" in received_headers
        ):
            return (
                True,
                "Found only an outbound Sent copy in [Gmail]/All Mail without inbound Delivered-To proof.",
            )

    return False, None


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

    def _connect_imap(self, timeout: int) -> imaplib.IMAP4:
        """Open an authenticated IMAP connection with socket timeout."""
        if self.settings.imap_use_ssl:
            mail: imaplib.IMAP4 = imaplib.IMAP4_SSL(
                self.settings.imap_host, self.settings.imap_port
            )
        else:
            mail = imaplib.IMAP4(self.settings.imap_host, self.settings.imap_port)

        sock = getattr(mail, "sock", None)
        if sock is not None and hasattr(sock, "settimeout"):
            sock.settimeout(max(15.0, float(timeout)))

        mail.login(
            self.settings.imap_username or "",
            self.settings.imap_password.get_secret_value() if self.settings.imap_password else "",
        )
        return mail

    def _get_search_folders(self, mail: imaplib.IMAP4) -> list[str]:
        """Determine folders to inspect (primary mailbox plus Gmail All Mail if available)."""
        folders = [self.settings.imap_mailbox]
        if "gmail" not in self.settings.imap_host.lower():
            return folders
        try:
            typ, listed = mail.list()
            if typ == "OK" and isinstance(listed, list):
                joined = " ".join(
                    item.decode(errors="replace") if isinstance(item, bytes) else str(item)
                    for item in listed
                )
                if "[Gmail]/All Mail" in joined and "[Gmail]/All Mail" not in folders:
                    folders.append('"[Gmail]/All Mail"')
        except Exception:
            pass
        return folders

    def _inspect_message(
        self,
        raw_email: bytes,
        correlation_token: str,
        expected_recipient: str | None,
        folder: str,
    ) -> tuple[dict[str, Any] | None, str | None]:
        """Inspect one RFC822 message for correlation token, recipient match, and inbound proof."""
        parsed_msg = email.message_from_bytes(raw_email)
        subject = _decode_mime_header(parsed_msg.get("Subject"))
        corr_header = _decode_mime_header(parsed_msg.get("X-Correlation-Token"))
        body_text = _extract_text_bodies(parsed_msg)

        matched_in: list[str] = []
        if correlation_token in subject:
            matched_in.append("subject")
        if correlation_token in corr_header:
            matched_in.append("x-correlation-token")
        if correlation_token in body_text:
            matched_in.append("body")

        if not matched_in:
            return None, None

        recipients = _extract_recipient_addresses(parsed_msg)
        msg_id = parsed_msg.get("Message-ID")

        if expected_recipient:
            exp_clean = expected_recipient.strip().lower()
            if exp_clean not in recipients:
                actual_display = parsed_msg.get("To", "") or ", ".join(recipients)
                return None, (
                    f"Recipient mismatch: expected '{expected_recipient}', "
                    f"found '{actual_display}' in email headers."
                )

        is_sent_copy, sent_reason = _is_outbound_sent_copy(
            parsed_msg,
            folder=folder,
            imap_username=self.settings.imap_username,
            expected_recipient=expected_recipient,
        )
        if is_sent_copy:
            return None, sent_reason

        received_at = _parse_received_timestamp(parsed_msg)
        return (
            {
                "verified": True,
                "verification_method": "IMAP_SEARCH",
                "received_at": received_at,
                "details": {
                    "subject": subject,
                    "message_id": msg_id,
                    "recipient": expected_recipient or ", ".join(recipients),
                    "matched_recipients": recipients,
                    "folder": folder.strip('"'),
                    "matched_in": matched_in,
                    "date": parsed_msg.get("Date"),
                },
            },
            None,
        )

    def _search_folder_for_token(
        self,
        mail: imaplib.IMAP4,
        folder: str,
        correlation_token: str,
        expected_recipient: str | None,
    ) -> tuple[dict[str, Any] | None, str | None]:
        """Select a folder and search for matching receipt message."""
        try:
            sel_typ, sel_data = mail.select(folder, readonly=True)
        except TypeError:
            sel_typ, sel_data = mail.select(folder)
        if sel_typ != "OK":
            return None, None

        # Fast indexed search first: Subject or X-Correlation-Token header
        header_query = f'(OR (SUBJECT "{correlation_token}") (HEADER X-Correlation-Token "{correlation_token}"))'
        try:
            typ, data = mail.search(None, header_query)
        except imaplib.IMAP4.error:
            typ, data = mail.search(None, f'(SUBJECT "{correlation_token}")')

        msg_nums: list[bytes] = []
        if typ == "OK" and data and data[0]:
            msg_nums = list(reversed(data[0].split()))

        total = 0
        if sel_data and sel_data[0]:
            try:
                total = int(sel_data[0].decode() if isinstance(sel_data[0], bytes) else sel_data[0])
            except Exception:
                total = 0

        # Bounded recent TEXT search (last 3 days) when token is only in body or MIME-folded
        if not msg_nums and typ == "OK" and total > 0:
            from datetime import timedelta

            since_str = (datetime.now(UTC) - timedelta(days=3)).strftime("%d-%b-%Y")
            try:
                t_txt, d_txt = mail.search(None, f'(SINCE {since_str} TEXT "{correlation_token}")')
                if t_txt == "OK" and d_txt and d_txt[0]:
                    msg_nums = list(reversed(d_txt[0].split()))
            except Exception:
                pass

        # MIME fallback: if server-side search missed base64-encoded headers/bodies, inspect latest 10
        if not msg_nums and total > 0:
            start_num = max(1, total - 9)
            msg_nums = [str(i).encode() for i in range(total, start_num - 1, -1)]

        last_mismatch: str | None = None
        for num in msg_nums[:15]:
            try:
                f_typ, msg_data = mail.fetch(num, "(RFC822)")
            except Exception:
                continue
            if f_typ != "OK" or not msg_data or not isinstance(msg_data[0], tuple):
                continue
            raw_email = msg_data[0][1]
            if not isinstance(raw_email, (bytes, bytearray)):
                continue

            matched, mismatch_err = self._inspect_message(
                bytes(raw_email),
                correlation_token=correlation_token,
                expected_recipient=expected_recipient,
                folder=folder,
            )
            if matched:
                return matched, None
            if mismatch_err:
                last_mismatch = mismatch_err

        return None, last_mismatch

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

        clean_token = (correlation_token or "").strip()
        if not clean_token:
            return {
                "verified": False,
                "verification_method": "IMAP_SEARCH",
                "received_at": None,
                "details": {"error": "Missing correlation token for IMAP receipt search."},
            }

        timeout = timeout_seconds or self.settings.imap_search_timeout_seconds
        start_time = time.time()
        last_error: str | None = None

        while True:
            mail: imaplib.IMAP4 | None = None
            try:
                mail = self._connect_imap(timeout)
                folders = self._get_search_folders(mail)
                for folder in folders:
                    matched, mismatch_err = self._search_folder_for_token(
                        mail,
                        folder=folder,
                        correlation_token=clean_token,
                        expected_recipient=expected_recipient,
                    )
                    if matched:
                        logger.info("IMAP receipt verified for token %s", clean_token)
                        return matched
                    if mismatch_err:
                        last_error = mismatch_err
            except imaplib.IMAP4.error as e:
                last_error = f"IMAP authentication/protocol error: {e}"
                logger.warning("IMAP protocol error during verification: %s", last_error)
                if "authentication" in str(e).lower() or "invalid credentials" in str(e).lower():
                    return {
                        "verified": False,
                        "verification_method": "IMAP_SEARCH",
                        "received_at": None,
                        "details": {"error": last_error},
                    }
            except Exception as e:
                last_error = f"IMAP connection/search failed ({type(e).__name__}: {e})"
                logger.debug("IMAP polling check attempt failed: %s", last_error)
            finally:
                if mail is not None:
                    with contextlib.suppress(Exception):
                        mail.close()
                    with contextlib.suppress(Exception):
                        mail.logout()

            remaining = timeout - (time.time() - start_time)
            if remaining <= 0:
                break
            time.sleep(min(poll_interval, remaining))

        error_msg = (
            last_error
            if last_error
            else f"Timeout after {timeout}s waiting for email with token {clean_token}"
        )
        return {
            "verified": False,
            "verification_method": "IMAP_SEARCH",
            "received_at": None,
            "details": {"error": error_msg},
        }
