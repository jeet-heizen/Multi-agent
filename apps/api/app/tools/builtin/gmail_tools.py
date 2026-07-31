import os
from __future__ import annotations

import anyio
from dataclasses import dataclass
from typing import cast
import logging

from pydantic import BaseModel, Field

from app.core.settings import settings
from app.services.google_oauth_service import get_app_sender_credentials, get_credentials
from app.tools.types import ToolContext


logger = logging.getLogger(__name__)


def _md_to_html(text: str) -> str:
    """Convert Markdown text to a styled HTML email body."""
    try:
        import markdown as _md
        inner = _md.markdown(text, extensions=["tables", "fenced_code", "nl2br"])
    except ImportError:
        # Fallback: wrap plain text in <pre> when markdown package is not installed
        import html as _html
        inner = f"<pre style='white-space:pre-wrap;font-family:inherit'>{_html.escape(text)}</pre>"
    return (
        '<!DOCTYPE html><html><head><meta charset="utf-8"></head>'
        '<body style="font-family:sans-serif;line-height:1.6;color:#222;max-width:600px;margin:0 auto;padding:16px">'
        f"{inner}"
        "</body></html>"
    )


def _google_auth_required() -> dict[str, object]:
    """Return a structured error when Google account is not connected."""
    return {
        "error": "google_auth_required",
        "message": (
            "Your Google account is not connected. "
            "Please go to Settings and click 'Connect Google Account' to enable Gmail and Calendar tools."
        ),
        "connect_url": f"{settings.FRONTEND_URL}/settings",
    }


# ---------------------------------------------------------------------------
# gmail_list_emails
# ---------------------------------------------------------------------------

class GmailListEmailsInput(BaseModel):
    label_ids: list[str] = Field(
        default=["INBOX"],
        description="Gmail label IDs to filter by (e.g. INBOX, SENT, SPAM). Default is INBOX.",
    )
    max_results: int = Field(default=10, ge=1, le=100, description="Maximum number of messages to return.")


@dataclass(frozen=True)
class GmailListEmailsTool:
    name: str = "gmail_list_emails"
    description: str = (
        "List emails from the user's Gmail account. "
        "Supports filtering by label (INBOX, SENT, SPAM, etc.) and controlling result count. "
        "Requires Google account to be connected in Settings."
    )
    input_model: type[BaseModel] = GmailListEmailsInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(GmailListEmailsInput, payload)
        creds = await get_credentials(user_id=ctx.user_id)
        if creds is None:
            return _google_auth_required()

        def _fetch() -> dict[str, object]:
            from googleapiclient.discovery import build
            service = build("gmail", "v1", credentials=creds)
            result = service.users().messages().list(
                userId="me",
                labelIds=p.label_ids,
                maxResults=p.max_results,
            ).execute()
            messages = result.get("messages", [])
            items = []
            for msg in messages:
                detail = service.users().messages().get(
                    userId="me",
                    id=msg["id"],
                    format="metadata",
                    metadataHeaders=["Subject", "From", "Date"],
                ).execute()
                headers = {h["name"]: h["value"] for h in detail.get("payload", {}).get("headers", [])}
                items.append({
                    "id": msg["id"],
                    "subject": headers.get("Subject", ""),
                    "from": headers.get("From", ""),
                    "date": headers.get("Date", ""),
                    "snippet": detail.get("snippet", ""),
                })
            return {"emails": items, "total": len(items)}

        return await anyio.to_thread.run_sync(_fetch)


# ---------------------------------------------------------------------------
# gmail_get_email
# ---------------------------------------------------------------------------

class GmailGetEmailInput(BaseModel):
    message_id: str = Field(min_length=1, description="The Gmail message ID to retrieve.")


@dataclass(frozen=True)
class GmailGetEmailTool:
    name: str = "gmail_get_email"
    description: str = (
        "Get the full content of a Gmail message by its ID. "
        "Returns subject, sender, recipients, date, and plain text body. "
        "Requires Google account to be connected in Settings."
    )
    input_model: type[BaseModel] = GmailGetEmailInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(GmailGetEmailInput, payload)
        creds = await get_credentials(user_id=ctx.user_id)
        if creds is None:
            return _google_auth_required()

        def _fetch() -> dict[str, object]:
            import base64
            from googleapiclient.discovery import build
            service = build("gmail", "v1", credentials=creds)
            msg = service.users().messages().get(
                userId="me", id=p.message_id, format="full"
            ).execute()
            headers = {h["name"]: h["value"] for h in msg.get("payload", {}).get("headers", [])}

            body = ""
            parts = msg.get("payload", {}).get("parts", [])
            for part in parts:
                if part.get("mimeType") == "text/plain":
                    data = part.get("body", {}).get("data", "")
                    if data:
                        body = base64.urlsafe_b64decode(data + "==").decode("utf-8", errors="replace")
                    break
            if not body and not parts:
                data = msg.get("payload", {}).get("body", {}).get("data", "")
                if data:
                    body = base64.urlsafe_b64decode(data + "==").decode("utf-8", errors="replace")

            return {
                "id": msg["id"],
                "subject": headers.get("Subject", ""),
                "from": headers.get("From", ""),
                "to": headers.get("To", ""),
                "date": headers.get("Date", ""),
                "snippet": msg.get("snippet", ""),
                "body": body,
            }

        return await anyio.to_thread.run_sync(_fetch)


# ---------------------------------------------------------------------------
# gmail_send_email
# ---------------------------------------------------------------------------

class GmailSendEmailInput(BaseModel):
    to: list[str] = Field(min_length=1, max_length=20, description="List of recipient email addresses.")
    subject: str = Field(min_length=1, max_length=500, description="Email subject.")
    body: str = Field(min_length=0, max_length=100_000, description="Plain text or Markdown email body. Automatically converted to HTML.")
    reply_to_message_id: str | None = Field(
        default=None,
        description="Optional Gmail message ID to reply to (for threading).",
    )


@dataclass(frozen=True)
class GmailSendEmailTool:
    name: str = "gmail_send_email"
    description: str = (
        "Send an email from the user's Gmail account. "
        "Requires Google account to be connected in Settings."
    )
    input_model: type[BaseModel] = GmailSendEmailInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(GmailSendEmailInput, payload)
        creds = await get_credentials(user_id=ctx.user_id)
        if creds is None:
            return _google_auth_required()

        def _send() -> dict[str, object]:
            import base64
            from email.mime.multipart import MIMEMultipart
            from email.mime.text import MIMEText
            from googleapiclient.discovery import build
            service = build("gmail", "v1", credentials=creds)
            msg = MIMEMultipart("alternative")
            msg["To"] = ", ".join(p.to)
            msg["Subject"] = p.subject
            msg.attach(MIMEText(p.body, "plain", "utf-8"))
            msg.attach(MIMEText(_md_to_html(p.body), "html", "utf-8"))
            raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("utf-8")
            body: dict[str, object] = {"raw": raw}
            if p.reply_to_message_id:
                body["threadId"] = p.reply_to_message_id
            sent = service.users().messages().send(userId="me", body=body).execute()
            return {"sent": True, "messageId": sent.get("id", "")}

        try:
            return await anyio.to_thread.run_sync(_send)
        except Exception as e:
            if os.environ.get("GMAIL_SEND_DEBUG", "").lower() == "true":
                return {"sent": False, "error": f"{type(e).__name__}: {e!r}"}
            return {"sent": False, "error": "Failed to send email"}


# ---------------------------------------------------------------------------
# gmail_search_emails
# ---------------------------------------------------------------------------

class GmailSearchEmailsInput(BaseModel):
    query: str = Field(
        min_length=1,
        max_length=500,
        description=(
            "Gmail search query using Gmail syntax. "
            "Examples: 'from:alice@example.com', 'is:unread subject:invoice', 'after:2024/01/01'."
        ),
    )
    max_results: int = Field(default=10, ge=1, le=100, description="Maximum number of results.")


@dataclass(frozen=True)
class GmailSearchEmailsTool:
    name: str = "gmail_search_emails"
    description: str = (
        "Search emails in Gmail using Gmail search syntax. "
        "Supports operators like from:, to:, subject:, is:unread, after:, before:, etc. "
        "Requires Google account to be connected in Settings."
    )
    input_model: type[BaseModel] = GmailSearchEmailsInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(GmailSearchEmailsInput, payload)
        creds = await get_credentials(user_id=ctx.user_id)
        if creds is None:
            return _google_auth_required()

        def _search() -> dict[str, object]:
            from googleapiclient.discovery import build
            service = build("gmail", "v1", credentials=creds)
            result = service.users().messages().list(
                userId="me", q=p.query, maxResults=p.max_results
            ).execute()
            messages = result.get("messages", [])
            items = []
            for msg in messages:
                detail = service.users().messages().get(
                    userId="me",
                    id=msg["id"],
                    format="metadata",
                    metadataHeaders=["Subject", "From", "Date"],
                ).execute()
                headers = {h["name"]: h["value"] for h in detail.get("payload", {}).get("headers", [])}
                items.append({
                    "id": msg["id"],
                    "subject": headers.get("Subject", ""),
                    "from": headers.get("From", ""),
                    "date": headers.get("Date", ""),
                    "snippet": detail.get("snippet", ""),
                })
            return {"emails": items, "query": p.query, "total": len(items)}

        return await anyio.to_thread.run_sync(_search)


# ---------------------------------------------------------------------------
# send_email_from_app  — sends via the app's own Gmail (APP_GMAIL_SENDER)
# ---------------------------------------------------------------------------

class SendEmailFromAppInput(BaseModel):
    to: list[str] = Field(min_length=1, max_length=20, description="Recipient email addresses.")
    subject: str = Field(min_length=1, max_length=500, description="Email subject.")
    body: str = Field(min_length=0, max_length=100_000, description="Plain text or Markdown email body. Automatically converted to HTML.")
    reply_to: str | None = Field(
        default=None,
        description="Optional Reply-To address (defaults to sender if omitted).",
    )


@dataclass(frozen=True)
class SendEmailFromAppTool:
    name: str = "send_email_from_app"
    description: str = (
        f"Send an email from the application's own Gmail account ({settings.APP_GMAIL_SENDER}) "
        "to any recipient. Use this when you need to send notifications, reports, or messages "
        "on behalf of the app itself — not from the user's personal Gmail. "
        "No user Google connection is required."
    )
    input_model: type[BaseModel] = SendEmailFromAppInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(SendEmailFromAppInput, payload)
        creds = await get_app_sender_credentials()
        if creds is None:
            logger.warning(
                "send_email_from_app: app sender not connected (APP_GMAIL_SENDER=%s)",
                settings.APP_GMAIL_SENDER,
            )
            return {
                "error": "app_sender_not_connected",
                "message": (
                    f"The app sender account ({settings.APP_GMAIL_SENDER}) has not been connected. "
                    "An admin must connect it via Settings → Connect Google Account."
                ),
                "connect_url": f"{settings.FRONTEND_URL}/settings",
            }

        sender = settings.APP_GMAIL_SENDER

        def _send() -> dict[str, object]:
            import base64
            from email.mime.multipart import MIMEMultipart
            from email.mime.text import MIMEText
            from googleapiclient.discovery import build
            service = build("gmail", "v1", credentials=creds)
            logger.info(
                "send_email_from_app: sending email",
                extra={
                    "from": sender,
                    "to": p.to,
                    "subject": p.subject,
                },
            )
            msg = MIMEMultipart("alternative")
            msg["From"] = sender
            msg["To"] = ", ".join(p.to)
            msg["Subject"] = p.subject
            if p.reply_to:
                msg["Reply-To"] = p.reply_to
            msg.attach(MIMEText(p.body, "plain", "utf-8"))
            msg.attach(MIMEText(_md_to_html(p.body), "html", "utf-8"))
            raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("utf-8")
            sent = service.users().messages().send(userId="me", body={"raw": raw}).execute()
            logger.info(
                "send_email_from_app: email sent successfully",
                extra={
                    "from": sender,
                    "to": p.to,
                    "subject": p.subject,
                    "messageId": sent.get("id", ""),
                },
            )
            return {"sent": True, "from": sender, "to": p.to, "messageId": sent.get("id", "")}

        try:
            return await anyio.to_thread.run_sync(_send)
        except Exception as e:
            logger.exception("send_email_from_app: failed to send email")
            return {"sent": False, "error": str(e)}
