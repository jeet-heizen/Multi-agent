from __future__ import annotations

import asyncio
from uuid import uuid4

from langchain.agents import create_agent

from app.db.client import prisma
from app.llm.langgraph.messages import history_to_langgraph_messages
from app.llm.langgraph.model import (
    KEY_NAME_FOR_PROVIDER,
    ModelConfig,
    build_chat_model,
    resolve_provider_model,
)
from app.llm.langgraph.supervisor import WorkerSpec, _safe_tool_suffix, build_supervisor_app
from app.llm.langgraph.tool_adapter import registry_tools_to_langchain
from app.prompts import (
    _agent_one_liner,
    build_supervisor_prompt,
    load_all_context_files,
    load_effective_main_prompt,
)
from app.services.agent_prompt_cache_service import get_cached_routing
from app.services.secrets_service import get_secret
from app.services.workflow_capabilities_service import (
    build_capabilities_snapshot,
    format_capabilities_for_delegation,
)
from app.tools.agent_registry import build_registry_for_agent
from app.tools.types import ToolContext


# Max number of most-recent messages loaded into the LLM context per turn.
_MAX_HISTORY_MESSAGES = 200


class ChatRunError(Exception):
    pass


async def _google_context_snippet(user_id: str, *, is_supervisor: bool = False) -> str:
    """Return a short system prompt snippet about Google connectivity."""
    token = await prisma.googleoauthtoken.find_unique(where={"userId": user_id})
    if token:
        if is_supervisor:
            return (
                "\n\n## Connected Integrations\n"
                "- **Google account is connected** (email: "
                + (token.googleEmail or "unknown")
                + ").\n"
                "  Gmail and Google Calendar are fully available via your sub-agents.\n"
                "  **When the user asks anything about email, Gmail, sending messages, or calendar events — "
                "immediately delegate to the appropriate sub-agent** (e.g. EmailAssistant for email, "
                "a calendar agent for events). Do NOT say you lack access. "
                "If no dedicated Gmail/Calendar sub-agent exists yet, create one with `agents_create` "
                "or use the `gmail_*` / `gcal_*` tools directly if they appear in Your Direct Tools."
            )
        return (
            "\n\n## Connected Integrations\n"
            "- **Google account is connected.** "
            "You have direct access to Gmail tools (gmail_list_emails, gmail_get_email, gmail_send_email, gmail_search_emails) "
            "and Google Calendar tools (gcal_list_events, gcal_create_event, gcal_update_event, gcal_delete_event). "
            "Use them directly when the user asks about email or calendar tasks."
        )
    if is_supervisor:
        return (
            "\n\n## Connected Integrations\n"
            "- Google account is **not connected**. "
            "Gmail and Google Calendar sub-agents will not be able to access email or calendar data. "
            "If the user asks about email or calendar, tell them to connect their Google account in Settings."
        )
    return (
        "\n\n## Connected Integrations\n"
        "- Google account is **not connected**. "
        "Gmail and Google Calendar tools will not work. "
        "If the user asks about email or calendar, suggest they connect their Google account in Settings."
    )


async def _user_context_snippet(user_id: str) -> str:
    """Build ## About the User section from user.md and soul.md context files.

    {{variable}} placeholders are resolved against the user's profile at runtime
    so the generic default templates automatically reflect real account data.
    """
    import re

    from app.services.user_service import get_user_by_id

    files = load_all_context_files(user_id)
    user_content = files.get("user.md") or ""
    soul_content = files.get("soul.md") or ""
    # Strip HTML comment placeholders so empty templates don't clutter the prompt
    user_content = re.sub(r"<!--.*?-->", "", user_content, flags=re.DOTALL).strip()
    soul_content = re.sub(r"<!--.*?-->", "", soul_content, flags=re.DOTALL).strip()

    if not user_content and not soul_content:
        return ""

    # Resolve {{variable}} placeholders with real user data
    if "{{" in user_content or "{{" in soul_content:
        user = await get_user_by_id(user_id=user_id)
        if user:
            name = (
                getattr(user, "displayName", None) or getattr(user, "username", None) or user.email
            )
            variables = {
                "name": name,
                "email": user.email,
                "timezone": getattr(user, "timezone", None) or "UTC",
                "username": getattr(user, "username", None) or "",
                "display_name": getattr(user, "displayName", None) or "",
            }
            for key, value in variables.items():
                user_content = user_content.replace("{{" + key + "}}", str(value))
                soul_content = soul_content.replace("{{" + key + "}}", str(value))

    parts = ["\n\n## About the User"]
    if user_content:
        parts.append(f"\n\n### User Profile\n{user_content}")
    if soul_content:
        parts.append(f"\n\n### Communication Preferences\n{soul_content}")
    return "".join(parts)


async def _model_config_for_agent(agent: object, user_id: str) -> ModelConfig | None:
    """
    If the agent has a provider+model set, retrieve the user's API key from secrets
    and return a ModelConfig. Returns None to use the environment default.
    """
    provider = getattr(agent, "provider", None)
    model = getattr(agent, "model", None)
    if not provider or not model:
        return None
    secret_key = KEY_NAME_FOR_PROVIDER.get(provider)
    if not secret_key:
        return None
    api_key = await get_secret(user_id=user_id, key=secret_key)
    if not api_key:
        return None  # Key not stored → fall back to env default gracefully
    return ModelConfig(provider=provider, model=model, api_key=api_key)


async def build_conversation_turn_app(
    *,
    user_id: str,
    conversation_id: str,
    extra_context: str | None = None,
    mention_names: list[str] | None = None,
    usage_tracker: object | None = None,
    run_id: str = uuid4().hex,
) -> tuple[object, dict[str, object]]:
    conversation = await prisma.conversation.find_unique(where={"id": conversation_id})
    if conversation is None or conversation.userId != user_id:
        raise ChatRunError("Conversation not found")

    agent = await prisma.agent.find_unique(where={"id": conversation.agentId})
    if agent is None or agent.userId != user_id:
        raise ChatRunError("Agent not found")

    # Always sync sub-agent prompts from code so prompt edits take effect
    # immediately without requiring a logout/login cycle.
    if agent.kind == "main":
        from app.services.agent_service import ensure_default_sub_agents

        await ensure_default_sub_agents(user_id=user_id)

    # Bound the history we load into the LLM context. Fetching every message ever
    # sent in a long thread grew unboundedly (DB transfer + token processing +
    # blocking attachment reads below). We take the most recent messages and
    # restore chronological order. The cap is generous — normal conversations are
    # unaffected, and anything beyond a model's context window is truncated anyway.
    history = list(
        reversed(
            await prisma.message.find_many(
                where={"conversationId": conversation_id},
                order={"createdAt": "desc"},
                take=_MAX_HISTORY_MESSAGES,
            )
        )
    )

    # Execution logging context (internal/dev). One run_id per conversation turn.
    try:
        from app.services.execution_logger import execution_logger

        turn_index = sum(1 for m in history if getattr(m, "role", None) == "user") - 1
        if turn_index < 0:
            turn_index = 0
        execution_logger.set_context_sync(
            conversation_id=conversation_id,
            user_id=user_id,
            run_id=run_id,
            turn_index=turn_index,
            agent_id=getattr(agent, "id", None),
            agent_name=getattr(agent, "name", None),
        )
    except Exception:
        # Never block chat on logging.
        pass

    ctx = ToolContext(user_id=user_id, agent_id=agent.id, conversation_id=conversation.id)
    # Offload to a thread: for messages with attachments this does synchronous
    # file/PDF/image reads that would otherwise block the event loop (stalling
    # every other concurrent request), not just this one.
    messages = await asyncio.to_thread(history_to_langgraph_messages, history, user_id=user_id)

    # Inject mention context by prepending to the last user message.
    # Strip @mention names from the user text so the agent doesn't
    # confuse them with keywords in the actual request.
    if extra_context and messages:
        from langchain_core.messages import HumanMessage

        last = messages[-1]

        # Extract content from either a dict message or a LangChain message object.
        if isinstance(last, dict):
            last_content = last.get("content", "")
        elif hasattr(last, "content"):
            last_content = last.content
        else:
            last_content = None

        if isinstance(last_content, str):
            user_text = last_content
            for name in mention_names or []:
                user_text = user_text.replace(f"<@{name}> ", "").replace(f"<@{name}>", "")
                user_text = user_text.replace(f"@{name} ", "").replace(f"@{name}", "")
            user_text = user_text.strip()
            messages = list(messages[:-1]) + [
                HumanMessage(content=f"{extra_context}\n\n---\nUser request: {user_text}")
            ]
        elif isinstance(last_content, list):
            new_blocks = []
            for block in last_content:
                if isinstance(block, dict) and block.get("type") == "text":
                    user_text = block["text"]
                    for name in mention_names or []:
                        user_text = user_text.replace(f"<@{name}> ", "").replace(f"<@{name}>", "")
                        user_text = user_text.replace(f"@{name} ", "").replace(f"@{name}", "")
                    user_text = user_text.strip()
                    new_blocks.append(
                        {
                            "type": "text",
                            "text": f"{extra_context}\n\n---\nUser request: {user_text}",
                        }
                    )
                else:
                    new_blocks.append(block)
            messages = list(messages[:-1]) + [HumanMessage(content=new_blocks)]

    input_state: dict[str, object] = {"messages": messages}

    main_model_config = await _model_config_for_agent(agent, user_id)

    if agent.kind == "main":
        supervisor_registry = await build_registry_for_agent(agent=agent, ctx=ctx)
        sub_agents = await prisma.agent.find_many(where={"userId": user_id, "kind": "sub"})

        # Pass last 5 messages (excluding the current user message) as context to sub-agents.
        context_messages: tuple = tuple(messages[-6:-1]) if len(messages) > 1 else ()

        # Build capabilities once for Workflow Manager delegation (Phase 3)
        capabilities_for_wm: str | None = None
        if any(a.name == "Workflow Manager" for a in sub_agents):
            try:
                caps = await build_capabilities_snapshot(user_id=user_id)
                capabilities_for_wm = format_capabilities_for_delegation(caps)
            except Exception:
                capabilities_for_wm = None
        # Add user email/timezone so Workflow Manager never needs to ask for them
        try:
            from app.services.user_service import get_user_by_id

            _u = await get_user_by_id(user_id=user_id)
            if _u:
                _user_lines: list[str] = []
                if getattr(_u, "email", None):
                    _user_lines.append(f"- User email: {_u.email}")
                _tz = getattr(_u, "timezone", None) or "UTC"
                _user_lines.append(f"- User timezone: {_tz}")
                if _user_lines:
                    _user_block = (
                        "\n## User Context\n"
                        + "\n".join(_user_lines)
                        + "\nNever ask the user for their email or timezone — use these values directly."
                    )
                    capabilities_for_wm = (capabilities_for_wm or "") + _user_block
        except Exception:
            pass

        # Build every sub-agent's WorkerSpec concurrently. Each spec needs an
        # independent secret lookup + registry build (several DB/IO calls); doing
        # them sequentially made time-to-first-token scale linearly with the
        # number of sub-agents (~9). asyncio.gather collapses that to one wave.
        async def _build_worker_spec(a) -> WorkerSpec:
            worker_config = await _model_config_for_agent(a, user_id)
            delegation_ctx = capabilities_for_wm if a.name == "Workflow Manager" else None
            registry = await build_registry_for_agent(
                agent=a,
                ctx=ToolContext(
                    user_id=user_id, agent_id=a.id, conversation_id=conversation.id
                ),
            )
            return WorkerSpec(
                id=a.id,
                name=a.name,
                prompt=a.systemPrompt or "You are a helpful assistant.",
                description=_agent_one_liner(a),
                registry=registry,
                context_messages=context_messages,
                model_config=worker_config,
                delegation_context=delegation_ctx,
            )

        worker_specs = list(await asyncio.gather(*(_build_worker_spec(a) for a in sub_agents)))

        cached_routing = await get_cached_routing(user_id=user_id)
        supervisor_prompt = build_supervisor_prompt(
            base_prompt=load_effective_main_prompt(user_id),
            registry=supervisor_registry,
            sub_agents=sub_agents,
            cached_routing=cached_routing,
        )
        supervisor_prompt += await _google_context_snippet(user_id, is_supervisor=True)
        supervisor_prompt += await _user_context_snippet(user_id)

        app = build_supervisor_app(
            supervisor_prompt=supervisor_prompt,
            worker_specs=worker_specs,
            ctx=ctx,
            supervisor_registry=supervisor_registry,
            supervisor_model_config=main_model_config,
            usage_tracker=usage_tracker,
        )
        return app, input_state

    registry = await build_registry_for_agent(agent=agent, ctx=ctx)
    tools = registry_tools_to_langchain(registry=registry, ctx=ctx, allowed_tool_names=None)
    callbacks = None
    cb_list: list[object] = []
    if usage_tracker is not None:
        from app.llm.langgraph.usage_tracker import RunUsageTracker

        if isinstance(usage_tracker, RunUsageTracker):
            provider, model_name = resolve_provider_model(config=main_model_config)
            cb_list.append(usage_tracker.handler(provider=provider, model=model_name))

    # Execution logging callback (PROMPT_INPUT / LLM_OUTPUT)
    try:
        from app.llm.langgraph.execution_logging_callback import ExecutionLoggingCallback, execution_logging_enabled

        if execution_logging_enabled():
            provider, model_name = resolve_provider_model(config=main_model_config)
            cb_list.append(ExecutionLoggingCallback(provider=provider, model=model_name))
    except Exception:
        pass

    callbacks = cb_list or None
    model = build_chat_model(streaming=True, config=main_model_config, callbacks=callbacks)
    base_prompt = agent.systemPrompt or "You are a helpful assistant."
    app = create_agent(
        model=model,
        tools=tools,
        name=_safe_tool_suffix(agent.name),
        system_prompt=base_prompt + await _google_context_snippet(user_id),
    )
    return app, input_state
