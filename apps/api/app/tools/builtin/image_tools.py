from __future__ import annotations

from dataclasses import dataclass
from typing import cast

import anyio
from openai import OpenAI
from pydantic import BaseModel, Field

from app.core.settings import settings
from app.services.sandbox_service import ensure_sandbox, exec_in_sandbox
from app.tools.types import ToolContext

VISION_MODEL = "gpt-4o-mini"  # Supports vision, cost-effective


class ImageDescribeInput(BaseModel):
    url: str | None = Field(default=None, max_length=2000, description="Public URL of the image.")
    path: str | None = Field(default=None, max_length=500, description="Path to image file in sandbox /workspace.")
    prompt: str | None = Field(default=None, max_length=2000, description="Optional instruction (e.g. 'extract all text', 'describe the chart').")


def _describe_with_openai(image_url: str | None, image_b64: str | None, prompt: str | None) -> dict[str, object]:
    if not settings.OPENAI_API_KEY:
        return {"error": "OPENAI_API_KEY is not set.", "description": ""}
    client = OpenAI(api_key=settings.OPENAI_API_KEY, base_url=settings.OPENAI_BASE_URL)
    content: list[dict[str, object]] = []
    if image_url:
        content.append({"type": "image_url", "image_url": {"url": image_url}})
    elif image_b64:
        content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"}})
    else:
        return {"error": "No image provided.", "description": ""}
    text = prompt or "Describe this image in detail. If there is text, extract it. If it is a chart or diagram, explain the content."
    content.insert(0, {"type": "text", "text": text})
    try:
        model = settings.OPENAI_MODEL or VISION_MODEL
        resp = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": content}],
            max_tokens=1024,
        )
        description = (resp.choices[0].message.content or "").strip()
        return {"description": description}
    except Exception as e:
        return {"error": (str(e) if str(getattr(settings, "DEBUG", "")).lower() in {"1", "true", "yes", "on"} else "Failed to describe image."), "description": ""}


@dataclass(frozen=True)
class ImageDescribeTool:
    name: str = "image_describe"
    description: str = (
        "Analyze an image using a vision model. Provide url (public image URL) or path (file in sandbox /workspace). "
        "Optional prompt customizes the analysis (e.g. 'extract all text', 'describe the chart')."
    )
    input_model: type[BaseModel] = ImageDescribeInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(ImageDescribeInput, payload)
        if (p.url and p.path) or (not p.url and not p.path):
            return {"error": "Provide exactly one of url or path.", "description": ""}

        if p.url:
            return await anyio.to_thread.run_sync(
                lambda: _describe_with_openai(image_url=p.url, image_b64=None, prompt=p.prompt)
            )
        # Path: read from sandbox as base64
        await ensure_sandbox(ctx.user_id)
        full_path = f"/workspace/{p.path.lstrip('/')}" if not p.path.startswith("/workspace") else p.path
        result = await exec_in_sandbox(ctx.user_id, f"base64 -w0 -- '{full_path}'", timeout=30)
        if result.get("exitCode") != 0 or not result.get("stdout"):
            return {"error": result.get("stderr", "Failed to read image from sandbox."), "description": ""}
        b64 = (result.get("stdout") or "").strip()
        return await anyio.to_thread.run_sync(
            lambda: _describe_with_openai(image_url=None, image_b64=b64, prompt=p.prompt)
        )
