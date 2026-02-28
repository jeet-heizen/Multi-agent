from __future__ import annotations

import base64
import json

from dataclasses import dataclass
from pydantic import BaseModel

from app.tools.dynamic.schema_to_model import build_input_model_from_schema
from app.tools.types import ToolContext
from app.tools.dynamic.user_tool_webhook import UserToolInput
from app.services.sandbox_service import ensure_sandbox, exec_in_sandbox


@dataclass(frozen=True)
class UserToolScriptTool:
    """Dynamic tool that runs a user-defined script with declared input params as JSON on stdin."""

    name: str
    description: str
    script_body: str
    script_language: str
    parameters_schema: dict

    def __post_init__(self) -> None:
        model = build_input_model_from_schema(
            self.parameters_schema or {},
            model_name=f"Script_{self.name}",
        )
        object.__setattr__(self, "_input_model", model)

    @property
    def input_model(self) -> type[BaseModel]:
        return getattr(self, "_input_model", UserToolInput)

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        # Use declared params as JSON on stdin (exclude None). Fallback: UserToolInput.arguments
        if isinstance(payload, UserToolInput):
            args = payload.arguments
        else:
            args = {k: v for k, v in payload.model_dump(by_alias=True).items() if v is not None}
        args_json = json.dumps(args)
        script_b64 = base64.b64encode(self.script_body.encode("utf-8")).decode("ascii")
        args_b64 = base64.b64encode(args_json.encode("utf-8")).decode("ascii")

        await ensure_sandbox(ctx.user_id)
        if (self.script_language or "python3").lower() in ("python3", "python"):
            command = (
                "echo \"$SCRIPT_B64\" | base64 -d > /workspace/_ut.py && "
                "echo \"$ARGS_B64\" | base64 -d | python3 /workspace/_ut.py"
            )
        else:
            command = (
                "echo \"$SCRIPT_B64\" | base64 -d > /workspace/_ut.sh && "
                "chmod +x /workspace/_ut.sh && echo \"$ARGS_B64\" | base64 -d | /workspace/_ut.sh"
            )
        env = [f"SCRIPT_B64={script_b64}", f"ARGS_B64={args_b64}"]
        result = await exec_in_sandbox(ctx.user_id, command, env=env)
        exit_code = result.get("exitCode", -1)
        stdout = (result.get("stdout") or "").strip()
        stderr = result.get("stderr") or ""
        if exit_code != 0:
            return {
                "error": f"Script exited with code {exit_code}",
                "stdout": stdout[:2000],
                "stderr": stderr[:2000],
            }
        try:
            out = json.loads(stdout) if stdout else {}
        except json.JSONDecodeError:
            out = {"output": stdout}
        return {"result": out}
