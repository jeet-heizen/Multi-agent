from __future__ import annotations

import re
import time

from prisma.models import UserTool as PrismaUserTool

from app.db.client import prisma


class UserToolError(Exception):
    pass


# Short-lived cache of a user's full tool set. During a single chat turn the
# registry is built once per agent (~10×), each previously issuing its own
# "user tools by name" query for the same user. Fetching the full set once and
# filtering in memory collapses those to one query. The TTL is tiny (intra-turn
# dedup) and every write invalidates the user's entry, so there's no staleness.
_USER_TOOLS_TTL = 3.0
_user_tools_cache: dict[str, tuple[float, list[PrismaUserTool]]] = {}


def _invalidate_user_tools(user_id: str) -> None:
    _user_tools_cache.pop(user_id, None)


async def _all_user_tools_cached(user_id: str) -> list[PrismaUserTool]:
    hit = _user_tools_cache.get(user_id)
    if hit is not None and (time.time() - hit[0]) < _USER_TOOLS_TTL:
        return hit[1]
    rows = await prisma.usertool.find_many(where={"userId": user_id}, order={"createdAt": "desc"})
    _user_tools_cache[user_id] = (time.time(), rows)
    return rows


_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")


def _validate_name(name: str) -> None:
    if not _NAME_PATTERN.match(name):
        raise UserToolError("name must start with a lowercase letter and contain only lowercase letters, digits, and underscores")
    from app.tools.factory import get_builtin_tool_names

    builtin = get_builtin_tool_names()
    if name in builtin:
        raise UserToolError(f"name '{name}' is reserved for a built-in tool")


async def list_user_tools(*, user_id: str) -> list[PrismaUserTool]:
    return await prisma.usertool.find_many(
        where={"userId": user_id},
        order={"createdAt": "desc"},
    )


async def get_user_tool(*, user_id: str, tool_id: str) -> PrismaUserTool | None:
    return await prisma.usertool.find_first(
        where={"id": tool_id, "userId": user_id},
    )


async def create_user_tool(
    *,
    user_id: str,
    name: str,
    description: str,
    parameters_schema: dict,
    implementation_type: str,
    webhook_url: str | None = None,
    webhook_method: str | None = None,
    webhook_headers: dict | None = None,
    script_body: str | None = None,
    script_language: str | None = None,
) -> PrismaUserTool:
    _validate_name(name)
    if implementation_type == "webhook" and not (webhook_url and webhook_url.strip()):
        raise UserToolError("webhookUrl is required when implementationType is 'webhook'")
    if implementation_type == "script" and not (script_body and script_body.strip()):
        raise UserToolError("scriptBody is required when implementationType is 'script'")

    _invalidate_user_tools(user_id)
    return await prisma.usertool.create(
        data={
            "userId": user_id,
            "name": name.strip(),
            "description": description.strip(),
            "parametersSchema": parameters_schema,
            "implementationType": implementation_type,
            "webhookUrl": webhook_url.strip() if webhook_url else None,
            "webhookMethod": (webhook_method or "POST").strip() or "POST",
            "webhookHeaders": webhook_headers if webhook_headers else None,
            "scriptBody": script_body.strip() if script_body else None,
            "scriptLanguage": script_language.strip() if script_language else None,
        }
    )


async def update_user_tool(
    *,
    user_id: str,
    tool_id: str,
    name: str | None = None,
    description: str | None = None,
    parameters_schema: dict | None = None,
    implementation_type: str | None = None,
    webhook_url: str | None = None,
    webhook_method: str | None = None,
    webhook_headers: dict | None = None,
    script_body: str | None = None,
    script_language: str | None = None,
) -> PrismaUserTool | None:
    existing = await get_user_tool(user_id=user_id, tool_id=tool_id)
    if existing is None:
        return None

    if name is not None:
        _validate_name(name)
        name = name.strip()
    if description is not None:
        description = description.strip()
    if webhook_url is not None and webhook_url.strip() == "":
        webhook_url = None
    if script_body is not None and script_body.strip() == "":
        script_body = None

    effective_type = implementation_type or existing.implementationType
    if effective_type == "webhook":
        url = webhook_url if webhook_url is not None else existing.webhookUrl
        if not url or not url.strip():
            raise UserToolError("webhookUrl is required when implementationType is 'webhook'")
    if effective_type == "script":
        body = script_body if script_body is not None else existing.scriptBody
        if not body or not body.strip():
            raise UserToolError("scriptBody is required when implementationType is 'script'")

    data: dict[str, object] = {}
    if name is not None:
        data["name"] = name
    if description is not None:
        data["description"] = description
    if parameters_schema is not None:
        data["parametersSchema"] = parameters_schema
    if implementation_type is not None:
        data["implementationType"] = implementation_type
    if webhook_url is not None:
        data["webhookUrl"] = webhook_url
    if webhook_method is not None:
        data["webhookMethod"] = webhook_method.strip() or "POST"
    if webhook_headers is not None:
        data["webhookHeaders"] = webhook_headers
    if script_body is not None:
        data["scriptBody"] = script_body
    if script_language is not None:
        data["scriptLanguage"] = script_language.strip() if script_language else None

    if not data:
        return existing

    _invalidate_user_tools(user_id)
    return await prisma.usertool.update(
        where={"id": tool_id},
        data=data,
    )


async def delete_user_tool(*, user_id: str, tool_id: str) -> bool:
    existing = await get_user_tool(user_id=user_id, tool_id=tool_id)
    if existing is None:
        return False
    _invalidate_user_tools(user_id)
    await prisma.usertool.delete(where={"id": tool_id})
    return True


async def get_user_tools_by_names(*, user_id: str, names: set[str]) -> list[PrismaUserTool]:
    if not names:
        return []
    return [t for t in await _all_user_tools_cached(user_id) if t.name in names]
