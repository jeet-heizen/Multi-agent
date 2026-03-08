"""Tool that allows agents to create and edit AI-generated HTML pages."""

from __future__ import annotations

from dataclasses import dataclass
from typing import cast

from pydantic import BaseModel, Field

from app.tools.types import ToolContext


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
            return {"error": str(exc), "created": False}

        return {
            "created": True,
            "page": {
                "id": page.id,
                "title": page.title,
                "view_url": f"/pages/{page.id}",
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
            return {"error": str(exc), "edited": False}

        return {
            "edited": True,
            "page_id": p.page_id,
            "view_url": f"/pages/{p.page_id}",
        }
