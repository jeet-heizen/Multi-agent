from __future__ import annotations

from dataclasses import dataclass
from typing import cast

from pydantic import BaseModel, Field

from app.services.secrets_service import has_secret
from app.tools.types import ToolContext


class SecretsHasInput(BaseModel):
    key: str = Field(min_length=1, max_length=200, pattern=r"^[A-Z0-9_]+$")


@dataclass(frozen=True)
class SecretsHasTool:
    name: str = "secrets_has"
    description: str = "Check whether the current user has a secret/env key set (does not reveal the value)."
    input_model: type[BaseModel] = SecretsHasInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(SecretsHasInput, payload)
        present = await has_secret(user_id=ctx.user_id, key=p.key)
        return {"key": p.key, "present": present}

