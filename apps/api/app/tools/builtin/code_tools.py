from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from typing import Any, cast

from pydantic import BaseModel, Field

from app.services.sandbox_service import ensure_sandbox, exec_in_sandbox
from app.tools.types import ToolContext


class CodeExecuteInput(BaseModel):
    code: str = Field(min_length=1, max_length=50000, description="Code to execute.")
    language: str = Field(pattern="^(python|javascript)$", description="Language: python or javascript.")
    timeout: int = Field(default=60, ge=1, le=600, description="Execution timeout in seconds (max 10 minutes).")


@dataclass(frozen=True)
class CodeExecuteTool:
    name: str = "code_execute"
    description: str = (
        "Execute Python or JavaScript code in a sandbox. Returns stdout, stderr, exit code, "
        "and optional result. Use for data analysis, scripting, or quick computations."
    )
    input_model: type[BaseModel] = CodeExecuteInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(CodeExecuteInput, payload)
        await ensure_sandbox(ctx.user_id)
        b64 = base64.b64encode(p.code.encode("utf-8")).decode("ascii")
        if p.language == "python":
            cmd = f"echo '{b64}' | base64 -d > /workspace/_ce.py && python3 /workspace/_ce.py"
        else:
            cmd = f"echo '{b64}' | base64 -d > /workspace/_ce.mjs && node /workspace/_ce.mjs"
        result = await exec_in_sandbox(ctx.user_id, cmd, timeout=p.timeout)
        stdout = result.get("stdout", "")
        stderr = result.get("stderr", "")
        exit_code = result.get("exitCode", -1)
        # Try to parse last line of stdout as JSON for "result"
        result_value: Any = None
        if stdout and exit_code == 0:
            lines = stdout.strip().splitlines()
            if lines:
                try:
                    result_value = json.loads(lines[-1])
                except Exception:
                    pass
        failed = exit_code != 0 or result.get("timedOut", False)
        return {
            "stdout": stdout,
            "stderr": stderr,
            "exitCode": exit_code,
            "result": result_value,
            "timedOut": result.get("timedOut", False),
            "status": "failed" if failed else "completed",
            **({"error": stderr or f"Process exited with code {exit_code}"} if failed else {}),
        }
