from __future__ import annotations

from langchain.agents import create_agent

from app.db.client import prisma
from app.llm.langgraph.messages import history_to_langgraph_messages
from app.llm.langgraph.model import build_chat_model
from app.llm.langgraph.supervisor import WorkerSpec, build_supervisor_app
from app.llm.langgraph.tool_adapter import registry_tools_to_langchain
from app.prompts import build_supervisor_prompt, _agent_one_liner
from app.tools.agent_registry import build_registry_for_agent
from app.tools.types import ToolContext


class ChatRunError(Exception):
    pass


async def build_conversation_turn_app(
    *, user_id: str, conversation_id: str
) -> tuple[object, dict[str, object]]:
    conversation = await prisma.conversation.find_unique(where={"id": conversation_id})
    if conversation is None or conversation.userId != user_id:
        raise ChatRunError("Conversation not found")

    agent = await prisma.agent.find_unique(where={"id": conversation.agentId})
    if agent is None or agent.userId != user_id:
        raise ChatRunError("Agent not found")

    history = await prisma.message.find_many(
        where={"conversationId": conversation_id},
        order={"createdAt": "asc"},
    )

    ctx = ToolContext(user_id=user_id, agent_id=agent.id, conversation_id=conversation.id)
    messages = history_to_langgraph_messages(history)
    input_state: dict[str, object] = {"messages": messages}

    if agent.kind == "main":
        supervisor_registry = await build_registry_for_agent(agent=agent, ctx=ctx)
        sub_agents = await prisma.agent.find_many(where={"userId": user_id, "kind": "sub"})

        # Pass last 5 messages (excluding the current user message) as context to sub-agents.
        # This gives sub-agents background on the conversation without duplicating the task.
        context_messages: tuple = tuple(messages[-6:-1]) if len(messages) > 1 else ()

        worker_specs = [
            WorkerSpec(
                id=a.id,
                name=a.name,
                prompt=a.systemPrompt or "You are a helpful assistant.",
                description=_agent_one_liner(a),
                registry=await build_registry_for_agent(
                    agent=a, ctx=ToolContext(user_id=user_id, agent_id=a.id, conversation_id=conversation.id)
                ),
                context_messages=context_messages,
            )
            for a in sub_agents
        ]

        supervisor_prompt = build_supervisor_prompt(
            base_prompt=agent.systemPrompt,
            registry=supervisor_registry,
            sub_agents=sub_agents,
        )

        app = build_supervisor_app(
            supervisor_prompt=supervisor_prompt,
            worker_specs=worker_specs,
            ctx=ctx,
            supervisor_registry=supervisor_registry,
        )
        return app, input_state

    registry = await build_registry_for_agent(agent=agent, ctx=ctx)
    tools = registry_tools_to_langchain(registry=registry, ctx=ctx, allowed_tool_names=None)
    model = build_chat_model(streaming=True)
    app = create_agent(
        model=model,
        tools=tools,
        name=agent.name,
        system_prompt=agent.systemPrompt or "You are a helpful assistant.",
    )
    return app, input_state

