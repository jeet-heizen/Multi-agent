from __future__ import annotations

import json
import logging
from typing import Any, AsyncGenerator

from app.db.client import prisma
from app.tools.types import ToolContext

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _strip_fences(raw: str) -> str:
    raw = raw.strip()
    for fence in ("```json", "```"):
        if raw.startswith(fence):
            raw = raw[len(fence):]
    if raw.endswith("```"):
        raw = raw[:-3]
    return raw.strip()


def _fix_llm_json(raw: str) -> str:
    """Strip markdown fences, sanitize control chars, and remove trailing commas."""
    import re
    raw = _strip_fences(raw)
    raw = _sanitize_json_control_chars(raw)
    # Remove trailing commas before } or ] (LLMs often produce these)
    raw = re.sub(r",\s*([}\]])", r"\1", raw)
    return raw


def _sanitize_json_control_chars(raw: str) -> str:
    result: list[str] = []
    in_string = False
    escape_next = False
    _escape_map = {"\n": "\\n", "\r": "\\r", "\t": "\\t", "\b": "\\b", "\f": "\\f"}
    for ch in raw:
        if escape_next:
            result.append(ch)
            escape_next = False
        elif ch == "\\":
            result.append(ch)
            escape_next = True
        elif ch == '"':
            in_string = not in_string
            result.append(ch)
        elif in_string and ord(ch) < 0x20:
            result.append(_escape_map.get(ch, f"\\u{ord(ch):04x}"))
        else:
            result.append(ch)
    return "".join(result)


async def _llm_call(
    *,
    user_id: str,
    system_prompt: str,
    user_msg: str,
    reason: str = "social_build",
) -> str:
    from langchain_core.messages import HumanMessage, SystemMessage

    from app.llm.langgraph.model import build_chat_model, resolve_provider_model
    from app.llm.langgraph.usage_tracker import RunUsageTracker
    from app.services.usage_service import log_usage

    usage = RunUsageTracker()
    provider, model_name = resolve_provider_model(config=None)
    model = build_chat_model(
        streaming=False,
        callbacks=[usage.handler(provider=provider, model=model_name)],
    )
    response = await model.ainvoke(
        [SystemMessage(content=system_prompt), HumanMessage(content=user_msg)]
    )
    raw: str = response.content if hasattr(response, "content") else str(response)

    try:
        for totals in usage.grouped().values():
            await log_usage(
                user_id=user_id,
                provider=totals.provider,
                model=totals.model,
                input_tokens=totals.input_tokens,
                output_tokens=totals.output_tokens,
                conversation_id=None,
                agent_id=None,
                reason=reason,
            )
    except Exception:
        logger.exception("Failed to log token usage for social_build")

    return raw


# ---------------------------------------------------------------------------
# Full tool catalog — names + descriptions used verbatim in prompts
# ---------------------------------------------------------------------------

TOOL_CATALOG = """
=== WEB & RESEARCH ===
• serper_search(query[req], num_results[opt]=5, search_type[opt]="search") — Google search via Serper. Returns titles, URLs, snippets. Use for any web lookup or research.
• web_search(query[req]) — Basic web search fallback.
• firecrawl_scrape(url[req], formats[opt]=["markdown"], only_main_content[opt]=true) — Scrape a URL to clean markdown. Handles JS-rendered pages.
• firecrawl_crawl(url[req], max_pages[opt]=10) — Crawl a full website up to max_pages.

=== HTTP / API CALLS ===
• http_request(url[req], method[req]="GET", headers[opt]={}, body[opt]=null) — Make any HTTP request. ALWAYS prefer a dedicated tool first (gmail, gcal, etc.); use this only when no dedicated tool exists.

=== EMAIL ===
• gmail_send_email(to[req], subject[req], body[req], cc[opt], bcc[opt]) — Send email via connected Gmail account.
• gmail_list_emails(query[opt], max_results[opt]=10) — List emails from Gmail inbox.
• gmail_get_email(message_id[req]) — Get a specific Gmail message by ID.
• gmail_search_emails(query[req], max_results[opt]=10) — Search Gmail messages using Gmail search syntax.
• send_email_from_app(to[req], subject[req], body[req]) — Send email using the app's built-in sender (no Gmail OAuth needed).

=== GOOGLE CALENDAR ===
• gcal_create_event(title[req], start[req], end[req], description[opt], location[opt]) — Create a Google Calendar event.
• gcal_list_events(time_min[opt], time_max[opt], max_results[opt]=10) — List upcoming calendar events.
• gcal_get_event(event_id[req]) — Get a specific event.
• gcal_update_event(event_id[req], title[opt], start[opt], end[opt], description[opt]) — Update an existing event.
• gcal_delete_event(event_id[req]) — Delete an event.

=== MEMORY ===
• memory_add(content[req], tags[opt]=[]) — Store a persistent memory for the user.
• memory_search(query[req], limit[opt]=5) — Semantic search over stored memories.
• memory_delete(memory_id[req]) — Remove a memory.

=== NOTIFICATIONS (ALWAYS include at least one notification step) ===
• in_app_notification(title[req], body[req], link_url[opt]) — In-app notification visible in the Notifications page. ALWAYS available — use as default. link_url can point to a page or workflow.
• telegram_send_message(channel_id[req], text[req]) — Send a Telegram message. text supports Markdown. Use only when Telegram is configured.
• notification_send(channel[req], message[req], webhookUrl[opt]) — Send to Slack (channel="slack"), Discord (channel="discord"), or a custom webhook.
• send_email_from_app(to[req], subject[req], body[req]) — Email notification via app SMTP.

=== DATA & STORAGE ===
• data_store(operation[req], namespace[req], key[req], value[opt]) — Persistent key-value store. operation: "get"|"set"|"delete"|"list". Use "set" to persist between runs, "get" to retrieve.
• json_transform(data[req], expression[req]) — Transform JSON using jq-style expressions.
• file_read(path[req]) — Read a file from sandbox workspace.
• file_write(path[req], content[req]) — Write a file to sandbox workspace.
• pdf_extract(url_or_path[req]) — Extract text from a PDF.
• image_describe(url_or_path[req]) — Describe or extract data from an image using vision.

=== CODE & SHELL ===
• code_execute(code[req], language[req]="python") — Run Python/JS code in a sandbox. Use for complex data processing.
• shell_exec(command[req]) — Execute bash commands in a sandbox. Avoid if a dedicated tool can do the job.

=== CONTENT / HUB PAGES — USE FOR ANY DASHBOARD, WEBSITE, OR DISPLAY PAGE ===
• page_upsert(page_key[req], title[req], content_description[req]) — Create or update a persistent hub/dashboard page. Returns full URL (e.g. https://app.pags.ai/pages/abc123). Use a stable page_key so the same page is updated on every run (e.g. "earnings-weekly-hub"). content_description must include the actual data from prior steps (use {{nodeId.output}} refs). PREFERRED for any recurring output or dashboard. Returns: {page: {id, title, view_url (full URL)}, created, updated}.
• page_create(title[req], description[req]) — Create a one-off page/website. Returns full URL. Use when the page is created once (not updated on recurrence).
• page_edit(page_id[req], instruction[req]) — Edit an existing page. Returns full URL.
• note_create(title[req], content[req]) — Create a note.
• note_list() — List all notes.
• todo_create(title[req], priority[opt]="medium", due_date[opt]) — Create a todo item.
• todo_list() — List todos.

=== SCHEDULING ===
• cron_create(name[req], cron_expression[req], prompt[req], agent_id[opt]) — Create a scheduled recurring job.
• cron_list() — List all cron jobs.
• cron_delete(cron_id[req]) — Delete a cron job.

=== AGENTS & WORKFLOWS ===
• agents_create(name[req], kind[req], system_prompt[req], enabled_tool_names[opt]=[]) — Create a new sub-agent.
• agents_list() — List all agents.
• workflow_run(workflow_id[req], variables[opt]={}) — Run an existing workflow.
• workflow_list() — List all workflows.

=== TWITTER / X ===
• twitter_fetch_tweet(tweet_url[req], max_replies[opt]=20) — Fetch a tweet and its replies by URL.
• twitter_search(query[req], max_results[opt]=10) — Search tweets by keyword, hashtag.
• twitter_user_timeline(username[req], max_results[opt]=10) — Fetch recent tweets from a user.
• twitter_batch_lookup(tweet_ids[req], include_media[opt]=true) — Fetch up to 100 tweets by ID. Returns not_found for missing IDs.
• twitter_conversation_count(tweet_url[req], granularity[opt]=day) — Get total tweet/reply count for a conversation without fetching tweets. Pass tweet URL.

=== PLATFORM STATUS ===
• chat_channels_list() — List configured chat channels (Telegram, Discord, etc.).
• connectors_status() — Check if Google/Gmail/Calendar OAuth is connected.
"""

# Compact capabilities list for analyze + clarify prompts (no arg schemas needed there)
CAPABILITIES_SUMMARY = """
PLATFORM BUILT-IN CAPABILITIES (no external API setup required):
• Web/Research: serper_search, web_search, firecrawl_scrape, firecrawl_crawl
• Twitter/X: twitter_fetch_tweet, twitter_search, twitter_user_timeline, twitter_batch_lookup, twitter_conversation_count
• Gmail: gmail_list_emails, gmail_search_emails, gmail_get_email, gmail_send_email
• Google Calendar: gcal_list_events, gcal_create_event, gcal_update_event, gcal_delete_event
• Any HTTP REST API: http_request (GET/POST/PUT/DELETE with custom headers/body)
• Notifications: in_app_notification (always available), telegram_send_message (if Telegram configured), notification_send (Slack/Discord/webhook), send_email_from_app
• Storage: data_store (key-value, persists across runs), memory_add/search, file_read/write
• Code execution: code_execute (Python/JS sandbox), shell_exec (bash sandbox)
• Hub Pages/UI: page_upsert (persistent dashboard updated each run — PREFERRED), page_create
• Media: pdf_extract, image_describe
• Scheduling: cron_create (recurring independent jobs)
• Todos/Notes: todo_create, todo_list, note_create, note_list

WORKFLOW NODE TYPES:
• tool_call — execute a built-in tool directly (no AI reasoning — use whenever a tool can do the job)
• agent_call — call an AI agent (ONLY when reasoning/summarisation/decision-making is needed)
• condition — branch on a value or comparison result
• api_call — raw HTTP node (only when http_request tool is insufficient)
• start / end — every graph has exactly ONE start and ONE end
"""

# Flat list of tool names for agent enabledToolNames validation
AVAILABLE_TOOL_NAMES = [
    "serper_search", "web_search", "firecrawl_scrape", "firecrawl_crawl",
    "http_request",
    "gmail_send_email", "gmail_list_emails", "gmail_get_email", "gmail_search_emails",
    "send_email_from_app",
    "gcal_create_event", "gcal_list_events", "gcal_get_event", "gcal_update_event", "gcal_delete_event",
    "memory_add", "memory_search", "memory_delete",
    "telegram_send_message", "in_app_notification", "notification_send",
    "workflow_build", "workflow_run", "workflow_list", "workflow_update",
    "agents_create", "agents_list", "agents_update",
    "cron_create", "cron_list", "cron_delete",
    "shell_exec", "code_execute",
    "data_store", "json_transform", "file_read", "file_write",
    "pdf_extract", "image_describe",
    "page_upsert", "page_create", "page_edit", "note_create", "note_list",
    "todo_create", "todo_list",
    "chat_channels_list", "connectors_status",
    "twitter_fetch_tweet", "twitter_search", "twitter_user_timeline", "twitter_batch_lookup",
    "twitter_conversation_count",
]


async def _fetch_twitter_post(url: str) -> str | None:
    """Use the X API v2 to fetch tweet text for twitter.com / x.com URLs.
    Returns the tweet text, or None if unavailable / token not set."""
    import re
    import httpx
    from app.core.settings import settings

    token = getattr(settings, "X_BEARER_TOKEN", None)
    if not token:
        return None

    # Extract tweet ID from URL patterns:
    #   https://twitter.com/user/status/1234567890
    #   https://x.com/user/status/1234567890
    #   https://t.co/xxxx  (shortened — can't extract ID, skip)
    match = re.search(r"status/(\d+)", url)
    if not match:
        return None

    tweet_id = match.group(1)
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(
                f"https://api.twitter.com/2/tweets/{tweet_id}",
                params={
                    "tweet.fields": "text,created_at,author_id",
                    "expansions": "author_id",
                    "user.fields": "name,username",
                },
                headers={"Authorization": f"Bearer {token}"},
            )
        if resp.status_code != 200:
            logger.warning("X API returned %s for tweet %s", resp.status_code, tweet_id)
            return None
        data = resp.json()
        tweet_text: str = data.get("data", {}).get("text", "")
        # Attach author username if available
        users = data.get("includes", {}).get("users", [])
        if users:
            username = users[0].get("username", "")
            tweet_text = f"@{username}: {tweet_text}" if username else tweet_text
        return tweet_text or None
    except Exception:
        logger.exception("X API fetch failed for tweet %s", tweet_id)
        return None


async def _get_telegram_channels(user_id: str) -> list[dict[str, str]]:
    """Return list of {id, displayName} for the user's Telegram ChatChannels."""
    try:
        channels = await prisma.chatchannel.find_many(
            where={"userId": user_id, "kind": "telegram"}
        )
        return [{"id": c.id, "name": getattr(c, "displayName", None) or c.id} for c in channels]
    except Exception:
        return []


# ---------------------------------------------------------------------------
# Step 1: Analyze post URL
# ---------------------------------------------------------------------------

async def analyze_post(
    *,
    admin_user_id: str,
    url: str,
    manual_post_text: str | None = None,
) -> dict[str, Any]:
    """Scrape URL, analyze content, optionally do web research."""
    from app.tools.builtin.scraping_tools import (
        FirecrawlScrapeInput,
        FirecrawlScrapeTool,
        SerperSearchInput,
        SerperSearchTool,
    )

    ctx = ToolContext(user_id=admin_user_id, agent_id=None, conversation_id=None)

    # If admin pasted the post text directly, skip scraping entirely
    if manual_post_text and len(manual_post_text.strip()) > 20:
        post_content = manual_post_text.strip()
        title = ""
        scrape_warning = False
        scrape_warning_reason = None
        # Jump straight to LLM analysis
        user_msg = f"Post URL: {url}\n\nPost content (provided directly by user):\n\n{post_content[:4000]}"
        system_prompt = f"""You are a technical analyst for an AI automation platform. You will receive content of a social media post describing something someone built or wants to build with AI agents or automation.

{CAPABILITIES_SUMMARY}

Your job:
1. Identify what automation, agent, or workflow is being described (2-4 sentences).
2. List the external platforms/services/APIs mentioned or implied (e.g. Slack, Gmail, Notion, Stripe).
3. Determine if web research is needed — ONLY for platforms NOT covered by the built-in capabilities above.
4. If research is needed, generate 1-2 targeted search queries.
5. List 2-5 built-in tool names from PLATFORM BUILT-IN CAPABILITIES that would directly implement this.

Return ONLY valid JSON with no markdown fences:
{{
  "analysis": "<2-4 sentence summary of what should be built>",
  "detected_platforms": ["Platform1", "Platform2"],
  "needs_research": true|false,
  "research_queries": ["query 1"],
  "suggested_tools": ["tool_name_1", "tool_name_2"]
}}

Rules:
- needs_research: false if ALL detected platforms are covered by BUILT-IN CAPABILITIES (Gmail, Calendar, web search, HTTP APIs are all built-in). Only true for platforms like Notion, Stripe, GitHub, Airtable, Linear, etc.
- suggested_tools: exact tool names from the catalog above that would be used as tool_call nodes. Best-effort — empty array if unclear."""
        raw = await _llm_call(user_id=admin_user_id, system_prompt=system_prompt, user_msg=user_msg)
        try:
            parsed = json.loads(_fix_llm_json(raw))
        except (json.JSONDecodeError, ValueError):
            parsed = {"analysis": f"Building an automation from: {url}", "detected_platforms": [], "needs_research": False, "research_queries": []}

        analysis = parsed.get("analysis", "")
        detected_platforms = parsed.get("detected_platforms", [])
        needs_research = bool(parsed.get("needs_research", False))
        research_queries = parsed.get("research_queries", [])
        suggested_tools = parsed.get("suggested_tools", [])
        research_snippets: list[str] = []
        if needs_research and research_queries:
            from app.tools.builtin.scraping_tools import SerperSearchInput, SerperSearchTool
            for query in research_queries[:2]:
                try:
                    sr = await SerperSearchTool().run(ctx, SerperSearchInput(query=query, num_results=3, search_type="search"))
                    for item in sr.get("results", [])[:3]:
                        research_snippets.append(f"{item.get('title', '')} — {item.get('snippet', '')}")
                except Exception:
                    pass
        return {
            "analysis": analysis, "post_content": post_content, "title": title,
            "detected_platforms": detected_platforms, "needs_research": needs_research,
            "suggested_tools": suggested_tools,
            "research_snippets": research_snippets, "scrape_warning": False, "scrape_error": None,
        }

    # ---- X / Twitter: use the API instead of scraping ----
    _is_twitter = any(d in url for d in ("twitter.com", "x.com", "t.co"))
    if _is_twitter:
        tweet_text = await _fetch_twitter_post(url)
        if tweet_text:
            post_content = tweet_text
            title = ""
            scrape_warning = False
            scrape_warning_reason = None
            # Skip straight to LLM analysis
            sys_p = f"""You are a technical analyst for an AI automation platform. You will receive a tweet describing something someone built or wants to build with AI agents or automation.

{CAPABILITIES_SUMMARY}

Your job:
1. Identify what automation, agent, or workflow is being described (2-4 sentences).
2. List the external platforms/services/APIs mentioned or implied.
3. Determine if web research is needed — ONLY for platforms NOT in BUILT-IN CAPABILITIES.
4. If research is needed, generate 1-2 targeted search queries.
5. List 2-5 built-in tool names that would directly implement this.

Return ONLY valid JSON — no markdown fences:
{{
  "analysis": "<2-4 sentence summary>",
  "detected_platforms": ["Platform1"],
  "needs_research": true|false,
  "research_queries": ["query"],
  "suggested_tools": ["tool_name"]
}}

Rules:
- needs_research: false if ALL platforms are covered by BUILT-IN CAPABILITIES. Only true for Notion, Stripe, GitHub, Airtable, Linear, etc.
- suggested_tools: exact tool names from the catalog. Empty array if unclear."""
            u_msg = f"Tweet URL: {url}\n\nTweet content:\n\n{post_content}"
            raw = await _llm_call(user_id=admin_user_id, system_prompt=sys_p, user_msg=u_msg)
            try:
                parsed = json.loads(_fix_llm_json(raw))
            except Exception:
                parsed = {"analysis": f"Tweet from {url}", "detected_platforms": [], "needs_research": False, "research_queries": []}
            analysis = parsed.get("analysis", "")
            detected_platforms = parsed.get("detected_platforms", [])
            needs_research = bool(parsed.get("needs_research", False))
            research_queries = parsed.get("research_queries", [])
            suggested_tools = parsed.get("suggested_tools", [])
            research_snippets: list[str] = []
            if needs_research and research_queries:
                from app.tools.builtin.scraping_tools import SerperSearchInput, SerperSearchTool
                ctx2 = ToolContext(user_id=admin_user_id, agent_id=None, conversation_id=None)
                for query in research_queries[:2]:
                    try:
                        sr = await SerperSearchTool().run(ctx2, SerperSearchInput(query=query, num_results=3))
                        for item in sr.get("results", [])[:3]:
                            research_snippets.append(f"{item.get('title','')} — {item.get('snippet','')}")
                    except Exception:
                        pass
            return {
                "analysis": analysis, "post_content": post_content, "title": title,
                "detected_platforms": detected_platforms, "needs_research": needs_research,
                "suggested_tools": suggested_tools, "research_snippets": research_snippets,
                "scrape_warning": False, "scrape_error": None,
            }
        # X API unavailable — fall through to Firecrawl/Serper

    # Keywords that indicate the scraped page is not the actual post content
    _BAD_CONTENT_SIGNALS = [
        "rate limit", "too many requests", "sign in to", "log in to",
        "create an account", "javascript is disabled", "enable javascript",
        "access denied", "403 forbidden", "404 not found", "captcha",
        "please verify", "robot", "suspicious activity",
    ]

    def _is_bad_content(text: str) -> bool:
        lower = text.lower()
        return any(sig in lower for sig in _BAD_CONTENT_SIGNALS)

    # 1. Attempt Firecrawl scrape
    scrape_result = await FirecrawlScrapeTool().run(
        ctx, FirecrawlScrapeInput(url=url, formats=["markdown"], only_main_content=True)
    )

    post_content: str = str(scrape_result.get("markdown", ""))
    title: str = str(scrape_result.get("title", ""))
    scrape_error = scrape_result.get("error")
    scrape_warning = False
    scrape_warning_reason: str | None = None

    # Detect failed or blocked scrape
    scrape_failed = (
        bool(scrape_error)
        or not post_content
        or len(post_content) < 80
        or _is_bad_content(post_content)
    )

    if scrape_failed:
        scrape_warning = True
        scrape_warning_reason = (
            str(scrape_error) if scrape_error
            else "Scraping was blocked (login wall / rate limit). Using web search as fallback."
        )
        logger.warning("Firecrawl scrape failed for %s: %s", url, scrape_warning_reason)

        # 2. Fallback: use Serper to search for the URL and gather context
        try:
            search_result = await SerperSearchTool().run(
                ctx,
                SerperSearchInput(query=url, num_results=5, search_type="search"),
            )
            snippets = [
                f"{r.get('title', '')} — {r.get('snippet', '')}"
                for r in search_result.get("results", [])[:5]
            ]
            post_content = "\n\n".join(snippets) if snippets else f"URL: {url}"

            # Also try a direct title search if we have nothing good
            if not snippets:
                search_result2 = await SerperSearchTool().run(
                    ctx,
                    SerperSearchInput(query=f"site:{url.split('/')[2]} {url}", num_results=3, search_type="search"),
                )
                snippets2 = [
                    f"{r.get('title', '')} — {r.get('snippet', '')}"
                    for r in search_result2.get("results", [])[:3]
                ]
                post_content = "\n\n".join(snippets2) if snippets2 else f"URL: {url}"
        except Exception:
            logger.exception("Serper fallback also failed for %s", url)
            post_content = f"URL: {url}"

    # 2. LLM analysis pass
    system_prompt = f"""You are a technical analyst for an AI automation platform. You will receive scraped content of a social media post or web page describing something someone built or wants to build with AI agents or automation.

{CAPABILITIES_SUMMARY}

Your job:
1. Identify what automation, agent, or workflow is being described (2-4 sentences).
2. List the external platforms/services/APIs mentioned or implied (e.g. Slack, Gmail, Notion, Stripe).
3. Determine if web research is needed — ONLY for platforms NOT covered by the built-in capabilities above.
4. If research is needed, generate 1-2 targeted search queries.
5. List 2-5 built-in tool names that would directly implement this automation.

Return ONLY valid JSON with no markdown fences:
{{
  "analysis": "<2-4 sentence summary of what should be built>",
  "detected_platforms": ["Platform1", "Platform2"],
  "needs_research": true|false,
  "research_queries": ["query 1"],
  "suggested_tools": ["tool_name_1", "tool_name_2"]
}}

Rules:
- Be specific. If the post says "build a Slack bot that summarizes emails", say exactly that.
- detected_platforms: only list services/APIs the automation interacts with.
- needs_research: false if ALL detected platforms are covered by BUILT-IN CAPABILITIES (Gmail, Calendar, web search, any REST API via http_request are built-in). Only true for closed platforms like Notion, Stripe, GitHub, Airtable, Linear.
- suggested_tools: exact tool names from PLATFORM BUILT-IN CAPABILITIES that map to the automation steps. Empty array if unclear.
- research_queries: max 2, only if needs_research is true. Format: "<PlatformName> REST API docs".
- If the content is too short or unclear, still produce a best-effort analysis."""

    user_msg = f"Post title: {title}\n\nPost content:\n\n{post_content[:4000]}"

    raw = await _llm_call(
        user_id=admin_user_id,
        system_prompt=system_prompt,
        user_msg=user_msg,
        reason="social_build",
    )

    try:
        parsed = json.loads(_fix_llm_json(raw))
    except (json.JSONDecodeError, ValueError):
        parsed = {
            "analysis": f"Building an automation based on: {title or url}",
            "detected_platforms": [],
            "needs_research": False,
            "research_queries": [],
        }

    analysis: str = parsed.get("analysis", "")
    detected_platforms: list[str] = parsed.get("detected_platforms", [])
    needs_research: bool = bool(parsed.get("needs_research", False))
    research_queries: list[str] = parsed.get("research_queries", [])
    suggested_tools: list[str] = parsed.get("suggested_tools", [])

    # 3. Optional web research (only for non-built-in platforms)
    research_snippets: list[str] = []
    if needs_research and research_queries:
        for query in research_queries[:2]:
            try:
                search_result = await SerperSearchTool().run(
                    ctx,
                    SerperSearchInput(query=query, num_results=3, search_type="search"),
                )
                for item in search_result.get("results", [])[:3]:
                    snippet = f"{item.get('title', '')} — {item.get('snippet', '')}"
                    research_snippets.append(snippet)
            except Exception:
                logger.exception("Serper search failed for query: %s", query)

    return {
        "analysis": analysis,
        "post_content": post_content,
        "title": title,
        "detected_platforms": detected_platforms,
        "needs_research": needs_research,
        "suggested_tools": suggested_tools,
        "research_snippets": research_snippets,
        "scrape_warning": scrape_warning,
        "scrape_error": scrape_warning_reason or (str(scrape_error) if scrape_error else None),
    }


# ---------------------------------------------------------------------------
# Step 2: Generate clarifying questions
# ---------------------------------------------------------------------------

async def generate_questions(
    *,
    admin_user_id: str,
    analysis: str,
    post_content: str,
    research_snippets: list[str] | None = None,
) -> list[dict[str, Any]]:
    """LLM generates 3-5 targeted questions specific to what is being built."""
    snippets_text = "\n".join(research_snippets or []) or "None"

    system_prompt = f"""You are helping configure an automation build. Ask ONLY questions whose answers will directly change WHAT the workflow does or WHEN/WHERE it delivers results.

{CAPABILITIES_SUMMARY}

WHAT TO ASK vs NOT ASK:
• ASK about: specific data filters (which emails? which label? which keyword? date range?), output format/content (summarize vs full text? which fields?), schedule/trigger (when? how often?), destination (which notification channel? which page title? which recipient?).
• DO NOT ASK about: which API/tool to use, how to authenticate, whether they have API keys, how to connect services — the platform's built-in tools handle ALL of that automatically.
• DO NOT ASK about anything already clearly stated in the post or analysis.

Return ONLY valid JSON with no markdown fences:
{{"questions": [{{"text": "question text", "options": ["Option A", "Option B", "Other"]}}]}}

Rules:
1. Each question must be specific to THIS automation — not a generic template question.
   GOOD: "Which emails should be summarized?" with ["All unread", "From a specific sender", "With a specific label", "Other"]
   BAD: "How will you access Gmail?" — built-in gmail_* tools handle this automatically
   BAD: "What platform do you want to use?" — already determined from the post
2. 3 questions maximum. Ask fewer (even 1-2) if the automation is already well-defined.
3. Cover at most: data filter/input scope, output/notification preference, trigger schedule — ONLY when genuinely unclear.
4. Options must be short (max 6 words), concrete, and specific to this use case.
5. Last option of every question MUST be "Other".
6. If something is already clear from the post, DO NOT ask about it."""

    user_msg = f"What is being built:\n{analysis}\n\nOriginal post:\n{post_content[:2000]}\n\nResearch:\n{snippets_text}"

    raw = await _llm_call(
        user_id=admin_user_id,
        system_prompt=system_prompt,
        user_msg=user_msg,
        reason="social_build",
    )

    try:
        parsed = json.loads(_fix_llm_json(raw))
        questions_raw = parsed.get("questions", [])
        result = []
        for q in questions_raw:
            if isinstance(q, dict) and "text" in q and "options" in q and isinstance(q["options"], list):
                opts = [o for o in q["options"] if o != "Other"]
                opts.append("Other")
                result.append({"text": q["text"], "options": opts})
        return result if result else _fallback_questions()
    except (json.JSONDecodeError, KeyError, ValueError):
        return _fallback_questions()


def _fallback_questions() -> list[dict[str, Any]]:
    return [
        {
            "text": "When should this run?",
            "options": ["Manually (on demand)", "Every morning", "Every hour", "Other"],
        },
        {
            "text": "Where should results be sent?",
            "options": ["In-app notification", "Email", "Other"],
        },
    ]


# ---------------------------------------------------------------------------
# Step 3: Generate build plan
# ---------------------------------------------------------------------------

async def generate_plan(
    *,
    admin_user_id: str,
    analysis: str,
    post_content: str,
    questions: list[dict[str, Any]],
    answers: list[str],
    research_snippets: list[str] | None = None,
    target_user_id: str | None = None,
) -> dict[str, Any]:
    """LLM generates plan_markdown + plan_json (BuildPlanJSON)."""

    q_and_a = "\n".join(
        f"Q: {q['text']}\nA: {answers[i] if i < len(answers) else 'Other'}"
        for i, q in enumerate(questions)
    )

    uid = target_user_id or admin_user_id
    telegram_channels = await _get_telegram_channels(uid)
    if telegram_channels:
        notification_guidance = (
            f'Telegram is configured. Use telegram_send_message with channel_id="{telegram_channels[0]["id"]}" '
            f"for messaging notifications. Otherwise use in_app_notification."
        )
    else:
        notification_guidance = (
            "Telegram is NOT configured. Use in_app_notification for any notification step."
        )

    # Look up main agent
    main_agent_info = ""
    try:
        main_agent = await prisma.agent.find_first(where={"userId": uid, "kind": "main"})
        if main_agent:
            main_agent_info = (
                f'The user has an existing main agent named "{main_agent.name}" (id: "{main_agent.id}"). '
                f'Prefer referencing it for agent_call nodes instead of creating a new agent, '
                f'unless the task specifically needs a new dedicated sub-agent.'
            )
    except Exception:
        pass

    # Web research: search for APIs/services mentioned in analysis
    web_research: list[str] = list(research_snippets or [])
    try:
        from app.tools.builtin.scraping_tools import SerperSearchInput, SerperSearchTool
        ctx = ToolContext(user_id=admin_user_id, agent_id=None, conversation_id=None)

        # Extract platform names from analysis for targeted API searches
        research_prompt_sys = """Extract up to 3 external service/API names from the text that would need API integration.
Return ONLY a JSON array of short search queries like:
["ServiceName API integration guide", "ServiceName webhook docs"]
Return [] if nothing needs research."""
        research_raw = await _llm_call(
            user_id=admin_user_id,
            system_prompt=research_prompt_sys,
            user_msg=f"Analysis: {analysis}\nQ&A: {q_and_a}",
            reason="social_build",
        )
        try:
            research_queries = json.loads(_fix_llm_json(research_raw))
            if isinstance(research_queries, list):
                for query in research_queries[:3]:
                    try:
                        sr = await SerperSearchTool().run(ctx, SerperSearchInput(query=str(query), num_results=3, search_type="search"))
                        for item in sr.get("results", [])[:3]:
                            web_research.append(f"{item.get('title', '')} — {item.get('snippet', '')}")
                    except Exception:
                        pass
        except Exception:
            pass
    except Exception:
        pass

    web_research_text = "\n".join(web_research[:15]) if web_research else "None"

    system_prompt = f"""You are a workflow planner for an AI automation platform. Your goal: the MOST MINIMAL working workflow — fewest nodes, agents, and tools needed to fully deliver the result.

{main_agent_info}

NOTIFICATION: {notification_guidance}

TOOL CATALOG (tool_call nodes — [req]=required, [opt]=optional):
{TOOL_CATALOG}

WEB RESEARCH RESULTS (use these to fill in REAL API endpoints and parameter names — never use placeholder URLs):
{web_research_text}

OUTPUT: Return ONLY valid JSON — no markdown fences:
{{
  "plan_markdown": "<2-4 paragraph explanation: what it builds, which exact tools and why, trigger, output destination>",
  "plan_json": {{
    "summary": "<one sentence>",
    "workflow_name": "<short descriptive name, 3-5 words>",
    "trigger_type": "manual" | "cron",
    "cron_expression": "<cron string or null>",
    "workflow_description": "<step-by-step spec. Each step on its own line:

Step N: [node_type] exact_tool_or_agent_name — what it does — key args: {{arg: concrete_value}} — extracts: what specific data to pull from this output — passes to: step N+1

EXTRACTION RULES — critical for correct node wiring:
- When a step's output is a JSON object, the NEXT step's prompt or args must explicitly say what to extract.
  e.g. if step 1 returns {{results: [{{url, title, snippet}}]}}, step 2 prompt says: 'From this search data: {{{{tool_call-1001.output}}}} — extract the top 3 results and summarise'
- When passing data between nodes use {{{{nodeId.output}}}} syntax.
- Assign node IDs sequentially: tool_call-1001, tool_call-1002, agent_call-1003, etc.
- For api_call / http_request nodes: use the REAL endpoint URL from WEB RESEARCH RESULTS above. Never write 'https://api.example.com' or any placeholder.

EXAMPLE (earnings tracker):
Step 1: [tool_call] serper_search (id: tool_call-1001) — search for this week's AI/tech earnings — key args: {{query: 'AI tech companies earnings calendar this week site:nasdaq.com OR site:earnings.com', num_results: 5}} — extracts: list of company names + dates — passes to: step 2
Step 2: [agent_call] main_agent (id: agent_call-1002) — summarise earnings in plain English — prompt: 'From this search data: {{{{tool_call-1001.output}}}}\\nList each company, its earnings date, and expected EPS. Plain English, no JSON.' — extracts: formatted summary text — passes to: steps 3 and 4
Step 3: [tool_call] page_upsert (id: tool_call-1003) — update weekly hub page — key args: {{page_key: 'earnings-weekly-hub', title: 'Weekly AI Earnings', content_description: 'Weekly earnings summary: {{{{agent_call-1002.output}}}}'}} — extracts: view_url — passes to: step 4
Step 4: [tool_call] in_app_notification (id: tool_call-1004) — notify user — key args: {{title: 'Earnings report ready', body: '{{{{agent_call-1002.output}}}}', link_url: '{{{{tool_call-1003.output}}}}'}} — extracts: done

RULES for workflow_description:
1. Use exact tool names from TOOL CATALOG.
2. [tool_call] for direct tool execution; [agent_call] ONLY when AI reasoning/summarisation/extraction is needed.
3. For any step using http_request or api_call: write the EXACT endpoint URL from WEB RESEARCH RESULTS.
4. Every agent prompt must describe exactly what to extract from prior node output — never say 'use previous output' vaguely.
5. Notification body must be a human-readable string — never raw JSON. Agent prompts must produce plain text.
6. Always end with in_app_notification as the final step.
7. Minimum steps — do not add nodes unless each one is strictly necessary.>"
  }}
}}

PLANNING RULES:
1. MINIMAL — fewest nodes that fully deliver the result.
2. tool_call over agent_call — only use agent_call when AI reasoning is genuinely needed.
3. Prefer existing main agent over creating new sub-agents.
4. Only use data_store if a later step genuinely reads back that data.
5. Q&A answers MUST determine: trigger schedule, data filter scope, and output destination.
6. If an external API is needed: use the REAL endpoint from web research above via http_request. If no research result — use serper_search to look it up as step 1.
7. Use ONLY tools from the catalog.
8. PAGE/WEBSITE OUTPUT: Whenever the result needs to be displayed as a dashboard, website, table, chart, or visual page — use page_upsert (recurring) or page_create (one-off). Pass the returned view_url to the notification step's link_url so the user can click through.
9. FINDING EMAIL ADDRESSES: When you need to find someone's email address — use serper_search with query "<name> <company> email contact" before any email step. Never hardcode an email address unless it was explicitly provided.
10. EMAIL BODY: Whenever sending email (gmail_send_email or send_email_from_app), the body arg must be a complete, well-formatted message — not a one-liner. Use the output from an agent_call step to generate a proper email body if needed.
11. FREE VS PAID APIs: Prefer free / no-auth-required APIs (e.g. public RSS feeds, open data endpoints, free tiers). Only use a paid API when no free alternative exists. If a paid API key is required, add a start-node variable for it (e.g. {{"api_key": ""}}) and note in plan_markdown that the user must supply it."""

    user_msg = f"""What to build:
{analysis}

User answers to clarifying questions:
{q_and_a}

Web research (API docs, service info):
{web_research_text}

Original post (truncated):
{post_content[:1000]}"""

    raw = await _llm_call(
        user_id=admin_user_id,
        system_prompt=system_prompt,
        user_msg=user_msg,
        reason="social_build",
    )

    try:
        parsed = json.loads(_fix_llm_json(raw))
        plan_json = parsed.get("plan_json", {})
        if not isinstance(plan_json, dict) or "workflow_description" not in plan_json:
            raise ValueError("plan_json missing workflow_description")
        plan_markdown: str = parsed.get("plan_markdown", "")
    except (json.JSONDecodeError, ValueError) as exc:
        logger.exception("Failed to parse plan JSON: %s", exc)
        raise ValueError(f"LLM returned invalid plan: {exc}") from exc

    # --- Auto-review + refine loop (max 2 passes) ---
    for pass_num in range(1, 3):
        review = await _review_plan(
            admin_user_id=admin_user_id,
            post_content=post_content,
            analysis=analysis,
            plan_markdown=plan_markdown,
            plan_json=plan_json,
        )
        if review["approved"]:
            logger.info("Plan reviewer approved on pass %d", pass_num)
            break
        logger.info(
            "Plan reviewer rejected (pass %d), issues: %s — refining...",
            pass_num, review["issues"],
        )
        feedback = review["feedback"] or "; ".join(review["issues"])
        try:
            refined = await refine_plan(
                admin_user_id=admin_user_id,
                plan_markdown=plan_markdown,
                plan_json=plan_json,
                feedback=feedback,
                target_user_id=target_user_id,
            )
            plan_markdown = refined["plan_markdown"]
            plan_json = refined["plan_json"]
        except Exception:
            logger.warning("Auto-refine failed on pass %d — keeping current plan", pass_num, exc_info=True)
            break

    return {"plan_markdown": plan_markdown, "plan_json": plan_json}


# ---------------------------------------------------------------------------
# Internal: Plan reviewer
# ---------------------------------------------------------------------------

async def _review_plan(
    *,
    admin_user_id: str,
    post_content: str,
    analysis: str,
    plan_markdown: str,
    plan_json: dict[str, Any],
) -> dict[str, Any]:
    """LLM reviews the plan against the original request.
    Returns {"approved": bool, "feedback": str | None, "issues": list[str]}
    """
    system_prompt = f"""You are a strict plan reviewer for an AI automation platform. Your job is to check whether a proposed workflow plan FULLY and CORRECTLY delivers what was originally asked.

{CAPABILITIES_SUMMARY}

TOOL CATALOG:
{TOOL_CATALOG}

Review criteria — check ALL of the following:
1. DELIVERY: Does the workflow actually produce the output the post/request asked for? (e.g. if someone asked for a weekly earnings digest email, does the plan send an email or notification with that digest?)
2. CORRECT TOOLS: Are the right tools being used? (e.g. if Gmail is needed, use gmail_* tools not http_request; if web search is needed, use serper_search; if a dashboard is needed, use page_upsert)
3. DATA FLOW: Is each node's output actually passed to the next node that needs it? Are there any broken chains where a node uses a placeholder like {{{{nodeId.output}}}} but that node doesn't exist in the plan?
4. COMPLETENESS: Are there any missing steps? (e.g. data is fetched but never displayed/notified; a filter is described in the Q&A but not implemented in any node)
5. TOOL ARGS: Are the tool args concrete and correct? (e.g. serper_search needs `query`, page_upsert needs `page_key`+`title`+`content_description`, in_app_notification needs `title`+`body`)
6. NOTIFICATION: Does the plan end with a notification step so the user actually sees the result?

Return ONLY valid JSON — no markdown fences:
{{
  "approved": true|false,
  "issues": ["issue 1", "issue 2"],
  "feedback": "<if not approved: a specific, actionable instruction for the planner describing exactly what to fix. Be precise — name the specific step numbers, tool names, and missing args. If approved: null>"
}}

Rules:
- If the plan is good (all criteria pass), set approved=true, issues=[], feedback=null.
- Only reject (approved=false) if there is a real functional problem — not style preferences.
- feedback must be a single, direct instruction string that can be fed directly to the planner to fix the plan. Be specific: "Step 2 should use gmail_search_emails with query='label:unread' instead of http_request. Step 4 is missing — add in_app_notification with body={{{{agent_call-1003.output}}}}."
- Do not suggest adding more nodes just because more could be done — minimal is correct."""

    user_msg = f"""ORIGINAL POST / REQUEST:
{post_content[:2000]}

ANALYSIS (what should be built):
{analysis}

PROPOSED PLAN (markdown):
{plan_markdown}

PROPOSED PLAN (JSON):
{json.dumps(plan_json, indent=2)}"""

    raw = await _llm_call(
        user_id=admin_user_id,
        system_prompt=system_prompt,
        user_msg=user_msg,
        reason="social_build",
    )

    try:
        result = json.loads(_fix_llm_json(raw))
        return {
            "approved": bool(result.get("approved", True)),
            "issues": result.get("issues", []),
            "feedback": result.get("feedback") or None,
        }
    except Exception:
        logger.warning("Plan reviewer returned invalid JSON — treating as approved")
        return {"approved": True, "issues": [], "feedback": None}


# ---------------------------------------------------------------------------
# Step 4: Refine plan
# ---------------------------------------------------------------------------

async def refine_plan(
    *,
    admin_user_id: str,
    plan_markdown: str,
    plan_json: dict[str, Any],
    feedback: str,
    target_user_id: str | None = None,
) -> dict[str, Any]:
    """LLM revises plan based on admin feedback."""
    uid = target_user_id or admin_user_id
    telegram_channels = await _get_telegram_channels(uid)
    telegram_context = (
        "TELEGRAM CONFIGURED: " + ", ".join(f'channel_id="{c["id"]}" ({c["name"]})' for c in telegram_channels)
        if telegram_channels else "Telegram: not configured."
    )

    refine_main_agent_ctx = ""
    try:
        main_agent = await prisma.agent.find_first(where={"userId": uid, "kind": "main"})
        if main_agent:
            refine_main_agent_ctx = (
                f'EXISTING MAIN AGENT: "{main_agent.name}" id="{main_agent.id}". '
                f'Prefer using it in agent_call nodes over creating new agents.'
            )
    except Exception:
        pass

    system_prompt = f"""You are revising an existing workflow build plan based on admin feedback. Only change what the feedback asks for.

{telegram_context}
{refine_main_agent_ctx}

{CAPABILITIES_SUMMARY}

TOOL CATALOG (exact arg names — [req]=required):
{TOOL_CATALOG}

RULES:
1. Only change what the feedback specifically requests — leave everything else intact.
2. Keep workflow_description in the structured step-by-step format: "Step N: [node_type] tool_name — what — key args: {{...}} — output: what → step N+1".
3. Use exact tool names from the catalog. Prefer tool_call over agent_call unless reasoning is needed.
4. Agent prompts and notification bodies must be plain English — never raw JSON.
5. Maintain minimal node count — do not add nodes unless the feedback requires them.

Return ONLY valid JSON with no markdown fences:
{{
  "plan_markdown": "<updated markdown>",
  "plan_json": {{
    "summary": "<one sentence>",
    "workflow_name": "<name>",
    "trigger_type": "manual" | "cron",
    "cron_expression": "<cron or null>",
    "workflow_description": "<updated detailed description>"
  }}
}}"""

    user_msg = f"""Current plan (markdown):
{plan_markdown}

Current plan (JSON):
{json.dumps(plan_json, indent=2)}

Admin feedback: {feedback}"""

    raw = await _llm_call(
        user_id=admin_user_id,
        system_prompt=system_prompt,
        user_msg=user_msg,
        reason="social_build",
    )

    try:
        parsed = json.loads(_fix_llm_json(raw))
        new_plan_json = parsed.get("plan_json", plan_json)
        return {
            "plan_markdown": parsed.get("plan_markdown", plan_markdown),
            "plan_json": new_plan_json,
        }
    except (json.JSONDecodeError, ValueError) as exc:
        logger.exception("Failed to parse refined plan JSON: %s", exc)
        raise ValueError(f"LLM returned invalid refined plan: {exc}") from exc


# ---------------------------------------------------------------------------
# Step 5: Execute plan (SSE streaming)
# ---------------------------------------------------------------------------

def _repair_graph(graph: dict[str, Any]) -> dict[str, Any]:
    """If the LLM produced multiple disconnected start nodes, keep only the first
    and redirect its orphan edges so the graph stays connected."""
    nodes: list[dict] = graph.get("nodes", [])
    edges: list[dict] = graph.get("edges", [])

    start_nodes = [n for n in nodes if n.get("type") == "start"]
    if len(start_nodes) <= 1:
        return graph

    # Keep the first start node; remove the rest
    keeper = start_nodes[0]
    remove_ids = {n["id"] for n in start_nodes[1:]}

    # Find what the extra start nodes connected to
    rerouted_targets: list[str] = []
    kept_edges: list[dict] = []
    for e in edges:
        if e.get("source") in remove_ids:
            rerouted_targets.append(e["target"])
        elif e.get("target") in remove_ids:
            pass  # drop incoming edges to removed starts
        else:
            kept_edges.append(e)

    # Add edges from keeper to the rerouted targets (avoid duplicates)
    existing_targets = {e["target"] for e in kept_edges if e.get("source") == keeper["id"]}
    for tgt in rerouted_targets:
        if tgt not in existing_targets and tgt not in remove_ids:
            kept_edges.append({"id": f"e-{keeper['id']}-{tgt}", "source": keeper["id"], "target": tgt})
            existing_targets.add(tgt)

    kept_nodes = [n for n in nodes if n["id"] not in remove_ids]
    return {**graph, "nodes": kept_nodes, "edges": kept_edges}


async def execute_plan(
    *,
    admin_user_id: str,
    target_user_id: str,
    plan_json: dict[str, Any],
) -> AsyncGenerator[dict[str, Any], None]:
    """Create workflow directly: create_workflow + ai_edit_workflow. Yields SSE event dicts."""
    from app.services.workflow_service import WorkflowError, ai_edit_workflow, create_workflow

    workflow_name = plan_json.get("workflow_name", "Generated Workflow")
    workflow_description = plan_json.get("workflow_description", "")
    trigger_type = plan_json.get("trigger_type", "manual")
    cron_expression = plan_json.get("cron_expression") or None

    if not workflow_description:
        yield {"type": "error", "message": "Plan is missing workflow_description."}
        return

    yield {"type": "workflow_start", "name": workflow_name}
    yield {"type": "progress", "message": f'Creating workflow record "{workflow_name}"...'}

    try:
        # Step 1: create empty workflow record
        wf = await create_workflow(
            user_id=target_user_id,
            name=workflow_name,
            graph={"nodes": [], "edges": []},
            trigger_type=trigger_type,
            cron_expression=cron_expression,
        )
        wf_id: str = wf.id
        yield {"type": "progress", "message": "Running AI to build workflow nodes and edges..."}

        # Step 2: build the instruction — append single-graph constraint to prevent dual starts
        instruction = (
            f"{workflow_description}\n\n"
            "GRAPH CONSTRAINT: The graph MUST have EXACTLY ONE start node. "
            "All steps must be connected in a single graph flowing from that one start node. "
            "Do NOT produce multiple disconnected subgraphs."
        )

        try:
            await ai_edit_workflow(
                user_id=target_user_id,
                workflow_id=wf_id,
                instruction=instruction,
            )
            yield {"type": "progress", "message": "AI nodes generated. Validating graph structure..."}

            # Step 3: repair graph if multiple start nodes slipped through
            updated_wf = await prisma.workflow.find_unique(where={"id": wf_id})
            if updated_wf and updated_wf.graph:
                raw_graph = updated_wf.graph
                if isinstance(raw_graph, str):
                    try:
                        raw_graph = json.loads(raw_graph)
                    except Exception:
                        raw_graph = None
                if isinstance(raw_graph, dict):
                    fixed = _repair_graph(raw_graph)
                    start_count = sum(1 for n in fixed.get("nodes", []) if n.get("type") == "start")
                    if start_count != sum(1 for n in raw_graph.get("nodes", []) if n.get("type") == "start"):
                        await prisma.workflow.update(
                            where={"id": wf_id},
                            data={"graph": json.dumps(fixed)},
                        )
                        yield {"type": "progress", "message": "Graph repaired: merged multiple start nodes into one."}

            yield {"type": "progress", "message": "Workflow built successfully."}
        except Exception as ai_exc:
            logger.warning("ai_edit_workflow failed (non-fatal): %s", ai_exc)
            yield {"type": "progress", "message": f"Warning: AI node generation had an issue — workflow skeleton saved. ({ai_exc})"}

        workflow_url = f"/workflows?id={wf_id}"
        yield {
            "type": "workflow_done",
            "name": workflow_name,
            "workflowId": wf_id,
            "workflowUrl": workflow_url,
        }
        yield {
            "type": "build_complete",
            "createdAgentIds": [],
            "createdWorkflowId": wf_id,
            "workflowUrl": workflow_url,
        }
    except WorkflowError as exc:
        yield {"type": "error", "message": f"Failed to create workflow: {exc}"}
    except Exception as exc:
        logger.exception("Failed to build workflow '%s'", workflow_name)
        yield {"type": "error", "message": f"Failed to build workflow: {exc}"}
