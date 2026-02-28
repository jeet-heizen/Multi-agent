from __future__ import annotations

from app.tools.builtin.agents_tools import AgentsCreateTool, AgentsListTool, AgentsUpdateTool
from app.tools.builtin.cron_tools import CronCreateTool, CronDeleteTool, CronListTool
from app.tools.builtin.memory_tools import MemoryAddTool, MemoryDeleteTool, MemorySearchTool
from app.tools.builtin.secrets_tools import SecretsHasTool
from app.tools.builtin.shell_tools import ShellExecTool
from app.tools.builtin.skills_tools import SkillsInvokeCommandTool, SkillsListTool, SkillsLoadTool, SkillsReadResourceTool
from app.tools.builtin.web_tools import WebScrapeTool, WebSearchTool
from app.tools.registry import ToolRegistry


def _builtin_tool_instances() -> list:
    base_registry = ToolRegistry(
        tools=[
            AgentsListTool(),
            AgentsCreateTool(),
            AgentsUpdateTool(),
            SkillsListTool(),
            SkillsLoadTool(),
            SkillsReadResourceTool(),
            MemoryAddTool(),
            MemorySearchTool(),
            MemoryDeleteTool(),
            SecretsHasTool(),
            ShellExecTool(),
            WebSearchTool(),
            WebScrapeTool(),
            CronCreateTool(),
            CronListTool(),
            CronDeleteTool(),
        ]
    )
    invoke = SkillsInvokeCommandTool(registry=base_registry)
    return [*base_registry.list_tools(), invoke]


def get_builtin_tool_names() -> set[str]:
    return {t.name for t in _builtin_tool_instances()}


def build_tool_registry(*, allowed_tool_names: set[str] | None = None) -> ToolRegistry:
    tools = _builtin_tool_instances()
    if allowed_tool_names is None:
        return ToolRegistry(tools=tools)
    return ToolRegistry(tools=[t for t in tools if t.name in allowed_tool_names])

