"""Tool that allows agents to create and edit AI-generated HTML pages."""
import os

from __future__ import annotations

from dataclasses import dataclass
from typing import cast

from pydantic import BaseModel, Field

from app.core.settings import settings
from app.tools.types import ToolContext


def _page_url(page_id: str) -> str:
    """Return the full public URL for a page."""
    base = (settings.TUNNEL_URL or settings.FRONTEND_URL).rstrip("/")
    return f"{base}/pages/{page_id}"


class PageCreateInput(BaseModel):
    title: str = Field(min_length=1, max_length=200, description="Title for the page.")
    description: str = Field(
        min_length=1,
        max_length=10_000,
        description=(
            "Detailed description of the page layout, sections, data to display, "
            "and visual style. Be specific: mention chart types, card grids, kanban columns, "
            "color scheme, and which platform data (agents, workflows, results) to show."
        ),
    )


@dataclass(frozen=True)
class PageCreateTool:
    name: str = "page_create"
    description: str = (
        "Create an AI-generated HTML dashboard, website, kanban board, or data visualization page "
        "for the user. The page is saved and immediately viewable at the returned URL. "
        "Provide a detailed description of the layout, sections, data to display, and visual style."
    )
    input_model: type[BaseModel] = PageCreateInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        from app.services.page_service import PageError, generate_page

        p = cast(PageCreateInput, payload)
        try:
            page = await generate_page(
                user_id=ctx.user_id,
                title=p.title,
                description=p.description,
            )
        except PageError as exc:
            return {"error": "Failed to generate page", "created": False}

        return {
            "created": True,
            "page": {
                "id": page.id,
                "title": page.title,
                "view_url": _page_url(page.id),
            },
        }


class PageUpsertInput(BaseModel):
    page_key: str = Field(
        min_length=1,
        max_length=100,
        description=(
            "A stable, unique slug that identifies this hub page across workflow runs "
            "(e.g. 'earnings-weekly-hub', 'uptime-dashboard'). "
            "Use the same key every run so the page is updated rather than duplicated."
        ),
    )
    title: str = Field(min_length=1, max_length=200, description="Title shown at the top of the page.")
    content_description: str = Field(
        min_length=1,
        max_length=10_000,
        description=(
            "Detailed description of what to display on the page — include the actual data values, "
            "layout sections, chart types, color scheme, and any dynamic content from this workflow run. "
            "The more specific you are, the better the generated page."
        ),
    )


@dataclass(frozen=True)
class PageUpsertTool:
    name: str = "page_upsert"
    description: str = (
        "Create a persistent hub/dashboard page on first run; refresh its content on every subsequent run. "
        "Use a stable page_key so the same page is updated in-place rather than duplicated. "
        "Ideal for workflow summary pages, live dashboards, and recurring reports."
    )
    input_model: type[BaseModel] = PageUpsertInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        from app.services.page_service import PageError, upsert_page

        p = cast(PageUpsertInput, payload)
        try:
            page, created = await upsert_page(
                user_id=ctx.user_id,
                page_key=p.page_key,
                title=p.title,
                description=p.content_description,
            )
        except PageError as exc:
            return {"error": str(exc), "created": False}

        return {
            "created": created,
            "updated": not created,
            "page": {
                "id": page.id,
                "title": page.title,
                "view_url": _page_url(page.id),
            },
        }


class PageEditInput(BaseModel):
    page_id: str = Field(description="The ID of the page to edit.")
    instruction: str = Field(
        min_length=1,
        max_length=4000,
        description="Natural language instruction describing what changes to make to the page.",
    )


@dataclass(frozen=True)
class PageEditTool:
    name: str = "page_edit"
    description: str = (
        "Edit an existing AI-generated HTML page by providing a natural language instruction. "
        "Use this when the user asks to update, modify, or change content on a page they @mentioned. "
        "The page is updated in-place and remains at the same URL."
    )
    input_model: type[BaseModel] = PageEditInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        from app.services.page_service import PageError, stream_page_edit

        p = cast(PageEditInput, payload)
        try:
            # Consume the stream to trigger the page update in DB
            async for _ in stream_page_edit(
                p.page_id,
                ctx.user_id,
                p.instruction,
            ):
                pass
        except PageError as exc:
            return {
                "error": str(exc) if os.environ.get("FASTAPI_DEBUG", "").lower() == "true" else "Page edit failed",
                "edited": False,
            }

        return {
            "edited": True,
            "page_id": p.page_id,
            "view_url": _page_url(p.page_id),
        }
