from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Literal
from typing import cast

from pydantic import BaseModel, Field, model_validator

from app.services.agent_service import AgentError, create_agent, list_agents, update_agent
from app.tools.types import ToolContext

logger = logging.getLogger(__name__)


class AgentsListInput(BaseModel):
    pass


class AgentsCreateInput(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    kind: Literal["sub", "main"] = "sub"
    purpose: str | None = Field(
        default=None,
        max_length=2000,
        description=(
            "Describe what this agent should do, what domain it covers, and what tasks it handles. "
            "The system will auto-generate a detailed system prompt and select appropriate tools from this. "
            "If omitted, argsRaw is used as the purpose."
        ),
    )
    systemPrompt: str | None = Field(
        default=None,
        max_length=8000,
        description="Optional: override the auto-generated system prompt.",
    )
    argsRaw: str | None = Field(default=None, max_length=2000)
    description: str | None = Field(
        default=None,
        max_length=200,
        description="A short one-line description of the agent's role (shown in the UI).",
    )

    @model_validator(mode="after")
    def validate_one_of(self):
        if self.argsRaw and self.name:
            return self
        if self.argsRaw and not self.name:
            return self
        if self.name and not self.argsRaw:
            return self
        raise ValueError("Provide either name or argsRaw")


class AgentsUpdateInput(BaseModel):
    agentId: str = Field(min_length=1)
    name: str | None = Field(default=None, min_length=1, max_length=120)
    systemPrompt: str | None = Field(default=None, max_length=8000)
    description: str | None = Field(
        default=None,
        max_length=200,
        description="A short one-line description of the agent's role.",
    )


@dataclass(frozen=True)
class AgentsListTool:
    name: str = "agents_list"
    description: str = "List agents for the current user."
    input_model: type[BaseModel] = AgentsListInput

    async def run(self, ctx: ToolContext, _: BaseModel) -> dict[str, object]:
        agents = await list_agents(user_id=ctx.user_id)
        return {
            "agents": [
                {
                    "id": a.id,
                    "name": a.name,
                    "kind": a.kind,
                    "systemPrompt": a.systemPrompt,
                }
                for a in agents
            ]
        }


async def _build_agent_config(
    name: str, purpose: str, all_tools: list[dict[str, str]]
) -> tuple[str, list[str]]:
    """Use LLM to generate a system prompt and select tools for a new agent."""
    from app.llm.langgraph.model import build_chat_model
    from langchain_core.messages import HumanMessage, SystemMessage

    tool_catalog = "\n".join(
        f"- `{t['name']}`: {t['description']}" for t in all_tools
    )

    user_msg = (
        f"Agent name: {name}\n"
        f"Agent purpose: {purpose}\n\n"
        f"Available tools:\n{tool_catalog}\n\n"
        "Respond with a JSON object (and nothing else) in this exact format:\n"
        "{\n"
        '  "system_prompt": "<detailed system prompt 300-600 words>",\n'
        '  "enabled_tools": ["tool_name_1", "tool_name_2"]\n'
        "}\n\n"
        "Guidelines for the system prompt:\n"
        "- Start with 'You are <AgentName>, ...'\n"
        "- Clearly define the agent's role, personality, and scope\n"
        "- List the specific tools it should use and exactly when/how to call them\n"
        "- Include a numbered workflow for handling typical requests\n"
        "- Be concrete and actionable, not vague\n\n"
        "Guidelines for enabled_tools:\n"
        "- Only include tools that are directly relevant to the agent's purpose\n"
        "- Always include: memory_search, memory_add (for context retention)\n"
        "- Only pick tool names from the available tools list above\n"
    )

    model = build_chat_model(streaming=False)
    messages = [
        SystemMessage(content="You are an expert AI system architect. Output only valid JSON, no markdown fences."),
        HumanMessage(content=user_msg),
    ]
    try:
        response = await model.ainvoke(messages)
        raw = response.content if hasattr(response, "content") else str(response)
        # Strip markdown code fences if present
        raw = re.sub(r"^```(?:json)?\s*", "", raw.strip())
        raw = re.sub(r"\s*```$", "", raw.strip())
        data = json.loads(raw)
        system_prompt: str = data.get("system_prompt", "")
        enabled_tools: list[str] = data.get("enabled_tools", [])
        # Validate tool names exist
        valid_names = {t["name"] for t in all_tools}
        enabled_tools = [t for t in enabled_tools if t in valid_names]
        return system_prompt, enabled_tools
    except Exception as exc:
        logger.warning("Agent config LLM call failed: %s", exc)
        return "", []


async def _inject_delegation_hint(*, user_id: str, agent_name: str, description: str) -> None:
    """Append a delegation hint for the new sub-agent to the main agent's system prompt.

    This ensures the main agent immediately knows about the new specialist and can delegate
    to it in the very next conversation turn.
    """
    try:
        from app.db.client import prisma
        main_agent = await prisma.agent.find_first(where={"userId": user_id, "kind": "main"})
        if main_agent is None:
            return

        hint_marker = f"## Custom Sub-Agent: {agent_name}"
        # Avoid duplicate hints if agent was created multiple times
        current_prompt = main_agent.systemPrompt or ""
        if agent_name in current_prompt:
            return

        hint = (
            f"\n\n{hint_marker}\n"
            f"- **When to delegate**: {description}\n"
            f"- **How**: Use the `delegate_to_*` tool for `{agent_name}` listed in the Available Sub-Agents section.\n"
            f"- **Important**: ALWAYS delegate tasks matching this description to `{agent_name}` — do NOT handle them yourself.\n"
        )

        await prisma.agent.update(
            where={"id": main_agent.id},
            data={"systemPrompt": (current_prompt + hint)},
        )
    except Exception as exc:
        logger.warning("Failed to inject delegation hint for agent %s: %s", agent_name, exc)


@dataclass(frozen=True)
class AgentsCreateTool:
    name: str = "agents_create"
    description: str = (
        "Create a new sub-agent with a purpose description. "
        "The system automatically generates a detailed system prompt and selects the right tools "
        "based on the agent's purpose. All available tools are considered. "
        "Provide `name` and `purpose` — the system handles the rest."
    )
    input_model: type[BaseModel] = AgentsCreateInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(AgentsCreateInput, payload)

        # --- extract a clean name from argsRaw when name not explicitly provided ---
        name = p.name
        if name is None and p.argsRaw is not None:
            raw = p.argsRaw.strip()
            # Try to extract "called `Foo`" or "named Foo" or "called Foo" patterns
            m = re.search(r'(?:called|named)\s+[`"\']?([^`"\',.]{3,80})[`"\']?', raw, re.IGNORECASE)
            if m:
                name = m.group(1).strip()
            else:
                # Fallback: first sentence, capped at 80 chars
                first_sentence = re.split(r'[.!?\n]', raw)[0].strip()
                name = first_sentence[:80] or "Sub agent"
        if not name:
            name = "Sub agent"

        # Resolve purpose: explicit > argsRaw > name
        purpose = p.purpose or (p.argsRaw.strip() if p.argsRaw else None) or name

        # Fetch full tool catalog
        from app.tools.factory import build_tool_registry
        registry = build_tool_registry()
        all_tools = [
            {"name": t.name, "description": t.description}
            for t in registry.list_tools()
        ]

        # If caller provided a systemPrompt, respect it; otherwise use a curated prompt
        # for known specialist agents, or auto-generate for everything else.
        system_prompt = p.systemPrompt
        enabled_tools: list[str] | None = None

        if not system_prompt:
            generated_prompt, generated_tools = await _build_agent_config(
                name=name, purpose=purpose, all_tools=all_tools
            )
            system_prompt = generated_prompt or None
            enabled_tools = generated_tools if generated_tools else None

        try:
            agent = await create_agent(
                user_id=ctx.user_id,
                name=name,
                kind=p.kind,
                system_prompt=system_prompt,
                description=p.description or purpose[:200],
                enabled_tool_names=enabled_tools,
            )
        except AgentError as exc:
            return {"error": str(exc)}

        # --- inject delegation hint into main agent's system prompt ---
        await _inject_delegation_hint(
            user_id=ctx.user_id,
            agent_name=agent.name,
            description=agent.description or purpose[:200],
        )

        return {
            "agent": {
                "id": agent.id,
                "name": agent.name,
                "kind": agent.kind,
                "description": agent.description,
                "systemPrompt": agent.systemPrompt,
                "enabledToolNames": agent.enabledToolNames,
            }
        }


@dataclass(frozen=True)
class AgentsUpdateTool:
    name: str = "agents_update"
    description: str = "Update an existing agent's name, system prompt, or description."
    input_model: type[BaseModel] = AgentsUpdateInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(AgentsUpdateInput, payload)

        try:
            agent = await update_agent(
                user_id=ctx.user_id,
                agent_id=p.agentId,
                name=p.name,
                system_prompt=p.systemPrompt,
                description=p.description,
            )
        except AgentError as exc:
            return {"error": str(exc)}

        return {"agent": {"id": agent.id, "name": agent.name, "kind": agent.kind}}

