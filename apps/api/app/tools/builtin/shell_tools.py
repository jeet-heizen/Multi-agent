from __future__ import annotations

from dataclasses import dataclass
from typing import cast

from pydantic import BaseModel, Field

from app.services.sandbox_service import ensure_sandbox, exec_in_sandbox
from app.tools.types import ToolContext


class ShellExecInput(BaseModel):
    command: str = Field(min_length=1, max_length=4000, description="The shell command to execute.")
    timeout: int = Field(default=60, ge=1, le=300, description="Timeout in seconds.")


@dataclass(frozen=True)
class ShellExecTool:
    name: str = "shell_exec"
    description: str = (
        "Execute a shell command in a sandboxed environment. "
        "The sandbox is a persistent Ubuntu container with python3, node, git, curl, "
        "and common dev tools pre-installed. Files persist across commands in /workspace."
    )
    input_model: type[BaseModel] = ShellExecInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(ShellExecInput, payload)
        await ensure_sandbox(ctx.user_id)
        return await exec_in_sandbox(ctx.user_id, p.command, timeout=p.timeout)
