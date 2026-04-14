"""Builder Agent Service.

Drives an autonomous chat conversation as a test persona to build a workflow.

Flow:
  1. Login as the persona's test user account → get accessToken
  2. Use the default LLM to generate an initial workflow-building prompt and a
     description of the expected output, based on the persona's system prompt.
  3. Create a conversation and run turns in a loop until:
     - A workflow artifact is detected in the response (success), OR
     - The reply is classified as terminal (failure / done), OR
     - Max turns are exhausted.
  4. Emit SSE-style events throughout so the frontend can stream progress.
"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncGenerator

import httpx
from langchain_core.messages import HumanMessage, SystemMessage

from app.core.settings import settings
from app.db.client import prisma
from app.llm.langgraph.model import build_chat_model

logger = logging.getLogger(__name__)

MAX_TURNS = 12

# ── Event helpers ────────────────────────────────────────────────────────────


def _event(type_: str, **kwargs: object) -> str:
    """Encode a single SSE data line."""
    return f"data: {json.dumps({'type': type_, **kwargs})}\n\n"


# ── Internal API client ──────────────────────────────────────────────────────


class _ApiClient:
    """Thin async HTTP client that talks to our own REST API."""

    def __init__(self, base_url: str, token: str) -> None:
        self._base = base_url.rstrip("/")
        self._headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }

    async def get_json(self, path: str) -> list | dict:
        async with httpx.AsyncClient(timeout=60) as c:
            r = await c.get(f"{self._base}{path}", headers=self._headers)
            r.raise_for_status()
            return r.json()

    async def post_json(self, path: str, body: dict) -> dict:
        async with httpx.AsyncClient(timeout=60) as c:
            r = await c.post(f"{self._base}{path}", json=body, headers=self._headers)
            r.raise_for_status()
            return r.json()

    async def collect_run(self, conversation_id: str, content: str) -> str:
        """POST /conversations/{id}/run and collect the full SSE response body as a string."""
        url = f"{self._base}/conversations/{conversation_id}/run"
        async with httpx.AsyncClient(timeout=180) as c:
            r = await c.post(url, json={"content": content}, headers=self._headers)
            if not r.is_success:
                body = r.text
                raise httpx.HTTPStatusError(
                    f"HTTP {r.status_code}: {body}",
                    request=r.request,
                    response=r,
                )
            return r.text


# ── LLM helpers ──────────────────────────────────────────────────────────────


async def _llm_generate_initial(system_prompt: str) -> tuple[str, str]:
    """
    Returns (initial_prompt, expected_output) using the default LLM.
    The initial_prompt is what the builder agent will send as the first
    message in the chat. expected_output is a one-paragraph description
    of what a successful workflow should look like.
    """
    llm = build_chat_model(streaming=False)
    messages = [
        SystemMessage(
            content=(
                "You are a workflow requirements generator. "
                "Given a persona description, output a JSON object with two keys:\n"
                '  "initial_prompt": a natural-language request a user would send to an '
                "AI assistant to build a specific workflow matching the persona. "
                "Be concrete — mention platforms, triggers, and actions.\n"
                '  "expected_output": a 1–2 sentence description of what a complete, '
                "working workflow built for this request would look like.\n"
                "Return ONLY valid JSON, no markdown fences."
                "A workflow is considered successful ONLY if a workflow artifact"
                "(create_workflow tool call or equivalent graph) is produced."
                "The assistant MUST:"
                "- Build the workflow using available tools (especially create_workflow)"
                "- NOT stop at describing or specifying the workflow"
                "- Continue until the workflow is actually created"
                "The initial_prompt should explicitly instruct:"
                "Do not describe the workflow. Build it."
                "If you provide only a description or specification without creating the workflow,"
                "the result will be considered a failure."
            )
        ),
        HumanMessage(content=f"Persona description:\n{system_prompt}"),
    ]
    result = await llm.ainvoke(messages)
    raw = str(result.content).strip()
    # Strip potential markdown fences
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
        raw = raw.strip()
    parsed = json.loads(raw)
    return parsed["initial_prompt"], parsed["expected_output"]


async def _llm_classify_reply(reply: str) -> str:
    """
    Returns "clarifying_question", "workflow_built", or "terminal".
    """
    llm = build_chat_model(streaming=False)
    messages = [
        SystemMessage(
            content=(
                "Classify the following AI assistant reply into exactly one of these categories:\n"
                "  clarifying_question — the assistant is asking for more information\n"
                "  workflow_built      — the assistant says the workflow is built/done/complete\n"
                "  terminal            — the conversation is naturally ending without a workflow\n"
                "Reply with ONLY the category name, nothing else."
            )
        ),
        HumanMessage(content=reply),
    ]
    result = await llm.ainvoke(messages)
    label = str(result.content).strip().lower()
    if "clarifying" in label:
        return "clarifying_question"
    if "workflow_built" in label or "built" in label:
        return "workflow_built"
    return "terminal"


async def _llm_answer_question(system_prompt: str, question: str) -> str:
    """Generate an answer to a clarifying question from the AI."""
    llm = build_chat_model(streaming=False)
    messages = [
        SystemMessage(
            content=(
                f"You are acting as a user who wants to build a workflow. "
                f"Your workflow goal context:\n{system_prompt}\n\n"
                "Answer the following clarifying question concisely and specifically."
            )
        ),
        HumanMessage(content=question),
    ]
    result = await llm.ainvoke(messages)
    return str(result.content).strip()


async def _load_previous_workflows_context(user_id: str | None) -> str:
    """Load previous workflows for a user to provide context for avoiding overlap."""
    if not user_id:
        return ""

    try:
        # Get workflows created by this user, ordered by most recent first
        workflows = await prisma.workflow.find_many(
            where={"userId": user_id},
            order={"createdAt": "desc"},
            take=5,  # Look at the last 5 workflows
            select={
                "id": True,
                "name": True,
                "description": True,
                "triggerType": True,
                "createdAt": True,
            },
        )

        if not workflows:
            return ""

        # Format the workflows into a context string
        context_parts = ["Previous workflows created by this user:"]
        for wf in workflows:
            created_at = wf.createdAt.strftime("%Y-%m-%d %H:%M") if wf.createdAt else "Unknown date"
            context_parts.append(
                f"- {wf.name} ({created_at}): {wf.description or 'No description'}"
                f" [Trigger: {wf.triggerType}]"
            )

        return "\n".join(context_parts)
    except Exception as e:
        logger.warning(f"Failed to load previous workflows context: {e}")
        return ""


# ── Main entry point ─────────────────────────────────────────────────────────


async def run_builder_agent(persona_id: str) -> AsyncGenerator[str, None]:
    """
    Core builder agent loop. Yields SSE-encoded event strings.

    Events emitted:
      {type: "status",  status: str,  content?: str}
      {type: "message", role: "user"|"assistant", content: str}
      {type: "done",    content: str}   ← expected_output on success
      {type: "error",   content: str}
    """
    # ── 1. Load persona ──────────────────────────────────────────────────────
    persona = await prisma.builderpersona.find_unique(where={"id": persona_id})
    if not persona:
        yield _event("error", content="Persona not found")
        return

    # Get user ID from persona for context tracking
    user_id = getattr(persona, "userId", None)

    # Load previous workflow context to avoid overlap
    previous_workflows_context = await _load_previous_workflows_context(user_id)

    yield _event("status", status="starting", content=f"Running persona: {persona.name}")

    # ── 2. Login ─────────────────────────────────────────────────────────────
    base_url = settings.APP_BASE_URL
    try:
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post(
                f"{base_url}/auth/login",
                json={"email": persona.email, "password": persona.password},
            )
            r.raise_for_status()
            token_data = r.json()
            access_token = token_data["tokens"]["accessToken"]
    except Exception as exc:
        yield _event("error", content=f"Login failed: {exc}")
        return

    yield _event("status", status="logged_in", content=f"Logged in as {persona.email}")

    # ── 3. Generate initial prompt + expected output ─────────────────────────
    try:
        initial_prompt, expected_output = await _llm_generate_initial(persona.systemPrompt)
    except Exception as exc:
        yield _event("error", content=f"Failed to generate initial prompt: {exc}")
        return

    yield _event("status", status="prompt_generated", content=initial_prompt)
    yield _event("status", status="expected_output", content=expected_output)

    # ── 4. Create conversation ────────────────────────────────────────────────
    client = _ApiClient(base_url, access_token)

    # Fetch the user's main agent to get a valid agentId
    try:
        agents = await client.get_json("/agents")
        assert isinstance(agents, list)
        main_agents = [a for a in agents if a.get("kind") == "main"]
        if not main_agents:
            yield _event(
                "error", content="No main agent found for this user account. Create one first."
            )
            return
        agent_id: str = main_agents[0]["id"]
    except Exception as exc:
        yield _event("error", content=f"Failed to fetch agents: {exc}")
        return

    try:
        conv = await client.post_json(
            "/conversations",
            {"agentId": agent_id, "title": f"Builder: {persona.name}"},
        )
        conversation_id: str = conv["id"]
    except Exception as exc:
        yield _event("error", content=f"Failed to create conversation: {exc}")
        return

    yield _event("status", status="conversation_created")

    # ── 5. Conversation loop ─────────────────────────────────────────────────
    current_message = initial_prompt
    workflow_built = False

    for turn in range(MAX_TURNS):
        # Emit the user message
        yield _event("message", role="user", content=current_message)

        # Collect the full assistant reply
        assistant_text = ""
        artifact_detected = False
        try:
            raw_body = await client.collect_run(conversation_id, current_message)
        except Exception as exc:
            yield _event("error", content=f"Run failed on turn {turn + 1}: {repr(exc)}")
            return

        for line in raw_body.splitlines():
            if not line.startswith("data:"):
                continue
            payload = line[len("data:") :].strip()
            if not payload:
                continue
            # Detect workflow artifact
            if "[ARTIFACT]" in payload:
                try:
                    artifact_raw = payload.replace("[ARTIFACT]", "").strip()
                    artifact = json.loads(artifact_raw)
                    if (
                        artifact.get("tool") in ("create_workflow", "workflow")
                        or artifact.get("type") == "workflow"
                    ):
                        artifact_detected = True
                except Exception:
                    pass
            elif "[EVENT]" in payload or "[BROWSER_PANEL]" in payload or "[REPLACE]" in payload:
                pass
            else:
                # Plain text token
                assistant_text += payload

        yield _event("message", role="assistant", content=assistant_text)

        if artifact_detected:
            workflow_built = True
            break

        # Classify the reply
        try:
            label = await _llm_classify_reply(assistant_text)
        except Exception:
            label = "terminal"

        if label == "workflow_built":
            workflow_built = True
            break
        elif label == "terminal":
            # Force continuation if no workflow artifact
            current_message = (
                "You have not built the workflow yet. "
                "Do not describe the workflow. "
                "Use available tools to create the workflow now."
            )
            continue
        elif label == "clarifying_question":
            try:
                answer = await _llm_answer_question(persona.systemPrompt, assistant_text)
            except Exception as exc:
                yield _event("error", content=f"Failed to generate answer: {exc}")
                return
            current_message = answer
        else:
            break

    if workflow_built:
        yield _event("done", content=expected_output)
    else:
        # Force-build attempt
        force_prompt = (
            "Convert the previously described workflow into an actual workflow. "
            "Use create_workflow tool. Do not explain."
        )

        yield _event("message", role="system", content=force_prompt)

        try:
            raw_body = await client.collect_run(conversation_id, force_prompt)
        except Exception as exc:
            yield _event("error", content=f"Force build failed: {exc}")
            return

        # (reuse artifact detection logic here)

        yield _event("done", content="Workflow build forced after conversation ended.")
