"""Smart Workflow Builder — LangChain/OpenAI-powered directed pipeline.

Uses the same LLM infrastructure as the rest of the platform (build_chat_model).
No Anthropic key required — works with any configured provider.

Flow per session:
  UNDERSTAND → (CLARIFY if genuinely ambiguous) → RESEARCH (web search)
  → PLAN → BUILD+TEST each node (fix if failed) → ASSEMBLE graph → SAVE
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from dataclasses import dataclass, field
from typing import Any, AsyncIterator

from app.core.paths import find_capabilities_file

logger = logging.getLogger(__name__)

# Capabilities file for checking available integrations
CAPABILITIES_FILE = find_capabilities_file()

# ---------------------------------------------------------------------------
# In-memory session store
# ---------------------------------------------------------------------------


@dataclass
class _BuilderSession:
    session_id: str
    user_id: str
    event_queue: asyncio.Queue[dict[str, Any] | None]
    answer_queue: asyncio.Queue[dict[str, str]]
    task: asyncio.Task[None] | None = field(default=None)


_sessions: dict[str, _BuilderSession] = {}


def get_session(session_id: str) -> _BuilderSession | None:
    return _sessions.get(session_id)


def remove_session(session_id: str) -> None:
    _sessions.pop(session_id, None)

def load_capabilities_markdown() -> str:
    try:
        return CAPABILITIES_FILE.read_text(encoding="utf-8")
    except FileNotFoundError:
        return "No system capabilities documentation available."

# ---------------------------------------------------------------------------
# LLM helper
# ---------------------------------------------------------------------------


async def _llm_json(
    system: str,
    user: str,
    *,
    user_id: str | None = None,
    reason: str = "workflow",
) -> dict[str, Any]:
    """Call the configured LLM and parse the response as JSON.
    Retries once if JSON parsing fails. Returns {} on total failure.
    """
    from app.llm.langgraph.model import build_chat_model, resolve_provider_model
    from app.llm.langgraph.usage_tracker import RunUsageTracker
    from app.services.usage_service import log_usage
    from langchain_core.messages import HumanMessage, SystemMessage

    tracker = RunUsageTracker()
    provider, model_name = resolve_provider_model(config=None)
    model = build_chat_model(
        streaming=False,
        callbacks=[tracker.handler(provider=provider, model=model_name)],
        # Enable extended thinking so the builder reasons carefully about the plan
        # (optimal node breakdown, tool choices) before emitting JSON.
        reasoning_effort="medium",
    )

    def _strip_fences(raw: str) -> str:
        raw = raw.strip()
        for fence in ("```json", "```"):
            if raw.startswith(fence):
                raw = raw[len(fence) :]
        if raw.endswith("```"):
            raw = raw[:-3]
        return raw.strip()

    raw = ""
    for attempt in range(2):
        try:
            correction = (
                ""
                if attempt == 0
                else "\n\nIMPORTANT: Return ONLY valid JSON — no markdown, no explanation."
            )
            resp = await model.ainvoke(
                [SystemMessage(content=system + correction), HumanMessage(content=user)]
            )
            raw = resp.content if hasattr(resp, "content") else str(resp)  # type: ignore[union-attr]
            parsed = json.loads(_strip_fences(str(raw)))
            break
        except (json.JSONDecodeError, ValueError):
            if attempt == 1:
                logger.warning("Builder LLM returned invalid JSON after 2 attempts: %s", raw[:200])
                parsed = {}

    if user_id:
        try:
            for totals in tracker.grouped().values():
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
            pass

    return parsed  # type: ignore[possibly-undefined]


# ---------------------------------------------------------------------------
# Phase helpers
# ---------------------------------------------------------------------------

async def _analyze_request(
    raw_prompt: str,
    capabilities: dict[str, Any],
    user_id: str,
    user_email: str = "",
    user_timezone: str = "UTC",
) -> dict[str, Any]:
    """Phase 1: Analyse the request and decide if clarification is needed.

    Returns:
      {
        "needs_clarification": bool,
        "questions": [{"id": "q1", "text": "...", "options": ["A: ...", "B: ..."]}],
        "inferred_intent": "one-line summary of what the workflow will do",
        "search_terms": ["term1", "term2"],   // external APIs/services to research
        "complexity": "simple|medium|complex"
      }
    """
    agents_names = [a.get("name") for a in capabilities.get("agents", [])]
    tools_names = [t.get("name") for t in capabilities.get("tools", [])][:40]

    system = """You are an expert workflow automation analyst.
Given a user's workflow request and their platform capabilities, analyse it and return JSON.

Return ONLY valid JSON (no markdown):
{
  "needs_clarification": <true if ANY important detail is missing or ambiguous — e.g. trigger type, frequency, which service/tool to use, input sources, output destination, specific values like emails/URLs/thresholds — set true>,
  "questions": [
    {
      "id": "q1",
      "text": "question text",
      "options": ["A: concrete option", "B: concrete option", "C: Other"]
    }
  ],
  "inferred_intent": "one-line description of what this workflow will do",
  "search_terms": ["search query 1", "search query 2"],
  "complexity": "simple | medium | complex"
}

Rules:
- Default to asking clarification questions. A well-built workflow needs precise details. Ask about:
  * Trigger type (manual vs scheduled) and frequency if not specified
  * Which specific tool/service to use when multiple options exist
  * Input parameters, thresholds, or filters the user didn't specify
  * Where to send output (email, notification, Slack, etc.) if not stated
  * Any missing concrete values (recipient emails, search queries, URLs, etc.)
- NEVER ask for the user's email or timezone — these are already known.
- Ask 1-3 questions, each with 2-4 options, last option always "C/D: Other".
- Only skip clarification (needs_clarification=false) if the request is FULLY specified with no ambiguity at all.
- search_terms: list 1-3 web search queries to find API docs / integration details for external services mentioned. Empty list if no external services.
- Keep inferred_intent under 15 words."""

    user_ctx = ""
    if user_email:
        user_ctx += f"\nUser email: {user_email}"
    if user_timezone and user_timezone != "UTC":
        user_ctx += f"\nUser timezone: {user_timezone}"

    user = f"""User request: {raw_prompt}{user_ctx}

Available agents: {", ".join(agents_names) if agents_names else "none"}
Available tools (first 40): {", ".join(tools_names)}"""

    result = await _llm_json(system, user, user_id=user_id)
    if not isinstance(result, dict):
        result = {}
    result.setdefault("needs_clarification", False)
    result.setdefault("questions", [])
    result.setdefault("inferred_intent", raw_prompt[:80])
    result.setdefault("search_terms", [])
    result.setdefault("complexity", "medium")
    return result


async def _web_search(query: str, user_id: str) -> str:
    """Run a web search and return a compact summary string."""
    try:
        from app.tools.builtin.web_tools import WebSearchTool, WebSearchInput
        from app.tools.types import ToolContext

        ctx = ToolContext(user_id=user_id, conversation_id=None, agent_id=None)
        tool = WebSearchTool()
        payload = WebSearchInput(query=query, max_results=4)
        result = await tool.run(ctx, payload)
        items = result.get("results", [])  # type: ignore[union-attr]
        lines = []
        for item in items[:4]:
            title = item.get("title", "")
            snippet = item.get("snippet", item.get("body", ""))[:200]
            url = item.get("url", "")
            lines.append(f"• {title}: {snippet} ({url})")
        return "\n".join(lines) if lines else "(no results)"
    except Exception as exc:
        logger.debug("Web search failed for %r: %s", query, exc)
        return "(search unavailable)"


async def _generate_plan(
    raw_prompt: str,
    analysis: dict[str, Any],
    answers: dict[str, str],
    research: str,
    capabilities: dict[str, Any],
    user_id: str,
    user_email: str = "",
    user_timezone: str = "UTC",
) -> dict[str, Any]:
    """Phase 4: Generate a structured node plan.

    Returns:
      {
        "name": "Workflow Name",
        "description": "...",
        "trigger": "manual | cron",
        "cron_expression": null | "0 8 * * *",
        "nodes": [
          {
            "id": "node-1",
            "type": "tool_call | agent_call | api_call | condition",
            "label": "Fetch weather",
            "purpose": "get current weather for the city",
            "toolName": "web_search",   // for tool_call only
            "args": {"query": "..."},   // for tool_call only
            "agentId": "...",           // for agent_call only (use name, will be resolved)
            "prompt": "...",            // for agent_call
            "url": "...",               // for api_call
            "method": "GET",            // for api_call
            "condition": "..."          // for condition
          }
        ]
      }
    """
    agents_list = capabilities.get("agents", [])
    agents_info = "\n".join(
        f'  - name: "{a.get("name")}", id: "{a.get("id")}"' for a in agents_list
    )

    tools_info_lines = []
    all_tool_names: list[str] = []
    from app.tools.factory import build_tool_registry

    registry = build_tool_registry()
    for t in registry.list_tools():
        all_tool_names.append(t.name)
        schema = t.input_model.model_json_schema()
        props = schema.get("properties", {})
        required = set(schema.get("required", []))
        args_summary = ", ".join(f"{k}{'*' if k in required else ''}" for k in props)
        tools_info_lines.append(f'  "{t.name}": {t.description[:80]} | args: {args_summary}')

    tools_info = "\n".join(tools_info_lines[:60])

    # --- RAG: fetch detailed docs for tools most relevant to the user's request ---
    rag_docs_section = ""
    try:
        from app.services.tool_docs_index_service import search_tool_docs

        rag_results = await search_tool_docs(raw_prompt, limit=8)
        if rag_results:
            rag_lines = []
            for r in rag_results:
                rag_lines.append(f"### {r['heading']}\n{r['content'].strip()}")
            rag_docs_section = (
                "\n\n## Detailed Tool Documentation (from RAG search — use these exact parameter names)\n"
                + "\n\n".join(rag_lines)
            )
    except Exception as exc:
        logger.debug("RAG tool doc search failed in _generate_plan: %s", exc)

    answers_text = ""
    if answers:
        answers_text = "\n\nClarification answers from user:\n" + "\n".join(
            f"  Q{qid}: {ans}" for qid, ans in answers.items()
        )

    research_text = f"\n\nResearch findings:\n{research}" if research.strip() else ""

    system = f"""You are an expert workflow automation planner.
Create a precise, executable workflow plan as JSON.

## Node types available
- start / end (always included, do not put in nodes list)
- tool_call: use a built-in platform tool
- agent_call: run an AI agent for reasoning/generation
- api_call: make an external HTTP request
- condition: branch based on a value

## Available agents
{agents_info if agents_info else "  (none configured)"}

## Available tools (* = required arg)
{tools_info}
{rag_docs_section}

## Available capabilities
{load_capabilities_markdown()}

## OPTIMAL NODES — NOT TOO MANY, NOT TOO FEW — CRITICAL
- Give each genuinely distinct STAGE of work its own node — not the fewest possible, not one node per micro-step. A stage is distinct when it uses a different tool/integration or is a separable unit worth seeing and retrying on its own (fetch → research/analyse → generate → deliver are usually distinct).
- Typical multi-stage workflow: 2–5 action nodes; a trivial task may be 1. A research-and-produce task usually lands around 3–4.
- Do NOT add: logging nodes, status-check nodes, pass-through nodes, formatting nodes, or unnecessary agent_call nodes that just relay data. (EXCEPTION: the email-formatting rule below always applies.)
- If a tool_call already returns the needed data, do NOT add another node to "process" or "format" it unless genuine transformation is required.
- Do NOT cram unrelated stages into one giant agent_call just to lower the count — split "filter + research + draft" into separate research and drafting nodes.
- NEVER add a separate "send result" node if the previous tool already delivers output (e.g. email_send already sends — no need for a notification node after it).

## ONE PASS, NO MANUAL LOOPS — CRITICAL
- Each trigger fires exactly ONE top-to-bottom pass. There is NO loop-back and NO per-item graph iteration.
- A search/list tool (gmail search, rss_fetch, etc.) returns the WHOLE collection at once; the next node processes every item at once. Do NOT split a collection into per-item nodes.
- FORBIDDEN scaffolding nodes (they simulate a loop the engine does not run): "load state" / "save cursor" / dedup-tracking, "plan the steps" / "prepare", "pick one candidate" / "get full item" / "choose which pages to scrape". Freshness and dedup come from the trigger plus a scoped query (e.g. gmail `newer_than:1d is:unread`), not a node.
- condition nodes are RARE: only branch when the user wants two genuinely different downstream actions. Never add a "found X? / is it relevant?" branch — the agent handles empty/irrelevant cases by doing nothing.
- Reference: split by STAGE not by item. "check inbox → answer relevant emails" is ~3 nodes — gmail search (tool_call) → research the answers (agent_call w/ web tools) → compose & create drafts (agent_call/tool_call) — each covering the whole batch.

## ALWAYS FORMAT EMAILS — MANDATORY RULE
- Before ANY email-sending node (tool_call with toolName one of: email_send, gmail_send_email, send_email_from_app), you MUST insert exactly one agent_call node immediately before it that formats the message into clean, well-structured email content (clear subject, greeting, body, and sign-off; proper HTML/markdown formatting).
- Wire it so the email node consumes the formatting agent's output (reference the agent node's output for the email body/subject).
- This rule overrides the "no formatting nodes" guidance above. It applies even when the email content seems to already exist upstream — always route it through a formatting agent_call first.
- Do NOT stack more than one formatting agent before a given email node; one is required and sufficient.

## Rules
- Use tool_call nodes for simple deterministic tasks (search, notify, calendar, email)
- Use agent_call nodes ONLY when AI reasoning / text generation is genuinely needed
- Use api_call when calling an external REST API directly
- Every workflow starts with a start node and ends with an end node (do NOT include them in nodes list)
- Give each node a clear descriptive label and purpose
- For tool_call nodes, include toolName (exact name from list) and args dict with all required args. Refer to the "Detailed Tool Documentation" section above for exact parameter names, types, and constraints.
- For agent_call nodes include the agent name in agentId (will be resolved to real ID)

Return ONLY valid JSON:
{{
  "name": "Descriptive Workflow Name",
  "description": "One sentence describing what the workflow does",
  "trigger": "manual" or "cron",
  "cron_expression": null or "cron string",
  "nodes": [...]
}}"""

    user_ctx = ""
    if user_email:
        user_ctx += f"\nUser email: {user_email}"
    if user_timezone and user_timezone != "UTC":
        user_ctx += f"\nUser timezone: {user_timezone} (use this for any cron/scheduled triggers)"

    user = f"User request: {raw_prompt}{user_ctx}\n\nInferred intent: {analysis.get('inferred_intent', '')}{answers_text}{research_text}"

    plan = await _llm_json(system, user, user_id=user_id)
    plan.setdefault("name", "New Workflow")
    plan.setdefault("description", raw_prompt[:120])
    plan.setdefault("trigger", "manual")
    plan.setdefault("cron_expression", None)
    plan.setdefault("nodes", [])
    return plan


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------


async def run_builder(
    session: _BuilderSession,
    raw_prompt: str,
    db_session_id: str,
) -> None:
    """Builder pipeline: Understand → Clarify → Research → Plan → Assemble. Runs as an asyncio.Task."""
    from app.db.client import prisma
    from app.services.workflow_capabilities_service import build_capabilities_snapshot
    from app.services.workflow_service import (
        create_workflow,
        ai_edit_workflow,
        WorkflowError,
    )

    eq = session.event_queue
    aq = session.answer_queue
    user_id = session.user_id

    async def emit(event: dict[str, Any]) -> None:
        await eq.put(event)
        try:
            rec = await prisma.workflowbuildersession.find_unique(where={"id": db_session_id})
            if rec:
                current = list(rec.events or [])
                current.append(event)
                await prisma.workflowbuildersession.update(
                    where={"id": db_session_id},
                    data={"events": current},
                )
        except Exception:
            pass

    try:
        await emit({"type": "builder_start", "message": "Analyzing your request…"})

        # ── Phase 1: Understand ──────────────────────────────────────────────
        capabilities = await build_capabilities_snapshot(user_id=user_id)
        user_info = capabilities.get("user", {})
        user_email = user_info.get("email", "")
        user_timezone = user_info.get("timezone", "UTC")

        analysis = await _analyze_request(
            raw_prompt, capabilities, user_id, user_email, user_timezone
        )

        await emit(
            {
                "type": "thinking",
                "text": f"Intent: {analysis.get('inferred_intent', '')}",
            }
        )

        # ── Phase 2: Clarify (optional) ──────────────────────────────────────
        answers: dict[str, str] = {}
        if analysis.get("needs_clarification") and analysis.get("questions"):
            questions = analysis["questions"]
            await emit({"type": "clarification_needed", "questions": questions})
            await prisma.workflowbuildersession.update(
                where={"id": db_session_id},
                data={"status": "awaiting_clarification"},
            )
            try:
                answers = await asyncio.wait_for(aq.get(), timeout=600.0)
            except asyncio.TimeoutError:
                await emit({"type": "error", "message": "Clarification wait timed out (10 min)."})
                await prisma.workflowbuildersession.update(
                    where={"id": db_session_id},
                    data={"status": "failed", "errorMsg": "Clarification timeout"},
                )
                return
            await prisma.workflowbuildersession.update(
                where={"id": db_session_id},
                data={"status": "running"},
            )
            await emit({"type": "thinking", "text": "Got your answers — moving to research…"})

        # ── Phase 3: Research ────────────────────────────────────────────────
        research_parts: list[str] = []
        search_terms = analysis.get("search_terms", [])
        if search_terms:
            await emit({"type": "thinking", "text": f"Researching: {', '.join(search_terms[:2])}…"})
            for term in search_terms[:3]:
                snippet = await _web_search(term, user_id)
                research_parts.append(f"[{term}]\n{snippet}")
        research_context = "\n\n".join(research_parts)

        # ── Phase 4: Plan ────────────────────────────────────────────────────
        await emit({"type": "thinking", "text": "Planning nodes and structure…"})
        plan = await _generate_plan(
            raw_prompt,
            analysis,
            answers,
            research_context,
            capabilities,
            user_id,
            user_email,
            user_timezone,
        )

        planned_nodes: list[dict[str, Any]] = plan.get("nodes", [])
        await emit(
            {
                "type": "plan_ready",
                "plan": {
                    "name": plan.get("name", "New Workflow"),
                    "description": plan.get("description", ""),
                    "trigger": plan.get("trigger", "manual"),
                    "cron_expression": plan.get("cron_expression"),
                    "nodes": planned_nodes,
                },
            }
        )

        # ── Phase 5: Assemble and save ───────────────────────────────────────
        await emit({"type": "thinking", "text": "Assembling final workflow…"})

        trigger_type = plan.get("trigger", "manual")
        cron_expression = plan.get("cron_expression") or None
        if trigger_type == "cron" and not cron_expression:
            trigger_type = "manual"

        try:
            skeleton_wf = await create_workflow(
                user_id=user_id,
                name=plan.get("name", "New Workflow"),
                graph={"nodes": [], "edges": []},
                trigger_type=trigger_type,
                cron_expression=cron_expression,
            )

            # Build a rich description for ai_edit_workflow so it knows exactly what to build
            node_descriptions = []
            for pn in planned_nodes:
                desc = f"- {pn.get('type')} node '{pn.get('label')}': {pn.get('purpose', pn.get('label'))}"
                if pn.get("toolName"):
                    desc += f" (toolName={pn['toolName']}"
                    if pn.get("args"):
                        desc += f", args={json.dumps(pn['args'])}"
                    desc += ")"
                elif pn.get("agentId"):
                    desc += f" (agent={pn['agentId']}, prompt={pn.get('prompt', '')[:80]})"
                elif pn.get("url"):
                    desc += f" ({pn.get('method', 'GET')} {pn['url']})"
                node_descriptions.append(desc)

            user_info_lines = ""
            if user_email:
                user_info_lines += f"\nUser email: {user_email}"
            if user_timezone and user_timezone != "UTC":
                user_info_lines += f"\nUser timezone: {user_timezone}"

            build_instruction = (
                f"Original request: {raw_prompt}\n"
                + user_info_lines
                + f"\n\nBuild this exact workflow with these steps in order:\n"
                + "\n".join(node_descriptions)
                + f"\n\nTrigger: {trigger_type}"
                + (f"\nCron: {cron_expression}" if cron_expression else "")
                + "\n\nConnect the nodes into a graph: run INDEPENDENT steps IN PARALLEL by branching them directly from the start node, and only chain a step after another when it uses that step's output (a {{nodeId.output}} reference). Add a start node (with any needed variables) and exactly one end node, and connect every final/leaf step INTO the end node so the workflow always terminates at end."
                + "\n\nMANDATORY EMAIL RULE: every email-sending node (email_send, gmail_send_email, or send_email_from_app) MUST be immediately preceded by exactly one agent_call node that formats the content into a clean, well-structured email (subject, greeting, body, sign-off). The email node must consume that formatting agent's output for its body/subject. Insert this formatting agent if it is missing."
                + "\n\nOUTPUT MARKING: set data.isOutput=true on the node(s) that produce the workflow's primary result — normally the final leaf action node(s) feeding into end. Do NOT mark a node whose only job is to deliver the result externally (email/notify/db sends); mark the node that generated the content instead. start, end, and condition nodes are never outputs."
            )

            if answers:
                build_instruction += "\n\nUser clarifications:\n" + "\n".join(
                    f"  {qid}: {ans}" for qid, ans in answers.items()
                )
            if research_context:
                build_instruction += f"\n\nResearch context:\n{research_context[:1000]}"

            # --- RAG: Fetch exact docs for tools referenced in the plan ---
            try:
                from app.services.tool_docs_index_service import get_tool_docs_for_names

                planned_tool_names = [pn["toolName"] for pn in planned_nodes if pn.get("toolName")]
                if planned_tool_names:
                    tool_docs = await get_tool_docs_for_names(planned_tool_names)
                    if tool_docs:
                        docs_text = "\n\n".join(
                            f"### {name}\n{doc.strip()}" for name, doc in tool_docs.items()
                        )
                        build_instruction += f"\n\n## Detailed Tool Documentation (use these exact parameter names and types):\n{docs_text}"
            except Exception as exc:
                logger.debug("RAG tool doc fetch failed in run_builder: %s", exc)

            await ai_edit_workflow(
                user_id=user_id,
                workflow_id=skeleton_wf.id,  # type: ignore[union-attr]
                instruction=build_instruction,
            )

            # Update description
            desc = plan.get("description", "")[:200]
            if desc:
                await prisma.workflow.update(
                    where={"id": skeleton_wf.id},  # type: ignore[union-attr]
                    data={"description": desc},
                )

            await prisma.workflowbuildersession.update(
                where={"id": db_session_id},
                data={"workflowId": skeleton_wf.id, "status": "completed"},  # type: ignore[union-attr]
            )

            workflow_url = f"/workflows?id={skeleton_wf.id}"  # type: ignore[union-attr]
            await emit(
                {
                    "type": "workflow_ready",
                    "workflowId": skeleton_wf.id,  # type: ignore[union-attr]
                    "workflowUrl": workflow_url,
                    "name": plan.get("name", "New Workflow"),
                }
            )

        except WorkflowError as exc:
            await emit({"type": "error", "message": f"Failed to save workflow: {exc}"})
            await prisma.workflowbuildersession.update(
                where={"id": db_session_id},
                data={"status": "failed", "errorMsg": str(exc)[:500]},
            )
            return

        await emit({"type": "builder_done"})

    except Exception as exc:
        logger.exception("Smart builder session %s failed", db_session_id)
        await emit({"type": "error", "message": str(exc)})
        try:
            await prisma.workflowbuildersession.update(
                where={"id": db_session_id},
                data={"status": "failed", "errorMsg": str(exc)[:500]},
            )
        except Exception:
            pass
    finally:
        await eq.put(None)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


async def start_builder_session(
    *,
    user_id: str,
    raw_prompt: str,
) -> str:
    """Create a builder session, launch the pipeline task, return session_id."""
    from app.db.client import prisma

    session_id = str(uuid.uuid4())

    db_rec = await prisma.workflowbuildersession.create(
        data={
            "userId": user_id,
            "rawPrompt": raw_prompt,
            "status": "running",
        }
    )

    session = _BuilderSession(
        session_id=session_id,
        user_id=user_id,
        event_queue=asyncio.Queue(),
        answer_queue=asyncio.Queue(),
    )
    _sessions[session_id] = session

    task = asyncio.create_task(
        run_builder(session=session, raw_prompt=raw_prompt, db_session_id=db_rec.id)
    )
    session.task = task
    return session_id


async def submit_clarification_answers(
    *,
    session_id: str,
    answers: dict[str, str],
) -> bool:
    """Put clarification answers into the session queue. Returns False if session not found."""
    session = _sessions.get(session_id)
    if not session:
        return False
    await session.answer_queue.put(answers)
    return True


async def stream_builder_events(session_id: str) -> AsyncIterator[dict[str, Any]]:
    """Async generator yielding builder events until the session closes."""
    session = _sessions.get(session_id)
    if not session:
        yield {"type": "error", "message": "Builder session not found"}
        return

    while True:
        evt = await session.event_queue.get()
        if evt is None:
            remove_session(session_id)
            break
        yield evt
