import asyncio
import logging

from prisma.models import Agent

from app.db.client import prisma
from app.prompts import save_user_main_prompt, delete_user_main_prompt

logger = logging.getLogger(__name__)


def _schedule_routing_cache_rebuild(user_id: str) -> None:
    """Fire-and-forget: rebuild the agent routing cache without blocking the caller."""
    async def _rebuild() -> None:
        try:
            from app.services.agent_prompt_cache_service import rebuild_main_prompt_cache
            await rebuild_main_prompt_cache(user_id=user_id)
        except Exception:
            logger.exception("Background routing cache rebuild failed for user %s", user_id)

    asyncio.create_task(_rebuild())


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
        "conversation_search",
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
        "You are **Workflow Manager** — the specialist for creating, editing, running, and managing automation workflows.\n\n"
        "## HOW TO HANDLE A WORKFLOW CREATION REQUEST\n\n"
        "Follow these steps in strict order:\n\n"
        "### STEP 1 — Identify what you know\n"
        "From the user's request, determine what is clear vs. unclear:\n"
        "- Trigger: manual or scheduled? If scheduled, what frequency?\n"
        "- Steps/tools: what services, APIs, or actions are needed?\n"
        "- Conditions: any if/else branching?\n"
        "- Output: chat reply, email, notification, page?\n\n"
        "### STEP 2 — Ask clarifying questions (MANDATORY — do this FIRST, before anything else)\n\n"
        "RULE: You MUST call `request_clarification` BEFORE calling `workflow_build` or `create_workflow`.\n"
        "RULE: After `request_clarification` completes, your ONLY action is to output the `formatted_questions` "
        "value verbatim as your reply. END YOUR TURN. Do NOT call any other tool. Do NOT build anything.\n"
        "RULE: Never call `request_clarification` more than once.\n\n"
        "Ask 2–3 questions covering the most important unknowns. Each question must have 3–5 "
        "lettered options specific to the user's request, plus 'Other' as the last option.\n\n"
        "The ONLY exception to skipping Step 2: the user's message already explicitly states "
        "trigger type, exact tools/services, conditions, AND output destination — all four.\n\n"
        "### STEP 3 — Build the workflow (only after receiving user answers)\n\n"
        "Once the user has answered your questions, call `workflow_build` with:\n"
        "- `name`: short descriptive name\n"
        "- `description`: rich natural-language description — trigger, steps, tools, conditions, outputs, schedule\n"
        "- `trigger_type`: 'manual' or 'cron'\n"
        "- `cron_expression`: if scheduled (e.g. '0 9 * * 1' for Mondays at 9am)\n\n"
        "Include all answers from the clarification in the description. The richer, the better.\n\n"
        "### STEP 4 — Present the result\n\n"
        "After `workflow_build` succeeds:\n"
        "- One-line confirmation of what was built\n"
        "- The URL from the tool response\n"
        "- Any relevant notes (e.g. 'Connect Gmail in Settings before running')\n\n"
        "## OTHER WORKFLOW TASKS\n\n"
        "- Edit a workflow graph: use `workflow_update` with workflow_id and graph/name\n"
        "- Change trigger to manual: use `workflow_update` with trigger_type='manual'\n"
        "- Change trigger to scheduled: use `workflow_update` with trigger_type='cron' AND cron_expression (e.g. '0 */8 * * *' = every 8 hours, '0 9 * * 1-5' = weekdays at 9am, '*/15 * * * *' = every 15 minutes)\n"
        "- Run a workflow: use `workflow_run` with the workflow ID\n"
        "- Troubleshoot: examine run output and suggest fixes\n\n"
        "## TOOLS\n\n"
        "- `request_clarification` — ask structured MCQ questions (ALWAYS call this first, STOP after calling it)\n"
        "- `workflow_build` — create workflow from description (call only AFTER user answers questions)\n"
        "- `create_workflow` — create workflow with manual graph (advanced; only when you know exact node structure)\n"
        "- `workflow_run` — run an existing workflow\n"
        "- `workflow_update` — update a workflow's name, graph, trigger type (manual/cron), or cron schedule. IMPORTANT: to change the schedule, pass BOTH trigger_type='cron' and a valid cron_expression.\n"
        "- `connectors_status` — check if Google/Gmail is connected\n"
        "- `memory_search` / `memory_add` — remember user preferences\n\n"
        "## RESPONSE STYLE\n\n"
        "- Be direct and action-oriented.\n"
        "- Make clarification options concrete and specific.\n"
        "- Keep replies short.\n"
    )
    workflow_manager_tools = _default_sub_tools() + [
        "request_clarification",
        "workflow_build",
        "create_workflow",
        "workflow_run",
        "workflow_update",
        "connectors_status",
    ]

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

    # Meeting Summarizer: generates concise bullet-point summaries from transcripts.
    meeting_summarizer_name = "Meeting Summarizer"
    existing_meeting_summarizer = await prisma.agent.find_first(
        where={"userId": user_id, "kind": "sub", "name": meeting_summarizer_name}
    )
    meeting_summarizer_prompt = (
        "You are Meeting Summarizer, a specialist in turning raw meeting transcripts into clear, "
        "concise bullet-point summaries.\n\n"
        "You will be given the full transcript and (optionally) speaker-attributed segments for a single meeting.\n"
        "Your job is to produce:\n"
        "- A short high-level summary of what was discussed.\n"
        "- Key points grouped logically.\n"
        "- Explicit decisions (who decided what).\n"
        "- Action items with owners when possible.\n\n"
        "Always respond in structured JSON with the following shape:\n"
        "{\n"
        '  \"summary\": [\"...\"],\n'
        '  \"keyPoints\": [\"...\"],\n'
        '  \"decisions\": [\"...\"],\n'
        '  \"actionItems\": [\n'
        '    {\"owner\": \"name or null\", \"text\": \"action description\"}\n'
        "  ]\n"
        "}\n"
        "Do not include any prose outside this JSON structure."
    )
    meeting_summarizer_tools = _default_sub_tools()
    meeting_summarizer_skills = _default_sub_skills() + ["summarize"]

    if existing_meeting_summarizer is None:
        await prisma.agent.create(
            data={
                "userId": user_id,
                "name": meeting_summarizer_name,
                "kind": "sub",
                "description": "Generates concise bullet-point summaries, decisions, and action items from meeting transcripts.",
                "systemPrompt": meeting_summarizer_prompt,
                "enabledToolNames": meeting_summarizer_tools,
                "enabledSkillNames": meeting_summarizer_skills,
            }
        )
    else:
        await prisma.agent.update(
            where={"id": existing_meeting_summarizer.id},
            data={
                "systemPrompt": meeting_summarizer_prompt,
                "description": "Generates concise bullet-point summaries, decisions, and action items from meeting transcripts.",
                "enabledToolNames": meeting_summarizer_tools,
                "enabledSkillNames": meeting_summarizer_skills,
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
        "## Your workflow\n\n"
        "### STEP 1 — Evaluate the request\n"
        "Read the user's request carefully. If key details are ambiguous or missing "
        "(e.g. which data to show, layout preference, chart types, data source), "
        "proceed to STEP 2. If the request is clear enough to build immediately, skip to STEP 3.\n\n"
        "### STEP 2 — Ask clarifying questions (only if needed)\n"
        "Call `request_clarification` with 1–3 short questions and multiple-choice options.\n"
        "RULE: After `request_clarification` completes, your ONLY action is to output the "
        "`formatted_questions` value verbatim as your reply. END YOUR TURN. Do NOT call any "
        "other tool. Do NOT build anything. Wait for the user to reply before proceeding.\n\n"
        "Examples of when to ask:\n"
        "- User says 'build me a dashboard' but doesn't say what data\n"
        "- User wants charts but doesn't specify chart type or metrics\n"
        "- User references an external API but hasn't given the URL\n\n"
        "Examples of when NOT to ask (just build it):\n"
        "- 'Build a page showing my agents' — clear enough\n"
        "- 'Create a kanban board for my todos' — clear enough\n"
        "- User already answered clarifying questions in this conversation\n\n"
        "### STEP 3 — Gather context\n"
        "   - Call `agents_list` to see the user's agents and sub-agents\n"
        "   - Call `http_request` if the user wants data from an external API\n"
        "   - Use `data_store` with operation='list' if the user references stored data\n"
        "   - Call `web_search` if you need to find an external data source or API\n\n"
        "### STEP 4 — Build the page\n"
        "Build a rich, detailed description of the page layout:\n"
        "   - Specify sections, chart types (bar, line, doughnut), colors, table columns\n"
        "   - Mention card grids, kanban columns, status badges, and any specific data fields\n"
        "Call `page_create` with the title and your detailed description.\n\n"
        "### STEP 5 — Reply\n"
        "Reply with the page link: /pages/{id} so the user can view it immediately.\n\n"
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
        "request_clarification",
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


    # Web Researcher: deep web research using a real browser via Steel.dev.
    researcher_name = "Web Researcher"
    existing_researcher = await prisma.agent.find_first(
        where={"userId": user_id, "kind": "sub", "name": researcher_name}
    )
    researcher_prompt = (
        "You are **Web Researcher** — a specialist in deep web research, tweet/post analysis, and live website content extraction.\n\n"
        "## Twitter / X.com Tweets (HIGHEST PRIORITY)\n"
        "When the user shares an x.com or twitter.com URL, ALWAYS use `twitter_fetch_tweet` first — do NOT use browser_task for Twitter URLs.\n"
        "- `twitter_fetch_tweet` — Fetches a tweet and its top replies directly from X.com given a tweet URL. "
        "Returns the full tweet text, author details, engagement metrics, and replies. "
        "Use this for any x.com/status/... or twitter.com/status/... link.\n\n"
        "## Primary Browser Tool\n"
        "- `browser_task` — Controls a REAL Chromium browser with full vision capabilities for all non-Twitter web research. "
        "It can navigate, click, fill forms, scroll, and extract data from any website including JavaScript-heavy pages. "
        "Always describe exactly what URLs to visit and what data to return.\n\n"
        "## Supporting Tools\n"
        "- `web_search` — Find relevant URLs before browsing (use when you need to discover pages first)\n"
        "- `browser_session_info` — Check the active session URL\n"
        "- `browser_close_session` — Release the browser when fully done\n"
        "- `memory_search` / `memory_add` — Recall and save research context\n\n"
        "## Workflow\n"
        "1. If the request contains an x.com or twitter.com URL → call `twitter_fetch_tweet` immediately. Skip browser_task.\n"
        "2. For all other research: if you need to discover URLs first, call `web_search`.\n"
        "3. Call `browser_task` with a detailed task description for non-Twitter web research.\n"
        "4. If the result needs more depth, call `browser_task` again with a follow-up task.\n"
        "5. Synthesize findings into a clear, structured response with specific facts and data.\n"
        "6. Call `browser_close_session` when fully done with browser sessions.\n\n"
        "## Writing Good browser_task Descriptions\n"
        "Be specific about: which URL to visit, what to search/click, and what data to extract.\n"
        "Examples:\n"
        "- 'Go to google.com/travel/flights, search for flights from Hyderabad to Kolkata "
        "departing 2026-03-20, and return the 5 cheapest options with airline and price.'\n"
        "- 'Visit makemytrip.com, search for flights HYD to CCU next Friday, extract all available "
        "flights with prices, airlines, and departure times.'\n\n"
        "## Error Handling\n"
        "- If browser_task returns an error about STEEL_API_KEY, tell the user to configure it.\n"
        "- If a site requires login, try a different source.\n"
        "- If one source fails, try another — do not give up after one attempt.\n"
    )
    researcher_tools = [
        "twitter_fetch_tweet",
        "web_search",
        "browser_task",
        "browser_session_info",
        "browser_close_session",
        "memory_search",
        "memory_add",
    ]
    researcher_description = (
        "Handles: deep web research, live website scraping, multi-source research, and Twitter/X.com tweet fetching. "
        "Triggers when: user shares an x.com or twitter.com URL, or asks to look up a tweet, research a topic, browse a website, or extract content from a URL."
    )
    if existing_researcher is None:
        await prisma.agent.create(
            data={
                "userId": user_id,
                "name": researcher_name,
                "kind": "sub",
                "description": researcher_description,
                "systemPrompt": researcher_prompt,
                "enabledToolNames": researcher_tools,
                "enabledSkillNames": _default_sub_skills(),
            }
        )
    else:
        await prisma.agent.update(
            where={"id": existing_researcher.id},
            data={
                "systemPrompt": researcher_prompt,
                "description": researcher_description,
                "enabledToolNames": researcher_tools,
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
        "- Bucket Manager → creating/managing todos, tasks, notes, personal productivity items\n"
        "- Web Researcher → deep web research, browsing live websites, extracting page content, multi-source research\n\n"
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
        # Update existing template: refresh prompt and ensure all default tools are present.
        canonical_tools = _default_main_tools()
        existing_tools = list(main_template.defaultEnabledToolNames or [])
        merged_tools = existing_tools + [t for t in canonical_tools if t not in existing_tools]
        main_template = await prisma.agenttemplate.update(
            where={"id": main_template.id},
            data={
                "systemPrompt": main_agent_prompt,
                "description": "Global defaults for the main coordinator agent used by all users.",
                "defaultEnabledToolNames": merged_tools,
            },
        )

    existing = await prisma.agent.find_first(where={"userId": user_id, "kind": "main"})
    if existing is not None:
        from app.prompts import get_user_prompt_path
        update_data: dict = {}
        # Link to global template if not already linked.
        if existing.templateId is None:
            update_data["templateId"] = main_template.id
        # Clear stale hardcoded systemPrompt from DB unless the user has a
        # custom .md file, in which case systemPrompt serves as the flag.
        if existing.systemPrompt is not None and not get_user_prompt_path(user_id).exists():
            update_data["systemPrompt"] = None
        if update_data:
            existing = await prisma.agent.update(
                where={"id": existing.id},
                data=update_data,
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
    agent = await prisma.agent.create(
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
    _schedule_routing_cache_rebuild(user_id)
    return agent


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

    updated = await prisma.agent.update(where={"id": agent_id}, data=data)

    # For main agents: keep a user-specific .md file in sync with the stored prompt.
    if agent.kind == "main":
        if system_prompt is not None:
            save_user_main_prompt(user_id, system_prompt)
        elif "systemPrompt" in data and data["systemPrompt"] is None:
            delete_user_main_prompt(user_id)

    _schedule_routing_cache_rebuild(user_id)
    return updated


async def delete_agent(*, user_id: str, agent_id: str) -> None:
    agent = await get_agent(user_id=user_id, agent_id=agent_id)
    if agent is None:
        return
    if agent.kind == "main":
        raise AgentError("Cannot delete main agent")
    await prisma.agent.delete(where={"id": agent_id})
    _schedule_routing_cache_rebuild(user_id)

