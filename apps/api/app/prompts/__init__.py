from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from prisma.models import Agent

    from app.tools.registry import ToolRegistry

_PROMPTS_DIR = Path(__file__).parent
_BASE_PROMPT = (_PROMPTS_DIR / "main_agent.md").read_text()


def load_main_agent_prompt() -> str:
    return _BASE_PROMPT


def build_supervisor_prompt(
    *,
    base_prompt: str | None,
    registry: ToolRegistry,
    sub_agents: list[Agent],
) -> str:
    prompt = base_prompt or _BASE_PROMPT

    # --- dynamic tools section ---
    tools = registry.list_tools()
    if tools:
        lines = ["\n\n## Available Tools\n"]
        for t in tools:
            lines.append(f"- `{t.name}` — {t.description}")
        prompt += "\n".join(lines)

    # --- dynamic sub-agents section ---
    if sub_agents:
        lines = ["\n\n## Available Sub-Agents\n"]
        lines.append("Use the corresponding `delegate_to_*` tool to hand off work.\n")
        for a in sub_agents:
            desc = _agent_one_liner(a)
            lines.append(f"- **{a.name}** — {desc}")
        prompt += "\n".join(lines)
    else:
        prompt += (
            "\n\nYou currently have no sub-agents. "
            "You can create one with the `agents_create` tool when a task would benefit from a specialist."
        )

    return prompt


def _agent_one_liner(agent: Agent) -> str:
    """Extract a short description for the agent.

    Prefer the explicit `description` field when present; otherwise derive a one-liner
    from the system prompt, and finally fall back to a generic label.
    """
    # Prefer explicit description when available.
    desc = getattr(agent, "description", None)
    if isinstance(desc, str):
        desc = desc.strip()
        if desc:
            return desc if len(desc) <= 200 else desc[:197] + "..."

    sp = (agent.systemPrompt or "").strip()
    if not sp:
        return "General-purpose assistant."
    # Use the first sentence (up to 200 chars) as the description.
    first_line = sp.split("\n")[0].strip()
    if len(first_line) > 200:
        return first_line[:197] + "..."
    return first_line
