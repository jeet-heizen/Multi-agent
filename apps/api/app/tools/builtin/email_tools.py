from __future__ import annotations

import smtplib
from dataclasses import dataclass
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import cast

import anyio
from pydantic import BaseModel, Field

from app.services.secrets_service import get_secret
from app.tools.types import ToolContext


def _md_to_html(text: str) -> str:
    """Convert Markdown text to a styled HTML email body."""
    import markdown

    inner = markdown.markdown(text, extensions=["tables", "fenced_code", "nl2br"])
    return (
        '<!DOCTYPE html><html><head><meta charset="utf-8"></head>'
        '<body style="font-family:sans-serif;line-height:1.6;color:#222;max-width:600px;margin:0 auto;padding:16px">'
        f"{inner}"
        "</body></html>"
    )


class EmailSendInput(BaseModel):
    to: list[str] = Field(min_length=1, max_length=20, description="List of recipient email addresses.")
    subject: str = Field(min_length=1, max_length=500, description="Email subject.")
    body: str = Field(min_length=0, max_length=100_000, description="Plain text or Markdown body. Automatically converted to HTML for the email.")
    bodyHtml: str | None = Field(default=None, max_length=100_000, description="Optional explicit HTML body. If omitted, body is auto-converted from Markdown.")
    replyTo: str | None = Field(default=None, max_length=256, description="Optional Reply-To address.")


def _send_email_sync(
    host: str,
    port: int,
    user: str,
    password: str,
    to_addrs: list[str],
    subject: str,
    body: str,
    body_html: str | None,
    reply_to: str | None,
) -> dict[str, object]:
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["To"] = ", ".join(to_addrs)
    if reply_to:
        msg["Reply-To"] = reply_to
    msg.attach(MIMEText(body, "plain", "utf-8"))
    if body_html:
        msg.attach(MIMEText(body_html, "html", "utf-8"))

    try:
        with smtplib.SMTP(host, port) as server:
            server.starttls()
            server.login(user, password)
            server.sendmail(user, to_addrs, msg.as_string())
        return {"sent": True, "messageId": ""}
    except Exception as e:
        return {"sent": False, "error": str(e), "messageId": ""}


@dataclass(frozen=True)
class EmailSendTool:
    name: str = "email_send"
    description: str = (
        "Send an email. Requires user secrets: SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASS. "
        "Optionally provide bodyHtml for HTML content and replyTo."
    )
    input_model: type[BaseModel] = EmailSendInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(EmailSendInput, payload)
        host = await get_secret(user_id=ctx.user_id, key="SMTP_HOST")
        port_s = await get_secret(user_id=ctx.user_id, key="SMTP_PORT")
        user = await get_secret(user_id=ctx.user_id, key="SMTP_USER")
        password = await get_secret(user_id=ctx.user_id, key="SMTP_PASS")
        if not all([host, port_s, user, password]):
            return {"sent": False, "error": "Missing SMTP credentials. Set SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASS secrets.", "messageId": ""}
        try:
            port = int(port_s)
        except ValueError:
            return {"sent": False, "error": "SMTP_PORT must be a number.", "messageId": ""}

        # Auto-convert markdown body to HTML if no explicit HTML provided
        body_html = p.bodyHtml
        if not body_html and p.body:
            body_html = _md_to_html(p.body)

        return await anyio.to_thread.run_sync(
            _send_email_sync,
            host,
            port,
            user,
            password,
            p.to,
            p.subject,
            p.body,
            body_html,
            p.replyTo,
        )
