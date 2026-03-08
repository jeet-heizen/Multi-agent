from __future__ import annotations

from dataclasses import dataclass

from pydantic import BaseModel

from app.db.client import prisma
from app.tools.types import ToolContext


class ConnectorsStatusInput(BaseModel):
    pass  # No inputs needed — always checks for the calling user


@dataclass(frozen=True)
class ConnectorsStatusTool:
    name: str = "connectors_status"
    description: str = (
        "Check which external accounts/services are connected for the current user. "
        "Returns connection status for Google (Gmail, Calendar, Drive), and other integrations. "
        "Call this before using Gmail or Google Calendar tools to confirm access is available."
    )
    input_model: type[BaseModel] = ConnectorsStatusInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        google_token = await prisma.googleoauthtoken.find_unique(
            where={"userId": ctx.user_id}
        )

        google_connected = google_token is not None
        google_details: dict[str, object] = {}
        if google_connected and google_token:
            google_details = {
                "email": google_token.googleEmail,
                "scopes": google_token.scope.split() if google_token.scope else [],
            }

        return {
            "connectors": {
                "google": {
                    "connected": google_connected,
                    "services": ["gmail", "google_calendar"] if google_connected else [],
                    "details": google_details,
                    "connect_url": "/settings" if not google_connected else None,
                },
            },
            # Convenience flat keys so AI-generated conditions like
            # {{node.google.gmailConnected}} or {{node.googleConnected}} resolve directly
            "google": {
                "connected": google_connected,
                "gmailConnected": google_connected,
                "calendarConnected": google_connected,
            },
            "googleConnected": google_connected,
            "gmailConnected": google_connected,
            "summary": (
                "Google account connected — Gmail and Google Calendar tools are available."
                if google_connected
                else "Google account not connected. Go to Settings to connect your Google account."
            ),
        }
