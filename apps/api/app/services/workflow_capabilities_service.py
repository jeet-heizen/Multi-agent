"""Build a capabilities snapshot for workflow creation (agents, tools, skills, connectors)."""

from __future__ import annotations

from app.db.client import prisma
from app.services.skills.service import list_skills_for_user
from app.services.user_tool_service import list_user_tools


async def build_capabilities_snapshot(*, user_id: str) -> dict:
    """
    Build a structured snapshot of the user's current capabilities for workflow creation.

    Returns a dict with:
      - user: {email, timezone} — user profile info
      - agents: list of {id, name, kind}
      - tools: list of {name, description} from builtin registry
      - skills: list of {name, enabled} from user's skills
      - connectors: status from connectors_status logic
      - user_tools: list of {name, description} from user-defined tools
    """
    # User profile (email, timezone)
    user_record = await prisma.user.find_unique(where={"id": user_id})
    user_info = {
        "email": getattr(user_record, "email", None) or "",
        "timezone": getattr(user_record, "timezone", None) or "UTC",
    }

    # Agents
    agents = await prisma.agent.find_many(where={"userId": user_id})
    agents_list = [
        {"id": a.id, "name": a.name, "kind": a.kind}
        for a in agents
    ]

    # Builtin tools (lazy import to avoid circular dependency with factory → workflow_session_tools → this)
    from app.tools.factory import build_tool_registry

    registry = build_tool_registry()
    tools_list = [
        {"name": t.name, "description": (t.description or "").split(". ")[0].rstrip(".")}
        for t in registry.list_tools()
    ]

    # Skills
    skills_raw = await list_skills_for_user(user_id=user_id)
    skills_list = [
        {"name": s.name, "enabled": s.enabled}
        for s in skills_raw
    ]

    # Connectors (mirror connectors_status logic)
    google_token = await prisma.googleoauthtoken.find_unique(
        where={"userId": user_id}
    )
    google_connected = google_token is not None
    connectors = {
        "connectors": {
            "google": {
                "connected": google_connected,
                "services": ["gmail", "google_calendar"] if google_connected else [],
                "details": {
                    "email": google_token.googleEmail if google_token else None,
                    "scopes": google_token.scope.split() if google_token and google_token.scope else [],
                } if google_token else {},
                "connect_url": "/settings" if not google_connected else None,
            },
        },
        "googleConnected": google_connected,
        "gmailConnected": google_connected,
        "summary": (
            "Google account connected — Gmail and Google Calendar tools are available."
            if google_connected
            else "Google account not connected. Go to Settings to connect your Google account."
        ),
    }

    # User-defined tools
    user_tools_raw = await list_user_tools(user_id=user_id)
    user_tools_list = [
        {"name": t.name, "description": t.description}
        for t in user_tools_raw
    ]

    return {
        "user": user_info,
        "agents": agents_list,
        "tools": tools_list,
        "skills": skills_list,
        "connectors": connectors,
        "user_tools": user_tools_list,
    }


def format_capabilities_for_delegation(capabilities: dict) -> str:
    """
    Format a capabilities snapshot as readable text for the Workflow Manager.
    Used when the main agent delegates to inject context into the delegation.
    """
    lines = ["## Platform Capabilities (injected for workflow creation)\n"]

    user_info = capabilities.get("user", {})
    if user_info.get("email") or user_info.get("timezone"):
        lines.append("### User")
        if user_info.get("email"):
            lines.append(f"- Email: {user_info['email']}")
        if user_info.get("timezone"):
            lines.append(f"- Timezone: {user_info['timezone']}")
        lines.append("")

    agents = capabilities.get("agents", [])
    if agents:
        lines.append("### Agents")
        for a in agents:
            lines.append(f"- {a.get('name', '?')} (id: {a.get('id', '?')}, kind: {a.get('kind', '?')})")
        lines.append("")

    tools = capabilities.get("tools", [])
    if tools:
        lines.append("### Built-in Tools")
        for t in tools[:80]:  # Limit to avoid token bloat
            lines.append(f"- {t.get('name', '?')}: {t.get('description', '')}")
        if len(tools) > 80:
            lines.append(f"- ... and {len(tools) - 80} more")
        lines.append("")

    skills = capabilities.get("skills", [])
    if skills:
        lines.append("### Skills")
        enabled = [s for s in skills if s.get("enabled")]
        disabled = [s for s in skills if not s.get("enabled")]
        if enabled:
            lines.append(f"Enabled: {', '.join(s.get('name', '?') for s in enabled)}")
        if disabled:
            lines.append(f"Disabled: {', '.join(s.get('name', '?') for s in disabled)}")
        lines.append("")

    connectors = capabilities.get("connectors", {})
    if connectors:
        summary = connectors.get("summary", "")
        if summary:
            lines.append("### Connectors")
            lines.append(summary)
            lines.append("")

    user_tools = capabilities.get("user_tools", [])
    if user_tools:
        lines.append("### User-defined Tools")
        for t in user_tools:
            lines.append(f"- {t.get('name', '?')}: {t.get('description', '')}")
        lines.append("")

    return "\n".join(lines).strip()
