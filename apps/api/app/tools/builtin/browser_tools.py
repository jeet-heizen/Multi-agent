from __future__ import annotations

import logging
import asyncio
from dataclasses import dataclass
from typing import cast

from pydantic import BaseModel, Field

from app.core.settings import settings
from app.tools.types import ToolContext
from app.services.browser_session_service import (
    browser_use_cdp_url,
    get_or_create_session,
    get_session_info,
    release_session,
)

logger = logging.getLogger(__name__)

# Enable browser-use internal logs at INFO level so we see every step
logging.getLogger("browser_use").setLevel(logging.INFO)
logging.getLogger("browser_use.agent").setLevel(logging.INFO)


# ---------------------------------------------------------------------------
# Shared LLM builder for browser-use internal agent
# ---------------------------------------------------------------------------

def _build_browser_llm():
    """Build a browser-use native LLM for the browser-use agent."""
    provider = settings.BROWSER_USE_PROVIDER
    model = settings.BROWSER_USE_MODEL

    if provider == "openai":
        if not settings.OPENAI_API_KEY:
            raise ValueError("OPENAI_API_KEY is not configured.")
        from browser_use import ChatOpenAI as BrowserChatOpenAI
        return BrowserChatOpenAI(
            api_key=settings.OPENAI_API_KEY,
            model=model,
            base_url=settings.OPENAI_BASE_URL or None,
            temperature=0.3,
        )

    if provider == "anthropic":
        raise ValueError(
            "For browser-use, set BROWSER_USE_PROVIDER=openai and BROWSER_USE_MODEL=gpt-4o "
            "in your .env file."
        )

    if provider == "google":
        if not settings.google_api_key:
            raise ValueError("GOOGLE_API_KEY is not configured.")
        from browser_use import ChatGoogle as BrowserChatGoogle
        return BrowserChatGoogle(
            api_key=settings.google_api_key,
            model=model,
        )

    raise ValueError(f"Unsupported BROWSER_USE_PROVIDER: {provider!r}. Use 'openai' or 'google'.")


# ---------------------------------------------------------------------------
# browser_task  (main tool — replaces navigate/click/type/extract/scroll/screenshot)
# ---------------------------------------------------------------------------

class BrowserTaskInput(BaseModel):
    task: str = Field(
        min_length=1,
        max_length=2000,
        description=(
            "Natural language description of what to do in the browser. "
            "Be specific: include URLs to visit, what data to find, and what to return. "
            "Example: 'Go to google.com/flights, search Hyderabad to Kolkata for next Friday, "
            "and return the 3 cheapest fares with airline names.'"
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
            llm = _build_browser_llm()
            logger.info("[browser_task] LLM built — provider=%s model=%s", settings.BROWSER_USE_PROVIDER, settings.BROWSER_USE_MODEL)
        except ValueError as exc:
            logger.error("[browser_task] LLM build failed: %s", exc)
            return {"error": f"Browser LLM not configured: {exc}"}

        try:
            session_id, _, viewer_url = await get_or_create_session(ctx.user_id)
            logger.info("[browser_task] Steel session ready — session_id=%s viewer_url=%s", session_id, viewer_url)
        except Exception as exc:
            logger.error("[browser_task] Failed to get Steel session: %s", exc, exc_info=True)
            return {"error": f"Failed to get Steel browser session: {exc}"}

        cdp_url = browser_use_cdp_url(session_id)
        logger.info("[browser_task] CDP URL constructed (session_id=%s)", session_id)

        try:
            from browser_use import Agent, BrowserProfile

            logger.info("[browser_task] Creating BrowserProfile with Steel CDP URL")
            browser_profile = BrowserProfile(
                cdp_url=cdp_url,
                # Keep runtime stable for remote CDP sessions.
                keep_alive=False,
                enable_default_extensions=False,
                auto_download_pdfs=False,
                highlight_elements=False,
                dom_highlight_elements=False,
                cross_origin_iframes=False,
                captcha_solver=False,
            )

            logger.info("[browser_task] Creating browser-use Agent")
            agent = Agent(
                task=p.task,
                llm=llm,
                browser_profile=browser_profile,
            )

            logger.info("[browser_task] Running agent (max_steps=%d)…", p.max_steps)
            history = await asyncio.wait_for(
                agent.run(max_steps=p.max_steps),
                timeout=float(settings.BROWSER_TASK_TIMEOUT_SECONDS),
            )
            logger.info("[browser_task] Agent run complete")

            final = history.final_result() if hasattr(history, "final_result") else str(history)
            steps = history.number_of_steps() if hasattr(history, "number_of_steps") else None
            urls = history.urls() if hasattr(history, "urls") else []

            logger.info("[browser_task] Result — steps=%s pages=%s final=%r", steps, urls, final)

            return {
                "result": final or "Task completed.",
                "steps_taken": steps,
                "pages_visited": urls,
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
