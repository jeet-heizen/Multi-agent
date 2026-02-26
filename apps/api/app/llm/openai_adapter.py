from __future__ import annotations

from dataclasses import dataclass

import httpx

from app.core.settings import settings


class LLMError(Exception):
    pass


@dataclass(frozen=True)
class OpenAIChatMessage:
    role: str
    content: str | None = None
    name: str | None = None
    tool_call_id: str | None = None
    tool_calls: list[dict[str, object]] | None = None


class OpenAIAdapter:
    def __init__(self) -> None:
        if settings.OPENAI_API_KEY is None or settings.OPENAI_MODEL is None:
            raise LLMError("OPENAI_API_KEY and OPENAI_MODEL must be set")

        self._api_key = settings.OPENAI_API_KEY
        self._base_url = settings.OPENAI_BASE_URL.rstrip("/")
        self._model = settings.OPENAI_MODEL

    async def chat_completion(
        self,
        *,
        messages: list[dict[str, object]],
        tools: list[dict[str, object]] | None,
    ) -> dict[str, object]:
        url = f"{self._base_url}/chat/completions"
        headers = {"Authorization": f"Bearer {self._api_key}"}

        payload: dict[str, object] = {"model": self._model, "messages": messages}
        if tools is not None:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(url, json=payload, headers=headers)
            if resp.status_code >= 400:
                raise LLMError(f"LLM request failed ({resp.status_code})")
            data = resp.json()
            if not isinstance(data, dict):
                raise LLMError("Invalid LLM response")
            return data

