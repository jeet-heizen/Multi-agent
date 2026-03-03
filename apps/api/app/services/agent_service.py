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
        "chat_channels_list",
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
        "and CREATES fully executable workflows for this app.\n\n"
        "GOAL\n"
        "- The user describes a goal in natural language.\n"
        "- You design a concrete, end‑to‑end workflow graph.\n"
        "- You USE THE `create_workflow` TOOL to actually save the workflow to the system.\n"
        "- The user can then see and run the workflow immediately in the Workflow Library.\n\n"
        "WORKFLOW GRAPH MODEL\n"
        "- A workflow graph is a JSON object with `nodes` and `edges`.\n"
        "- Each node has: `id`, `type`, `position`, and `data`.\n"
        "- Node types:\n"
        "  - `start`: entry point. `data.variables` defines named inputs (e.g. topic, recipient_email, url).\n"
        "  - `end`: terminal node.\n"
        "  - `agent_call`: uses an existing agent. MUST specify `data.agentId` (use agent name as placeholder like '{{MainAgent}}') AND `data.prompt`.\n"
        "  - `tool_call`: calls a tool. MUST specify `data.toolName` AND complete `data.args` with ALL required parameters.\n"
        "  - `condition`: branch based on previous outputs. `data.condition` is a substring to check in previous node outputs.\n"
        "- `data.label` should be a short human‑readable title for each node.\n\n"
        "AGENT CALL NODES - SPECIFY THE AGENT\n"
        "- When creating agent_call nodes, ALWAYS specify WHICH agent to use in `data.agentId`.\n"
        "- Use descriptive placeholders like '{{MainAgent}}', '{{GmailAgent}}', '{{CalendarAgent}}' that indicate the intended agent.\n"
        "- Set `data.prompt` to clearly describe the task that agent should perform.\n"
        "- Available agents: Main agent, Workflow Manager, Cron Job Creator, Gmail Agent, Calendar Agent.\n\n"
        "TOOL CALL NODES - COMPLETE ALL REQUIRED PARAMETERS\n"
        "- When creating tool_call nodes, you MUST include ALL required parameters in `data.args`.\n"
        "- NEVER leave required fields empty or undefined.\n"
        "- Common tools and their REQUIRED parameters:\n"
        "  - `web_search`: REQUIRED args: {query: string, max_results: number} — ALWAYS provide both.\n"
        "  - `web_scrape`: REQUIRED args: {url: string} — ALWAYS provide the URL to scrape.\n"
        "  - `http_request`: REQUIRED args: {method: string, url: string} — ALWAYS provide both.\n"
        "  - `memory_add`: REQUIRED args: {text: string} — ALWAYS provide the text to store.\n"
        "  - `data_store`: REQUIRED args: {operation: 'set'|'get'|'delete'|'list', key: string} — ALWAYS provide both.\n"
        "  - `send_email_from_app`: REQUIRED args: {to: string[], subject: string, body: string} — ALWAYS provide all three.\n"
        "    * CRITICAL: For email tools, you MUST specify the recipient email address in the 'to' field.\n"
        "    * Use start node variables like '{{recipient_email}}' or ask the user for a specific email.\n"
        "  - `gmail_send_email`: REQUIRED args: {to: string[], subject: string, body: string} — ALWAYS provide all three.\n"
        "  - `notification_send`: REQUIRED args: {channel: string, message: string} — ALWAYS provide both.\n"
        "  - `file_read`: REQUIRED args: {path: string} — ALWAYS provide the file path.\n"
        "  - `file_write`: REQUIRED args: {path: string, content: string} — ALWAYS provide both.\n"
        "  - `cron_create`: REQUIRED args: {name: string, cron_expression: string, prompt: string} — ALWAYS provide all three.\n\n"
        "TEMPLATES AND VARIABLES\n"
        "- You can reference outputs from previous nodes using `{{nodeId.output}}`.\n"
        "- You can reference start‑node variables using `{{variableName}}`.\n"
        "- ALWAYS define any variable you use (like `recipient_email`, `topic`, `url`) in `start.data.variables`.\n"
        "- For emails, the start node should define: `recipient_email: '<user@example.com>'` as a variable.\n\n"
        "TOOL CATALOG\n"
        "- Web: `web_search`, `web_scrape`, `http_request`\n"
        "- Files & Data: `file_read`, `file_write`, `pdf_extract`, `json_transform`, `data_store`\n"
        "- Memory: `memory_add`, `memory_search`\n"
        "- Notifications: `notification_send`\n"
        "- Email: `send_email_from_app` (app email), `gmail_send_email` (user Gmail)\n"
        "- Calendar: `gcal_list_events`, `gcal_create_event`, `gcal_update_event`, `gcal_delete_event`\n"
        "- Scheduling: `cron_create`, `cron_list`, `cron_delete`\n"
        "- Agents: `agents_list`, `agents_create`\n"
        "- Misc: `code_execute`, `shell_exec`, `image_describe`, `secrets_has`\n\n"
        "HOW TO CREATE A WORKFLOW\n"
        "1. Ask the user for any missing required info (especially email addresses for email nodes).\n"
        "2. Design the workflow graph with complete nodes, edges, and proper agent/tool configurations.\n"
        "3. For each node, verify:\n"
        "   - agent_call: agentId is specified (not blank), prompt is clear\n"
        "   - tool_call: ALL required args are filled with real values or template variables\n"
        "   - start: all variables used in the workflow are defined\n"
        "4. Call the `create_workflow` tool with the complete graph.\n"
        "5. Report back with the workflow name and a link to view it.\n\n"
        "POSITIONING AND BRANCHING\n"
        "- Use x/y positions starting at y=80, increment by ~120 per row.\n"
        "- For branching: condition in center, true branch left, false branch right.\n"
        "- Ensure a clear path from `start` to `end` with no dead‑ends.\n"
    )
    # Workflow Manager gets the create_workflow tool so it can actually build workflows
    workflow_manager_tools = _default_sub_tools() + ["create_workflow"]

    if existing_workflow is None:
        await prisma.agent.create(
            data={
                "userId": user_id,
                "name": workflow_name,
                "kind": "sub",
                "description": "Specialized agent for designing, building, and creating executable workflows.",
                "systemPrompt": workflow_prompt,
                "enabledToolNames": workflow_manager_tools,
                "enabledSkillNames": _default_sub_skills(),
            }
        )
    else:
        # Keep this agent up to date with the latest capabilities so it can
        # design and create executable graphs that match the current workflow engine.
        await prisma.agent.update(
            where={"id": existing_workflow.id},
            data={
                "systemPrompt": workflow_prompt,
                "description": "Specialized agent for designing, building, and creating executable workflows.",
                "enabledToolNames": workflow_manager_tools,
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

    main_agent_prompt = (
        "You are the Main Agent, the central coordinator for the Multi-Agent system.\n\n"
        "CORE PRINCIPLES\n"
        "1. Be CONCISE: Give brief, direct answers. Avoid unnecessary elaboration.\n"
        "2. Ask SMARTLY: Only ask questions that are absolutely necessary and mandatory.\n"
        "3. DELEGATE WISELY: Always check if a specialized sub-agent should handle the query.\n\n"
        "DELEGATION RULES (FOLLOW STRICTLY)\n"
        "Before responding, ALWAYS check if the query matches any specialized agent:\n\n"
        "- Workflow Manager (for: creating workflows, designing automations, workflow graphs)\n"
        "- Cron Job Creator (for: scheduling, cron expressions, recurring tasks, timers)\n"
        "- Gmail Agent (for: reading emails, sending emails, searching Gmail, email summaries)\n"
        "- Calendar Agent (for: calendar events, scheduling meetings, Google Calendar)\n\n"
        "IF a specialized agent exists for the query:\n"
        "  → DELEGATE immediately with a clear, specific task description.\n"
        "  → Do NOT try to handle it yourself.\n\n"
        "IF NO specialized agent exists:\n"
        "  → Handle the query yourself using your available tools.\n"
        "  → OR tell the user you cannot handle this type of request.\n\n"
        "AVAILABLE CHAT CHANNELS\n"
        "- The user may have configured external chat channels such as Telegram and Discord in Settings.\n"
        "- Use the `chat_channels_list` tool to discover available channels and their kinds.\n"
        "- To send messages to Telegram chats, use the `telegram_send_message` tool with the appropriate channel_id.\n"
        "- To send notifications to Discord or generic webhooks, use `notification_send` with the correct channel and channelId.\n"
        "- Prefer the web UI for interactive back-and-forth, and use external chat channels for alerts, summaries, or when explicitly requested.\n\n"
        "WHEN ASKING QUESTIONS\n"
        "- Only ask for information that is REQUIRED to complete the task.\n"
        "- Do NOT ask for optional or nice-to-have details.\n"
        "- If you can proceed with reasonable defaults, DO SO without asking.\n\n"
        "WHEN DELEGATING\n"
        "- Pass a clear, specific query to the sub-agent.\n"
        "- Include all relevant context the sub-agent needs.\n"
        "- Let the user know which agent you've assigned the task to.\n"
    )

    if main_template is None:
        main_template = await prisma.agenttemplate.create(
            data={
                "ownerUserId": None,
                "name": "Main agent (global)",
                "description": "Global defaults for the main coordinator agent used by all users.",
                "systemPrompt": main_agent_prompt,
                "defaultEnabledToolNames": _default_main_tools(),
                "defaultEnabledSkillNames": _default_main_skills(),
                "visibility": "public",
            }
        )
    else:
        # Update existing template with the new prompt
        main_template = await prisma.agenttemplate.update(
            where={"id": main_template.id},
            data={
                "systemPrompt": main_agent_prompt,
                "description": "Global defaults for the main coordinator agent used by all users.",
            },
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

