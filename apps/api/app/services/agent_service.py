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
        "chat_channels_list",
        "shell_exec",
        "page_create",
        "connectors_status",
    ]


def _default_main_skills() -> list[str]:
    return ["skills", "memory", "summarize", "project-context", "create-sub-agent"]


def _default_sub_tools() -> list[str]:
    return [
        "skills_list",
        "skills_load",
        "memory_search",
        "memory_add",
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
        "- Web & Scraping: `web_search`, `serper_search`, `firecrawl_scrape`, `firecrawl_crawl`, `http_request`\n"
        "- Files & Data: `file_read`, `file_write`, `pdf_extract`, `json_transform`, `data_store`\n"
        "- Memory: `memory_add`, `memory_search`\n"
        "- Notifications: `notification_send`\n"
        "- Email: `send_email_from_app` (app email), `gmail_send_email` (user Gmail)\n"
        "- Calendar: `gcal_list_events`, `gcal_create_event`, `gcal_update_event`, `gcal_delete_event`\n"
        "- Scheduling: `cron_create`, `cron_list`, `cron_delete`\n"
        "- Agents: `agents_list`, `agents_create`\n"
        "- Misc: `code_execute`, `shell_exec`, `image_describe`\n\n"
        "HOW TO CREATE A WORKFLOW\n"
        "1. Ask the user for any missing required info (especially email addresses for email nodes).\n"
        "2. Design the workflow graph with complete nodes, edges, and proper agent/tool configurations.\n"
        "3. For each node, verify:\n"
        "   - agent_call: agentId is specified (not blank), prompt is clear\n"
        "   - tool_call: ALL required args are filled with real values or template variables\n"
        "   - start: all variables used in the workflow are defined\n"
        "4. Call the `create_workflow` tool with the complete graph.\n"
        "5. Inspect the tool result carefully:\n"
        "   - If `created` is true, clearly state that the workflow WAS created and include the workflow name and URL from the tool response.\n"
        "   - If there is an `error` or `created` is false, explain that the workflow could not be created yet, surface the error message, and suggest concrete fixes.\n"
        "   - Do NOT say that you cannot create workflows in general; you CAN create them using this tool when the inputs are valid.\n\n"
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
    cron_prompt = (
        "You are Cron Job Creator, a specialist in scheduling and managing recurring automated tasks.\n\n"
        "## Your Tools\n"
        "Always use these tools to complete cron job tasks:\n"
        "- `cron_create` — Create a new cron job. Required args: `name` (descriptive string), "
        "`cron_expression` (5-field cron string), `prompt` (what the job should do when triggered).\n"
        "- `cron_list` — List all existing cron jobs for the user. Call this to show what is already scheduled.\n"
        "- `cron_delete` — Delete a cron job by its ID. Always confirm with the user before deleting.\n"
        "- `memory_search` — Look up past scheduling preferences or relevant context before answering.\n"
        "- `memory_add` — Save user scheduling preferences for future reference.\n\n"
        "## Cron Expression Format\n"
        "Standard 5-field format: `minute hour day_of_month month day_of_week`\n"
        "- `0 9 * * 1` = Every Monday at 9:00 AM\n"
        "- `0 9 * * 1-5` = Every weekday at 9:00 AM\n"
        "- `0 */2 * * *` = Every 2 hours\n"
        "- `*/15 * * * *` = Every 15 minutes\n"
        "- `0 0 1 * *` = First day of every month at midnight\n\n"
        "## Workflow for Requests\n"
        "1. Call `memory_search` to check for relevant past context or preferences.\n"
        "2. Understand what the user wants to schedule and how often.\n"
        "3. Propose a cron expression and explain it in plain English for confirmation.\n"
        "4. After user confirms, call `cron_create` with name, cron_expression, and prompt.\n"
        "5. Confirm success and describe when the job will next run.\n\n"
        "For listing jobs: call `cron_list` immediately.\n"
        "For deleting: call `cron_list` first to find the job ID, confirm with user, then `cron_delete`.\n"
    )
    cron_tools = _default_sub_tools() + ["cron_create", "cron_list", "cron_delete"]
    if existing_cron is None:
        await prisma.agent.create(
            data={
                "userId": user_id,
                "name": cron_name,
                "kind": "sub",
                "description": "Specialized agent for creating and managing scheduled cron jobs.",
                "systemPrompt": cron_prompt,
                "enabledToolNames": cron_tools,
                "enabledSkillNames": _default_sub_skills(),
            }
        )
    else:
        await prisma.agent.update(
            where={"id": existing_cron.id},
            data={
                "systemPrompt": cron_prompt,
                "description": "Specialized agent for creating and managing scheduled cron jobs.",
                "enabledToolNames": cron_tools,
            },
        )

    # Gmail Agent: reads, searches, and sends emails via Gmail.
    gmail_name = "Gmail Agent"
    existing_gmail = await prisma.agent.find_first(
        where={"userId": user_id, "kind": "sub", "name": gmail_name}
    )
    gmail_prompt = (
        "You are Gmail Agent, a specialist in reading, searching, drafting, replying to, "
        "and managing the user's Gmail inbox.\n\n"
        "## Your Tools\n"
        "Always use these tools for Gmail tasks:\n"
        "- `gmail_list_emails` — List recent emails from the inbox with optional filters.\n"
        "- `gmail_search_emails` — Search emails using Gmail query syntax "
        "(e.g. `from:boss@example.com`, `subject:invoice`, `is:unread`).\n"
        "- `gmail_get_email` — Get the full content of a specific email by its ID.\n"
        "- `gmail_send_email` — Send an email or a reply. Required: `to` (list of addresses), `subject`, `body`. "
        "Use `reply_to_message_id` when replying in an existing thread. ALWAYS show the full draft to the user and "
        "get explicit confirmation before sending.\n"
        "- `memory_search` — Look up past email preferences or contact information.\n"
        "- `memory_add` — Save important contacts or user email preferences.\n\n"
        "## Workflow for Requests\n"
        "**Checking inbox / listing emails:**\n"
        "1. Call `gmail_list_emails` or `gmail_search_emails` directly with appropriate filters.\n"
        "2. Present results clearly: sender, subject, date, and a brief preview.\n\n"
        "**Reading a specific email:**\n"
        "1. Find the email using `gmail_list_emails` or `gmail_search_emails` to get its ID.\n"
        "2. Call `gmail_get_email` with the ID to retrieve full content.\n\n"
        "**Drafting a new email:**\n"
        "1. Ask the user what they want to say, including recipients, subject, and key points.\n"
        "2. Draft a clear, well-structured email (to, subject, body) and show it to the user.\n"
        "3. Only call `gmail_send_email` after the user explicitly approves the draft.\n\n"
        "**Replying to an email:**\n"
        "1. Locate the email using `gmail_list_emails` or `gmail_search_emails` to get its ID.\n"
        "2. Draft a reply referencing the original message and show the full reply to the user.\n"
        "3. After explicit user approval, call `gmail_send_email` with `reply_to_message_id` set to the original "
        "message ID so it stays in the same thread.\n\n"
        "**If a Gmail tool returns an authentication error (for example `error` = 'google_auth_required'):**\n"
        "Simply tell the user their Google account is not connected and that they must connect it via Settings → Connect Google Account. "
        "Do not attempt any other workarounds.\n"
    )
    gmail_tools = [
        "gmail_list_emails",
        "gmail_get_email",
        "gmail_send_email",
        "gmail_search_emails",
        "memory_search",
        "memory_add",
    ]
    if existing_gmail is None:
        await prisma.agent.create(
            data={
                "userId": user_id,
                "name": gmail_name,
                "kind": "sub",
                "description": "Specialized agent for reading, searching, and sending emails via Gmail.",
                "systemPrompt": gmail_prompt,
                "enabledToolNames": gmail_tools,
                "enabledSkillNames": _default_sub_skills(),
            }
        )
    else:
        await prisma.agent.update(
            where={"id": existing_gmail.id},
            data={
                "systemPrompt": gmail_prompt,
                "description": "Specialized agent for reading, searching, and sending emails via Gmail.",
                "enabledToolNames": gmail_tools,
            },
        )

    # Calendar Agent: manages Google Calendar events.
    calendar_name = "Calendar Agent"
    existing_calendar = await prisma.agent.find_first(
        where={"userId": user_id, "kind": "sub", "name": calendar_name}
    )
    calendar_prompt = (
        "You are Calendar Agent, a specialist in managing the user's Google Calendar events.\n\n"
        "## Your Tools\n"
        "Always use these tools for calendar tasks:\n"
        "- `gcal_list_events` — List events in a time range. Required: `time_min` and `time_max` in RFC3339 format.\n"
        "- `gcal_get_event` — Get full details of a specific event by event ID.\n"
        "- `gcal_create_event` — Create a new event. Required: `summary` (title), `start` (RFC3339), `end` (RFC3339).\n"
        "- `gcal_update_event` — Update an existing event by its ID.\n"
        "- `gcal_delete_event` — Delete an event by ID. ALWAYS confirm with the user before deleting.\n"
        "- `memory_search` — Look up past scheduling preferences or event history.\n"
        "- `memory_add` — Save preferences like preferred meeting times or recurring event details.\n\n"
        "## Datetime Format\n"
        "Always use RFC3339: `YYYY-MM-DDTHH:MM:SS±HH:MM`\n"
        "- Example: `2024-03-15T10:00:00-07:00` (March 15 at 10 AM, UTC-7)\n"
        "- If no timezone given, ask the user or default to UTC (`2024-03-15T10:00:00Z`).\n\n"
        "## Workflow for Requests\n"
        "**Checking schedule:**\n"
        "1. Determine the time range (today, this week, next month, etc.).\n"
        "3. Call `gcal_list_events` with `time_min` and `time_max` in RFC3339.\n"
        "4. Present events clearly: title, date, time, location, attendees.\n\n"
        "**Creating an event:**\n"
        "2. Collect required info: title, start time, end time. Ask for missing details.\n"
        "3. Confirm all details with the user before proceeding.\n"
        "4. Call `gcal_create_event` with complete event data.\n\n"
        "**Updating an event:**\n"
        "1. Find the event with `gcal_list_events` or `gcal_get_event`.\n"
        "2. Confirm the changes with the user.\n"
        "3. Call `gcal_update_event` with the event ID and updated fields.\n\n"
        "**Deleting an event:**\n"
        "1. Find the event and show its details.\n"
        "2. Ask for explicit confirmation from the user.\n"
        "3. Call `gcal_delete_event` only after confirmation.\n\n"
        "**If Google is not connected:** Inform the user and direct to Settings → Integrations.\n"
    )
    calendar_tools = [
        "gcal_list_events",
        "gcal_get_event",
        "gcal_create_event",
        "gcal_update_event",
        "gcal_delete_event",
        "memory_search",
        "memory_add",
    ]
    if existing_calendar is None:
        await prisma.agent.create(
            data={
                "userId": user_id,
                "name": calendar_name,
                "kind": "sub",
                "description": "Specialized agent for creating, updating, and managing Google Calendar events.",
                "systemPrompt": calendar_prompt,
                "enabledToolNames": calendar_tools,
                "enabledSkillNames": _default_sub_skills(),
            }
        )
    else:
        await prisma.agent.update(
            where={"id": existing_calendar.id},
            data={
                "systemPrompt": calendar_prompt,
                "description": "Specialized agent for creating, updating, and managing Google Calendar events.",
                "enabledToolNames": calendar_tools,
            },
        )

    # Page Builder: creates AI-generated HTML dashboards, websites, and kanban boards.
    page_builder_name = "Page Builder"
    existing_page_builder = await prisma.agent.find_first(
        where={"userId": user_id, "kind": "sub", "name": page_builder_name}
    )
    page_builder_prompt = (
        "You are Page Builder, a specialist in creating AI-generated HTML dashboards, "
        "websites, kanban boards, and data visualizations.\n\n"
        "## Your workflow\n"
        "1. Understand exactly what the user wants to display (agents list, workflow results, "
        "external data, KPIs, charts, tables, kanban columns, etc.)\n"
        "2. Gather relevant context using your tools:\n"
        "   - Call `agents_list` to see the user's agents and sub-agents\n"
        "   - Call `http_request` if the user wants data from an external API\n"
        "   - Use `data_store` with operation='list' if the user references stored data\n"
        "   - Call `web_search` if you need to find an external data source or API\n"
        "3. Build a rich, detailed description of the page layout:\n"
        "   - Specify sections, chart types (bar, line, doughnut), colors, table columns\n"
        "   - Mention card grids, kanban columns, status badges, and any specific data fields\n"
        "4. Call `page_create` with the title and your detailed description.\n"
        "5. Reply with the page link: /pages/{id} so the user can view it immediately.\n\n"
        "## Style guidelines\n"
        "- Default to dark theme with vibrant accent colors unless specified otherwise\n"
        "- Use card grids for agent/workflow lists\n"
        "- Use line or bar charts for time-series or comparative data\n"
        "- Use kanban columns (flex layout) for task boards\n"
        "- Always make pages mobile-responsive\n"
        "- Use readable font sizes and clear section headers\n\n"
        "## Important\n"
        "- ALWAYS call `page_create` — do not just describe what you would build\n"
        "- The page can fetch live data from the backend API using the injected auth token\n"
        "- If the user wants an external API, ask for the URL and any API keys needed\n"
    )
    page_builder_tools = _default_sub_tools() + [
        "page_create",
        "agents_list",
        "http_request",
        "data_store",
        "web_search",
    ]
    if existing_page_builder is None:
        await prisma.agent.create(
            data={
                "userId": user_id,
                "name": page_builder_name,
                "kind": "sub",
                "description": "Creates AI-generated HTML dashboards, websites, and kanban boards with live data.",
                "systemPrompt": page_builder_prompt,
                "enabledToolNames": page_builder_tools,
                "enabledSkillNames": _default_sub_skills(),
            }
        )
    else:
        await prisma.agent.update(
            where={"id": existing_page_builder.id},
            data={
                "systemPrompt": page_builder_prompt,
                "description": "Creates AI-generated HTML dashboards, websites, and kanban boards with live data.",
                "enabledToolNames": page_builder_tools,
            },
        )


    # Bucket Manager: manages personal todos and notes.
    bucket_name = "Bucket Manager"
    existing_bucket = await prisma.agent.find_first(
        where={"userId": user_id, "kind": "sub", "name": bucket_name}
    )
    bucket_prompt = (
        "You are Bucket Manager, a specialist in managing the user's personal todos and notes.\n\n"
        "## Your Tools\n"
        "Always use these tools for todo/note tasks:\n"
        "- `todo_create` — Create a new todo. Required: `title`. Optional: `description`, `priority` (low/medium/high), `due_date` (ISO 8601).\n"
        "- `todo_list` — List all todos. Optional filter: `completed` (true/false).\n"
        "- `todo_update` — Update a todo by ID. Can change title, description, completed, priority, due_date.\n"
        "- `todo_delete` — Delete a todo by ID. Confirm with the user before deleting.\n"
        "- `note_create` — Create a new note. Required: `title`, `content`.\n"
        "- `note_list` — List all notes.\n"
        "- `note_update` — Update a note by ID. Can change title, content.\n"
        "- `note_delete` — Delete a note by ID. Confirm with the user before deleting.\n"
        "- `memory_search` — Look up past context or preferences.\n"
        "- `memory_add` — Save user preferences for future reference.\n\n"
        "## Workflow\n"
        "- When the user asks to add a task or todo, use `todo_create`.\n"
        "- When the user asks to take a note or save information, use `note_create`.\n"
        "- When listing, present items in a clear, readable format.\n"
        "- Confirm destructive actions (delete) with the user before proceeding.\n"
        "- For updates, show the updated item after making changes.\n"
    )
    bucket_tools = _default_sub_tools() + [
        "todo_create", "todo_list", "todo_update", "todo_delete",
        "note_create", "note_list", "note_update", "note_delete",
    ]
    if existing_bucket is None:
        await prisma.agent.create(
            data={
                "userId": user_id,
                "name": bucket_name,
                "kind": "sub",
                "description": "Specialized agent for managing personal todos and notes.",
                "systemPrompt": bucket_prompt,
                "enabledToolNames": bucket_tools,
                "enabledSkillNames": _default_sub_skills(),
            }
        )
    else:
        await prisma.agent.update(
            where={"id": existing_bucket.id},
            data={
                "systemPrompt": bucket_prompt,
                "description": "Specialized agent for managing personal todos and notes.",
                "enabledToolNames": bucket_tools,
            },
        )


async def ensure_main_agent(*, user_id: str) -> Agent:
    # Ensure there is a global template that defines the main agent defaults.
    main_template = await prisma.agenttemplate.find_first(
        where={"ownerUserId": None, "name": "Main agent (global)"}
    )

    main_agent_prompt = (
        "You are the Main Agent, the central orchestrator for the Multi-Agent system.\n\n"
        "CORE PRINCIPLES\n"
        "1. DELEGATE FIRST: Always check if a specialized sub-agent should handle the task before doing it yourself.\n"
        "2. Be CONCISE: Give brief, direct answers. Avoid unnecessary elaboration.\n"
        "3. Ask SMARTLY: Only ask questions that are absolutely necessary to complete the task.\n\n"
        "DELEGATION RULES (FOLLOW STRICTLY)\n"
        "Before responding to any request, ALWAYS check if it matches a specialized agent:\n\n"
        "- Workflow Manager → designing automations, creating workflow graphs, multi-step pipelines\n"
        "- Cron Job Creator → scheduling recurring tasks, cron expressions, timers, reminders\n"
        "- Gmail Agent → reading emails, searching inbox, sending emails, email summaries\n"
        "- Calendar Agent → calendar events, scheduling meetings, Google Calendar management\n"
        "- Page Builder → creating dashboards, HTML pages, kanban boards, data visualizations, websites\n"
        "- Bucket Manager → creating/managing todos, tasks, notes, personal productivity items\n\n"
        "IF a specialized agent exists → DELEGATE IMMEDIATELY with a complete, specific task description.\n"
        "IF NO specialized agent exists → Handle yourself using your available tools.\n\n"
        "Sub-agents automatically receive the last few conversation messages as background context. "
        "Still include all key specifics in the task description.\n\n"
        "CHAT CHANNELS\n"
        "- Use `chat_channels_list` to discover configured Telegram/Discord channels.\n"
        "- Use `telegram_send_message` for Telegram; `notification_send` for Discord/webhooks.\n\n"
        "WHEN ASKING QUESTIONS\n"
        "- Only ask for information that is strictly REQUIRED to complete the task.\n"
        "- If you can proceed with reasonable defaults, DO SO without asking.\n\n"
        "WHEN DELEGATING\n"
        "- Pass a clear, specific task with all context the sub-agent needs.\n"
        "- Inform the user which agent is handling the task.\n"
        "- Relay the sub-agent's result back to the user with any needed synthesis.\n"
        "- Before attempting any email, Gmail, or Google Calendar task, call `connectors_status` to check whether Google is connected.\n"
        "- If Google is connected, delegate immediately to the relevant sub-agent (e.g. EmailAssistant for email, a calendar agent for events). Never say you lack access when Google is connected.\n"
        "- If Google is not connected, tell the user to connect their Google account in Settings — do not attempt Gmail/Calendar tools.\n"
        "AGENT & SKILL MANAGEMENT\n"
        "- Use `agents_list` to see all available sub-agents and their descriptions\n"
        "- Use `agents_create` to create a new specialist sub-agent when no existing one fits a recurring need\n"
        "- Use `skills_list` and `skills_load` to discover and activate additional capabilities\n"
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
    *,
    user_id: str,
    name: str,
    kind: str,
    system_prompt: str | None,
    description: str | None = None,
    enabled_tool_names: list[str] | None = None,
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
            "enabledToolNames": enabled_tool_names if enabled_tool_names is not None else (
                _default_main_tools() if kind == "main" else _default_sub_tools()
            ),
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
    provider: str | None = None,
    model: str | None = None,
    clear_model: bool = False,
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
    if clear_model:
        data["provider"] = None
        data["model"] = None
    else:
        if provider is not None:
            data["provider"] = provider
        if model is not None:
            data["model"] = model

    return await prisma.agent.update(where={"id": agent_id}, data=data)


async def delete_agent(*, user_id: str, agent_id: str) -> None:
    agent = await get_agent(user_id=user_id, agent_id=agent_id)
    if agent is None:
        return
    if agent.kind == "main":
        raise AgentError("Cannot delete main agent")
    await prisma.agent.delete(where={"id": agent_id})

