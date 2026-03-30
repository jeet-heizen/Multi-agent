from __future__ import annotations

from dataclasses import dataclass
import time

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
        from app.services.execution_logger import execution_logger

        url = f"{self._base_url}/chat/completions"
        headers = {"Authorization": f"Bearer {self._api_key}"}

        payload: dict[str, object] = {"model": self._model, "messages": messages}
        if tools is not None:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        start = time.monotonic()
        prompt_span = await execution_logger.log(
            event_type="PROMPT_INPUT",
            content={
                "provider": "openai",
                "model": self._model,
                "messages": messages,
                "tools": tools,
            },
        )

        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(url, json=payload, headers=headers)
            if resp.status_code >= 400:
                await execution_logger.log(
                    event_type="ERROR",
                    parent_span_id=prompt_span or None,
                    duration_ms=int((time.monotonic() - start) * 1000),
                    content={
                        "error": f"LLM request failed ({resp.status_code})",
                        "errorType": "LLMError",
                        "context": {"provider": "openai", "model": self._model},
                    },
                )
                raise LLMError(f"LLM request failed ({resp.status_code})")
            data = resp.json()
            if not isinstance(data, dict):
                await execution_logger.log(
                    event_type="ERROR",
                    parent_span_id=prompt_span or None,
                    duration_ms=int((time.monotonic() - start) * 1000),
                    content={
                        "error": "Invalid LLM response",
                        "errorType": "LLMError",
                        "context": {"provider": "openai", "model": self._model},
                    },
                )
                raise LLMError("Invalid LLM response")

            # Best-effort extraction
            finish_reason = None
            try:
                choices = data.get("choices")
                if isinstance(choices, list) and choices:
                    c0 = choices[0]
                    if isinstance(c0, dict):
                        finish_reason = c0.get("finish_reason")
            except Exception:
                finish_reason = None

            usage = data.get("usage") if isinstance(data.get("usage"), dict) else None
            await execution_logger.log(
                event_type="LLM_OUTPUT",
                parent_span_id=prompt_span or None,
                duration_ms=int((time.monotonic() - start) * 1000),
                content={
                    "provider": "openai",
                    "model": self._model,
                    "finishReason": finish_reason,
                    "usage": usage,
                    "response": data,
                },
            )
            return data
