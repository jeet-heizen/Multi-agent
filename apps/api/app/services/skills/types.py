from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TypedDict


class OpenClawRequires(TypedDict, total=False):
    bins: list[str]
    anyBins: list[str]
    env: list[str]
    config: list[str]


class OpenClawMetadata(TypedDict, total=False):
    requires: OpenClawRequires
    primaryEnv: str
    os: list[str]
    always: bool


@dataclass(frozen=True)
class ParsedSkill:
    name: str
    description: str
    body: str
    dir_path: Path
    location: str  # "bundled" | "user"
    enabled: bool

    user_invocable: bool
    disable_model_invocation: bool
    command_dispatch: str | None
    command_tool: str | None
    command_arg_mode: str | None

    openclaw: OpenClawMetadata

