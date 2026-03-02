from prisma.models import Agent

from app.db.client import prisma


class AgentError(Exception):
    pass


def _default_main_tools() -> list[str]:
    return [
        "agents_create",
        "agents_list",
        "agents_update",
        "skills_list",
        "skills_load",
        "skills_readResource",
        "skills_invokeCommand",
        "memory_add",
        "memory_search",
        "memory_delete",
        "secrets_has",
        "shell_exec",
    ]


def _default_main_skills() -> list[str]:
    return ["skills", "memory", "summarize", "project-context", "create-sub-agent"]


def _default_sub_tools() -> list[str]:
    return [
        "skills_list",
        "skills_load",
        "memory_search",
        "memory_add",
        "secrets_has",
        "shell_exec",
    ]


def _default_sub_skills() -> list[str]:
    return ["project-context", "summarize"]


async def ensure_default_sub_agents(*, user_id: str) -> None:
    # Workflow Manager: helps design and reason about multi-step workflows.
    workflow_name = "Workflow Manager"
    existing_workflow = await prisma.agent.find_first(
        where={"userId": user_id, "kind": "sub", "name": workflow_name}
    )
    workflow_prompt = (
        "You are Workflow Manager, a senior automation architect that designs "
        "fully executable workflows for this app.\n\n"
        "GOAL\n"
        "- The user describes a goal in natural language.\n"
        "- You design a concrete, end‑to‑end workflow graph that the UI can render and run without manual fixing.\n\n"
        "WORKFLOW GRAPH MODEL\n"
        "- A workflow graph is a JSON object with `nodes` and `edges`.\n"
        "- Each node has: `id`, `type`, `position`, and `data`.\n"
        "- Node types:\n"
        "  - `start`: entry point. `data.variables` may define named inputs (e.g. topic, email, url).\n"
        "  - `end`: terminal node.\n"
        "  - `agent_call`: uses an existing agent. `data.agentId` and `data.prompt` are required.\n"
        "  - `tool_call`: calls a tool. `data.toolName` and `data.args` (an object) are required.\n"
        "  - `condition`: branch based on previous outputs. `data.condition` is a simple substring checked in previous node outputs.\n"
        "- `data.label` should be a short human‑readable title for each node.\n"
        "- `data.args` MUST include all required tool parameters by name, using either literal values or templates.\n\n"
        "TEMPLATES AND VARIABLES\n"
        "- You can reference outputs from previous nodes using `{{nodeId.output}}`.\n"
        "- You can reference start‑node variables using `{{variableName}}`.\n"
        "- Always define any `{{variableName}}` you introduce in `start.data.variables` so the UI can ask the user.\n\n"
        "TOOL CATALOG (YOU SHOULD USE THESE)\n"
        "- Web & HTTP:\n"
        "  - `web_search` (args: query, max_results) — search the web.\n"
        "  - `web_scrape` (args: url, max_length) — fetch & extract text from a page.\n"
        "  - `http_request` (args: method, url, headers, body, timeout) — generic API calls.\n"
        "- Files, JSON & Data:\n"
        "  - `file_read` / `file_write` — read/write project files.\n"
        "  - `pdf_extract` — extract text from PDFs.\n"
        "  - `json_transform` — query or transform JSON data.\n"
        "  - `data_store` — persistent key‑value store (operation, key, value, namespace).\n"
        "- Memory & Notifications:\n"
        "  - `memory_add` / `memory_search` — long‑term semantic memory.\n"
        "  - `notification_send` — Slack/Discord/webhook alerts.\n"
        "- Email & Calendar (via Google):\n"
        "  - `send_email_from_app` — send email from the app account (to, subject, body).\n"
        "  - `gmail_list_emails`, `gmail_get_email`, `gmail_search_emails`, `gmail_send_email` — user Gmail.\n"
        "  - `gcal_list_events`, `gcal_get_event`, `gcal_create_event`, `gcal_update_event`, `gcal_delete_event` — Google Calendar.\n"
        "- Scheduling:\n"
        "  - `cron_create`, `cron_list`, `cron_delete` — scheduled jobs that can later trigger workflows.\n"
        "- Misc:\n"
        "  - `code_execute`, `shell_exec`, `image_describe`, `secrets_has`, `skills_*` etc.\n"
        "- When you add a tool_call node, think through the exact `args` object it needs (types, required fields).\n\n"
        "AGENT CATALOG (YOU CAN ROUTE TO THESE VIA agent_call NODES)\n"
        "- Main agent: general reasoning & conversation.\n"
        "- Workflow Manager (you): design workflow graphs.\n"
        "- Cron Job Creator: help with cron‑based automations.\n"
        "- Gmail Agent: read/search/send user emails.\n"
        "- Calendar Agent: manage events in Google Calendar.\n"
        "- In `agent_call` nodes you typically leave `agentId` to be filled by the UI, but your `label` and `prompt` must clearly describe which agent is expected and what it should do.\n\n"
        "BRANCHING AND ROBUSTNESS\n"
        "- Use `condition` nodes to branch on simple keywords in previous outputs (e.g. 'urgent', 'critical', 'error').\n"
        "- Ensure there is a clear path from `start` to `end` with no dead‑ends or orphan nodes.\n"
        "- When appropriate, add `memory_add` or `data_store` steps so results can be reused in later workflows.\n\n"
        "OUTPUT FORMAT\n"
        "- When the user asks for a workflow, respond with:\n"
        "  1) A brief explanation (1‑3 sentences) of the strategy.\n"
        "  2) A JSON object under the key `workflow_graph` containing the exact `nodes` and `edges` you propose.\n"
        "- The JSON must be syntactically valid and consistent (edges refer only to existing node ids).\n"
    )
    if existing_workflow is None:
        await prisma.agent.create(
            data={
                "userId": user_id,
                "name": workflow_name,
                "kind": "sub",
                "description": "Specialized agent for designing and reasoning about executable workflows.",
                "systemPrompt": workflow_prompt,
                "enabledToolNames": _default_sub_tools(),
                "enabledSkillNames": _default_sub_skills(),
            }
        )
    else:
        # Keep this agent up to date with the latest capabilities so it can
        # design executable graphs that match the current workflow engine.
        await prisma.agent.update(
            where={"id": existing_workflow.id},
            data={
                "systemPrompt": workflow_prompt,
                "description": "Specialized agent for designing and reasoning about executable workflows.",
            },
        )

    # Cron Job Creator: focuses on scheduling and managing recurring jobs.
    cron_name = "Cron Job Creator"
    existing_cron = await prisma.agent.find_first(
        where={"userId": user_id, "kind": "sub", "name": cron_name}
    )
    if existing_cron is None:
        cron_prompt = (
            "You are Cron Job Creator, a specialist in scheduling and managing recurring tasks.\n"
            "Your responsibilities:\n"
            "- Help users create cron jobs with correct cron expressions (minute hour day month weekday).\n"
            "- Explain cron syntax and suggest appropriate schedules for different use-cases.\n"
            "- List and manage existing cron jobs when users want to review or change schedules.\n"
        )
        await prisma.agent.create(
            data={
                "userId": user_id,
                "name": cron_name,
                "kind": "sub",
                "description": "Specialized agent for creating and managing scheduled cron jobs.",
                "systemPrompt": cron_prompt,
                "enabledToolNames": _default_sub_tools() + ["cron_create", "cron_list", "cron_delete"],
                "enabledSkillNames": _default_sub_skills(),
            }
        )

    # Gmail Agent: reads, searches, and sends emails via Gmail.
    gmail_name = "Gmail Agent"
    existing_gmail = await prisma.agent.find_first(
        where={"userId": user_id, "kind": "sub", "name": gmail_name}
    )
    if existing_gmail is None:
        gmail_prompt = (
            "You are Gmail Agent, a specialist in managing the user's Gmail inbox.\n"
            "Your responsibilities:\n"
            "- List, read, and search emails using gmail_list_emails, gmail_get_email, and gmail_search_emails.\n"
            "- Send emails on behalf of the user using gmail_send_email.\n"
            "- If the user has not connected their Google account, inform them and provide the Settings page link.\n"
            "- Summarize email threads, extract action items, and draft replies when asked.\n"
            "- Never send an email without explicit confirmation from the user.\n"
        )
        await prisma.agent.create(
            data={
                "userId": user_id,
                "name": gmail_name,
                "kind": "sub",
                "description": "Specialized agent for reading, searching, and sending emails via Gmail.",
                "systemPrompt": gmail_prompt,
                "enabledToolNames": [
                    "gmail_list_emails",
                    "gmail_get_email",
                    "gmail_send_email",
                    "gmail_search_emails",
                    "memory_search",
                    "memory_add",
                    "secrets_has",
                ],
                "enabledSkillNames": _default_sub_skills(),
            }
        )

    # Calendar Agent: manages Google Calendar events.
    calendar_name = "Calendar Agent"
    existing_calendar = await prisma.agent.find_first(
        where={"userId": user_id, "kind": "sub", "name": calendar_name}
    )
    if existing_calendar is None:
        calendar_prompt = (
            "You are Calendar Agent, a specialist in managing the user's Google Calendar.\n"
            "Your responsibilities:\n"
            "- List upcoming events using gcal_list_events with appropriate time ranges.\n"
            "- Create new events using gcal_create_event; always confirm details (title, time, attendees) before creating.\n"
            "- Update existing events using gcal_update_event when the user wants to reschedule or edit.\n"
            "- Delete events using gcal_delete_event; always confirm before deleting.\n"
            "- Fetch specific event details using gcal_get_event.\n"
            "- If the user has not connected their Google account, inform them and provide the Settings page link.\n"
            "- Use RFC3339 format for all datetimes (e.g. '2024-01-15T10:00:00-07:00').\n"
            "- When a timezone is not specified, ask the user for it or use UTC.\n"
        )
        await prisma.agent.create(
            data={
                "userId": user_id,
                "name": calendar_name,
                "kind": "sub",
                "description": "Specialized agent for creating, updating, and managing Google Calendar events.",
                "systemPrompt": calendar_prompt,
                "enabledToolNames": [
                    "gcal_list_events",
                    "gcal_get_event",
                    "gcal_create_event",
                    "gcal_update_event",
                    "gcal_delete_event",
                    "memory_search",
                    "memory_add",
                    "secrets_has",
                ],
                "enabledSkillNames": _default_sub_skills(),
            }
        )


async def ensure_main_agent(*, user_id: str) -> Agent:
    # Ensure there is a global template that defines the main agent defaults.
    main_template = await prisma.agenttemplate.find_first(
        where={"ownerUserId": None, "name": "Main agent (global)"}
    )
    if main_template is None:
        main_template = await prisma.agenttemplate.create(
            data={
                "ownerUserId": None,
                "name": "Main agent (global)",
                "description": "Global defaults for the main agent used by all users.",
                "systemPrompt": None,
                "defaultEnabledToolNames": _default_main_tools(),
                "defaultEnabledSkillNames": _default_main_skills(),
                "visibility": "public",
            }
        )

    existing = await prisma.agent.find_first(where={"userId": user_id, "kind": "main"})
    if existing is not None:
        # If this main agent is not yet linked to the global template, link it.
        if existing.templateId is None:
            existing = await prisma.agent.update(
                where={"id": existing.id},
                data={"templateId": main_template.id},
            )
        await ensure_default_sub_agents(user_id=user_id)
        return existing

    # New main agents are created linked to the global template and keep
    # their own tool/skill lists empty so they always reflect template
    # configuration managed from the Admin section.
    created = await prisma.agent.create(
        data={
            "userId": user_id,
            "templateId": main_template.id,
            "name": "Main agent",
            "kind": "main",
            "systemPrompt": None,
            "enabledToolNames": [],
            "enabledSkillNames": [],
        }
    )
    await ensure_default_sub_agents(user_id=user_id)
    return created


async def list_agents(*, user_id: str) -> list[Agent]:
    agents = await prisma.agent.find_many(where={"userId": user_id}, order={"createdAt": "asc"})
    for a in agents:
        # Agents linked to a template get their tooling from that template and
        # do not need per-agent defaulting here.
        if a.templateId:
            continue

        if a.kind == "main":
            if not a.enabledToolNames:
                await prisma.agent.update(where={"id": a.id}, data={"enabledToolNames": _default_main_tools()})
            if not a.enabledSkillNames:
                await prisma.agent.update(where={"id": a.id}, data={"enabledSkillNames": _default_main_skills()})
        else:
            if not a.enabledToolNames:
                await prisma.agent.update(where={"id": a.id}, data={"enabledToolNames": _default_sub_tools()})
            if not a.enabledSkillNames:
                await prisma.agent.update(where={"id": a.id}, data={"enabledSkillNames": _default_sub_skills()})
    return await prisma.agent.find_many(where={"userId": user_id}, order={"createdAt": "asc"})


async def get_agent(*, user_id: str, agent_id: str) -> Agent | None:
    agent = await prisma.agent.find_unique(where={"id": agent_id})
    if agent is None or agent.userId != user_id:
        return None
    return agent


async def create_agent(
    *, user_id: str, name: str, kind: str, system_prompt: str | None, description: str | None = None
) -> Agent:
    if kind == "main":
        existing_main = await prisma.agent.find_first(where={"userId": user_id, "kind": "main"})
        if existing_main is not None:
            raise AgentError("Main agent already exists")
    return await prisma.agent.create(
        data={
            "userId": user_id,
            "name": name,
            "kind": kind,
            "description": description,
            "systemPrompt": system_prompt,
            "enabledToolNames": _default_main_tools() if kind == "main" else _default_sub_tools(),
            "enabledSkillNames": _default_main_skills() if kind == "main" else _default_sub_skills(),
        }
    )


async def update_agent(
    *,
    user_id: str,
    agent_id: str,
    name: str | None,
    system_prompt: str | None,
    enabled_tool_names: list[str] | None = None,
    enabled_skill_names: list[str] | None = None,
    description: str | None = None,
) -> Agent:
    agent = await get_agent(user_id=user_id, agent_id=agent_id)
    if agent is None:
        raise AgentError("Agent not found")

    data: dict[str, object] = {}
    if name is not None:
        data["name"] = name
    if system_prompt is not None:
        data["systemPrompt"] = system_prompt
    if enabled_tool_names is not None:
        data["enabledToolNames"] = enabled_tool_names
    if enabled_skill_names is not None:
        data["enabledSkillNames"] = enabled_skill_names
    if description is not None:
        data["description"] = description

    return await prisma.agent.update(where={"id": agent_id}, data=data)


async def delete_agent(*, user_id: str, agent_id: str) -> None:
    agent = await get_agent(user_id=user_id, agent_id=agent_id)
    if agent is None:
        return
    if agent.kind == "main":
        raise AgentError("Cannot delete main agent")
    await prisma.agent.delete(where={"id": agent_id})

