from __future__ import annotations

import logging
import asyncio
from dataclasses import dataclass
from typing import cast

from pydantic import BaseModel, Field

from app.core.settings import settings
from app.tools.types import ToolContext
from app.services.browser_session_service import (
    get_or_create_session,
    get_session_info,
    release_session,
)
from app.services.computer_use_agent import run_computer_use_task

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# browser_task  (main tool — replaces navigate/click/type/extract/scroll/screenshot)
# ---------------------------------------------------------------------------

class BrowserTaskInput(BaseModel):
    task: str = Field(
        min_length=1,
        max_length=4000,
        description=(
            "A newline-separated script of agent-browser CLI subcommands to run against the current "
            "Steel.dev browser session. Do NOT include the `agent-browser` binary or `--cdp` flag; "
            "each line should start with the subcommand (e.g., `open https://pags.ai`, "
            "`snapshot -i --json`, `find text \"Privacy\" click`). A higher-level AI agent should "
            "use the AGENT_BROWSER_SYSTEM_PROMPT from `computer_use_agent.py` to construct this "
            "script from a natural-language goal."
        ),
    )
    max_steps: int = Field(
        default=25,
        ge=1,
        le=50,
        description="Maximum number of browser steps the agent can take.",
    )


@dataclass(frozen=True)
class BrowserTaskTool:
    name: str = "browser_task"
    description: str = (
        "Execute a complex browser automation task using an AI agent with full vision capabilities. "
        "The agent can navigate pages, click buttons, fill forms, scroll, and extract content from any website — "
        "including JavaScript-heavy pages. "
        "The browser session persists across calls so you can do follow-up tasks in the same session. "
        "Provide a clear natural language description of exactly what to accomplish and what data to return."
    )
    input_model: type[BaseModel] = BrowserTaskInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(BrowserTaskInput, payload)

        logger.info("[browser_task] Starting — user=%s task=%r max_steps=%d", ctx.user_id, p.task, p.max_steps)

        if not settings.STEEL_API_KEY:
            logger.error("[browser_task] STEEL_API_KEY not configured")
            return {
                "error": (
                    "STEEL_API_KEY is not configured. "
                    "Tell the user: browser tools are not set up yet — "
                    "add STEEL_API_KEY to the .env file and restart the server."
                )
            }

        try:
            session_id, _, viewer_url = await get_or_create_session(ctx.user_id)
            logger.info("[browser_task] Steel session ready — session_id=%s viewer_url=%s", session_id, viewer_url)
        except Exception as exc:
            logger.error("[browser_task] Failed to get Steel session: %s", exc, exc_info=True)
            return {"error": f"Failed to get Steel browser session: {exc}"}

        try:
            loop = asyncio.get_running_loop()

            def _run_sync() -> dict[str, object]:
                return run_computer_use_task(
                    task=p.task,
                    max_steps=p.max_steps,
                    timeout_seconds=float(settings.BROWSER_TASK_TIMEOUT_SECONDS),
                )

            logger.info("[browser_task] Running computer-use agent (max_steps=%d)…", p.max_steps)
            result = await asyncio.wait_for(
                loop.run_in_executor(None, _run_sync),
                timeout=float(settings.BROWSER_TASK_TIMEOUT_SECONDS),
            )
            logger.info("[browser_task] Computer-use agent run complete")

            return {
                "result": result.get("result") or "Task completed.",
                "steps_taken": None,
                "pages_visited": [],
                "_viewer_url": viewer_url,
            }

        except asyncio.TimeoutError:
            logger.error(
                "[browser_task] Timed out after %ss",
                settings.BROWSER_TASK_TIMEOUT_SECONDS,
            )
            return {
                "error": (
                    f"Browser task timed out after {settings.BROWSER_TASK_TIMEOUT_SECONDS}s. "
                    "Try a smaller task or fewer steps."
                ),
                "_viewer_url": viewer_url,
            }
        except Exception as exc:
            logger.error("[browser_task] Agent raised an exception: %s", exc, exc_info=True)
            return {"error": f"Browser task failed: {exc}", "_viewer_url": viewer_url}


# ---------------------------------------------------------------------------
# browser_session_info
# ---------------------------------------------------------------------------

class BrowserSessionInfoInput(BaseModel):
    pass


@dataclass(frozen=True)
class BrowserSessionInfoTool:
    name: str = "browser_session_info"
    description: str = (
        "Get information about the current browser session: "
        "whether it is active, the current URL, and viewer URL."
    )
    input_model: type[BaseModel] = BrowserSessionInfoInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        if not settings.STEEL_API_KEY:
            return {
                "error": (
                    "STEEL_API_KEY is not configured. "
                    "Tell the user: browser tools are not set up yet — "
                    "add STEEL_API_KEY to the .env file and restart the server."
                )
            }
        return await get_session_info(ctx.user_id)


# ---------------------------------------------------------------------------
# browser_close_session
# ---------------------------------------------------------------------------

class BrowserCloseSessionInput(BaseModel):
    pass


@dataclass(frozen=True)
class BrowserCloseSessionTool:
    name: str = "browser_close_session"
    description: str = (
        "Release the current remote browser session. "
        "Use this when done browsing to free resources. "
        "A new session is automatically created on the next browser call."
    )
    input_model: type[BaseModel] = BrowserCloseSessionInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        if not settings.STEEL_API_KEY:
            return {
                "error": (
                    "STEEL_API_KEY is not configured. "
                    "Tell the user: browser tools are not set up yet — "
                    "add STEEL_API_KEY to the .env file and restart the server."
                )
            }
        released = await release_session(ctx.user_id)
        if released:
            return {"released": True, "message": "Browser session closed.", "_close_browser_panel": True}
        return {"released": False, "message": "No active browser session.", "_close_browser_panel": True}
