from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from prisma.models import Agent

    from app.tools.registry import ToolRegistry

_PROMPTS_DIR = Path(__file__).parent
_USERS_PROMPTS_DIR = _PROMPTS_DIR / "users"

CONTEXT_FILE_WHITELIST = {"user.md", "soul.md"}


def _user_context_dir(user_id: str) -> Path:
    return _USERS_PROMPTS_DIR / user_id


def get_context_file_path(user_id: str, filename: str) -> Path:
    return _user_context_dir(user_id) / filename


def load_context_file(user_id: str, filename: str) -> str | None:
    """Return file content, or None if it doesn't exist yet."""
    path = get_context_file_path(user_id, filename)
    return path.read_text() if path.exists() else None


def save_context_file(user_id: str, filename: str, content: str) -> None:
    """Save a context file for the user, creating directories as needed."""
    _user_context_dir(user_id).mkdir(parents=True, exist_ok=True)
    get_context_file_path(user_id, filename).write_text(content)


def load_all_context_files(user_id: str) -> dict[str, str | None]:
    """Return dict of filename -> content for all whitelisted context files."""
    return {f: load_context_file(user_id, f) for f in CONTEXT_FILE_WHITELIST}


def _read_base_prompt() -> str:
    return (_PROMPTS_DIR / "main_agent.md").read_text()


def load_main_agent_prompt() -> str:
    return _read_base_prompt()


def get_user_prompt_path(user_id: str) -> Path:
    return _USERS_PROMPTS_DIR / f"{user_id}.md"


def save_user_main_prompt(user_id: str, content: str) -> None:
    """Write a user-specific main agent prompt to the prompts/users/ directory."""
    _USERS_PROMPTS_DIR.mkdir(exist_ok=True)
    get_user_prompt_path(user_id).write_text(content)


def delete_user_main_prompt(user_id: str) -> None:
    """Remove the user-specific main agent prompt file if it exists."""
    path = get_user_prompt_path(user_id)
    if path.exists():
        path.unlink()


def load_effective_main_prompt(user_id: str) -> str:
    """Return the user-specific prompt if one exists, otherwise the default main_agent.md."""
    path = get_user_prompt_path(user_id)
    if path.exists():
        return path.read_text()
    return _read_base_prompt()


def _safe_suffix(value: str) -> str:
    """Mirror of supervisor._safe_tool_suffix — keep in sync."""
    lowered = value.lower()
    cleaned = re.sub(r"[^a-z0-9]+", "_", lowered).strip("_")
    return cleaned[:40] or "agent"


def build_routing_section(sub_agents: list[Agent]) -> str:
    """Build the '## Available Sub-Agents' section from a list of sub-agent records.

    This is extracted so the result can be pre-built and cached independently of a
    live request, then reused via build_supervisor_prompt(cached_routing=...).
    """
    if not sub_agents:
        return (
            "\n\nYou currently have no sub-agents. "
            "You can create one with the `agents_create` tool when a task would benefit from a specialist."
        )

    lines = ["\n\n## Available Sub-Agents\n"]
    lines.append(
        "> **IMPORTANT — Delegate whenever possible.** "
        "When a task falls within any agent's specialization, use their delegation tool immediately. "
        "Sub-agents have specialized tools and training that make them more effective in their domain. "
        "Sub-agents receive the last few conversation messages as background context automatically, "
        "but you must still include all key specifics in your task description.\n"
    )

    for a in sub_agents:
        desc = _agent_one_liner(a)
        tool_name = f"delegate_to_{_safe_suffix(a.name)}_{_safe_suffix(a.id)}"
        lines.append(f"### {a.name}")
        lines.append(f"**Specialization**: {desc}")
        lines.append(f"**Delegation tool**: `{tool_name}`")
        lines.append(
            f"**Usage**: Call `{tool_name}(task=...)` with a clear, complete task description. "
            "Include all relevant context (dates, names, IDs, URLs, constraints) the agent needs."
        )
        lines.append("")

    lines.append(
        "**Delegation reminder**: If you are unsure which agent to use, pick the closest match "
        "and include a note in the task. Always prefer delegation to a specialist over handling "
        "domain-specific tasks yourself."
    )
    return "\n".join(lines)


def build_supervisor_prompt(
    *,
    base_prompt: str | None,
    registry: ToolRegistry,
    sub_agents: list[Agent],
    cached_routing: str | None = None,
) -> str:
    prompt = base_prompt or _read_base_prompt()

    # --- dynamic tools section ---
    tools = registry.list_tools()
    if tools:
        lines = ["\n\n## Your Direct Tools\n"]
        for t in tools:
            lines.append(f"- `{t.name}` — {t.description}")
        prompt += "\n".join(lines)

    # --- routing section: use pre-built cache when available ---
    if cached_routing is not None:
        prompt += cached_routing
    else:
        prompt += build_routing_section(sub_agents)

    return prompt


def _agent_one_liner(agent: Agent) -> str:
    """Extract a short description for the agent.

    Prefer the explicit `description` field when present; otherwise derive a one-liner
    from the system prompt, and finally fall back to a generic label.
    """
    desc = getattr(agent, "description", None)
    if isinstance(desc, str):
        desc = desc.strip()
        if desc:
            return desc if len(desc) <= 200 else desc[:197] + "..."

    sp = (agent.systemPrompt or "").strip()
    if not sp:
        return "General-purpose assistant."
    first_line = sp.split("\n")[0].strip()
    if len(first_line) > 200:
        return first_line[:197] + "..."
    return first_line
