from __future__ import annotations

import base64
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from pydantic import BaseModel, Field

from app.services.sandbox_service import ensure_sandbox, exec_in_sandbox
from app.tools.types import ToolContext

MAX_FILE_SIZE = 1024 * 1024  # 1MB for writes
MAX_READ_LINES = 10_000


def _resolve_workspace_path(relative_path: str) -> str | None:
    """Resolve path relative to /workspace; return None if invalid (traversal, etc.)."""
    if not relative_path or relative_path.strip() != relative_path:
        return None
    p = Path(relative_path)
    if p.is_absolute() or ".." in p.parts or any(part == ".." for part in p.parts):
        return None
    # Normalize and ensure under workspace
    resolved = Path("/workspace") / p
    resolved = resolved.resolve()
    try:
        resolved.relative_to(Path("/workspace"))
    except ValueError:
        return None
    return str(resolved)


class FileReadInput(BaseModel):
    path: str = Field(min_length=1, max_length=500, description="Path relative to /workspace (e.g. 'src/main.py').")
    offset: int | None = Field(default=None, ge=0, description="Optional line offset (0-based) to start reading.")
    limit: int | None = Field(default=None, ge=1, le=100000, description="Optional max number of lines to return.")


class FileWriteInput(BaseModel):
    path: str = Field(min_length=1, max_length=500, description="Path relative to /workspace.")
    content: str = Field(max_length=MAX_FILE_SIZE, description="Content to write (max 1MB).")
    mode: str = Field(default="overwrite", pattern="^(overwrite|append)$", description="overwrite or append.")


@dataclass(frozen=True)
class FileReadTool:
    name: str = "file_read"
    description: str = (
        "Read a text file from the sandbox workspace. Path is relative to /workspace. "
        "Returns content, line count, and whether output was truncated."
    )
    input_model: type[BaseModel] = FileReadInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(FileReadInput, payload)
        full_path = _resolve_workspace_path(p.path)
        if full_path is None:
            return {"error": "Invalid path: must be relative to /workspace and not contain '..'."}

        await ensure_sandbox(ctx.user_id)
        # Use head/tail/sed for offset/limit if needed; else plain cat
        if p.offset is not None or p.limit is not None:
            offset = p.offset or 0
            limit = p.limit or MAX_READ_LINES
            cmd = f"tail -n +{offset + 1} -- '{full_path}' | head -n {limit}"
        else:
            cmd = f"cat -- '{full_path}'"
        result = await exec_in_sandbox(ctx.user_id, cmd, timeout=30)
        if result.get("exitCode") != 0:
            return {"error": result.get("stderr", "Failed to read file."), "stdout": result.get("stdout", "")}

        content = result.get("stdout", "")
        line_count = len(content.splitlines()) if content else 0
        return {"content": content, "lines": line_count, "truncated": result.get("truncated", False)}


@dataclass(frozen=True)
class FileWriteTool:
    name: str = "file_write"
    description: str = (
        "Write or append text to a file in the sandbox workspace. Path is relative to /workspace. "
        "Content is limited to 1MB. Use mode 'overwrite' or 'append'."
    )
    input_model: type[BaseModel] = FileWriteInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(FileWriteInput, payload)
        full_path = _resolve_workspace_path(p.path)
        if full_path is None:
            return {"error": "Invalid path: must be relative to /workspace and not contain '..'."}

        await ensure_sandbox(ctx.user_id)
        b64 = base64.b64encode(p.content.encode("utf-8")).decode("ascii")
        if p.mode == "append":
            cmd = f"echo '{b64}' | base64 -d >> '{full_path}'"
        else:
            cmd = f"mkdir -p $(dirname '{full_path}') && echo '{b64}' | base64 -d > '{full_path}'"
        result = await exec_in_sandbox(ctx.user_id, cmd, timeout=30)
        if result.get("exitCode") != 0:
            return {"error": result.get("stderr", "Failed to write file.")}

        return {"path": p.path, "bytes_written": len(p.content.encode("utf-8"))}
