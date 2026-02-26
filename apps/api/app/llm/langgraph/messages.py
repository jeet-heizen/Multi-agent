from __future__ import annotations

from collections.abc import Sequence


def history_to_langgraph_messages(history: Sequence[object]) -> list[dict[str, str]]:
    messages: list[dict[str, str]] = []
    for m in history:
        if not hasattr(m, "role") or not hasattr(m, "content"):
            continue
        role = getattr(m, "role")
        content = getattr(m, "content")
        if not isinstance(role, str) or not isinstance(content, str):
            continue
        if role not in {"user", "assistant"}:
            continue
        messages.append({"role": role, "content": content})
    return messages


def extract_last_assistant_text(result: object) -> str | None:
    if not isinstance(result, dict):
        return None
    msgs = result.get("messages")
    if not isinstance(msgs, list) or not msgs:
        return None
    for item in reversed(msgs):
        if isinstance(item, dict):
            role = item.get("role")
            content = item.get("content")
            if role == "assistant" and isinstance(content, str) and content.strip():
                return content
        else:
            if hasattr(item, "type") and hasattr(item, "content"):
                typ = getattr(item, "type")
                content = getattr(item, "content")
                if typ == "ai" and isinstance(content, str) and content.strip():
                    return content
    return None

