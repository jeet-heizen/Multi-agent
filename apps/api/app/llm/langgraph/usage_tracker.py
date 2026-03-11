from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler


@dataclass(frozen=True)
class UsageTotals:
    provider: str
    model: str
    input_tokens: int
    output_tokens: int
    total_tokens: int


def _as_int(value: object) -> int:
    try:
        return int(value)  # type: ignore[arg-type]
    except Exception:
        return 0


def _extract_usage_from_dict(d: dict[str, Any]) -> tuple[int, int, int]:
    # Common shapes:
    # - {prompt_tokens, completion_tokens, total_tokens}
    # - {input_tokens, output_tokens, total_tokens}
    prompt = d.get("prompt_tokens", d.get("input_tokens", 0))
    completion = d.get("completion_tokens", d.get("output_tokens", 0))
    total = d.get("total_tokens", 0)
    prompt_i = _as_int(prompt)
    completion_i = _as_int(completion)
    total_i = _as_int(total) or (prompt_i + completion_i)
    return prompt_i, completion_i, total_i


def _extract_usage(obj: object) -> tuple[int, int, int]:
    """Best-effort extraction of (prompt, completion, total) tokens."""
    if obj is None:
        return 0, 0, 0

    if isinstance(obj, dict):
        # Some SDKs nest under token_usage or usage
        if "token_usage" in obj and isinstance(obj["token_usage"], dict):
            return _extract_usage_from_dict(obj["token_usage"])
        if "usage" in obj and isinstance(obj["usage"], dict):
            return _extract_usage_from_dict(obj["usage"])
        return _extract_usage_from_dict(obj)

    # ChatResult (langchain_core.outputs.ChatResult) has llm_output + generations
    llm_output = getattr(obj, "llm_output", None)
    if isinstance(llm_output, dict):
        p, c, t = _extract_usage(llm_output)
        if t:
            return p, c, t

    # AIMessage may carry usage_metadata
    usage_meta = getattr(obj, "usage_metadata", None)
    if isinstance(usage_meta, dict):
        # LangChain standard keys are input_tokens/output_tokens/total_tokens
        return _extract_usage_from_dict(usage_meta)

    # Try to walk to the final message: result.generations[0][0].message
    generations = getattr(obj, "generations", None)
    try:
        if generations and isinstance(generations, list):
            first = generations[0]
            if isinstance(first, list) and first:
                gen0 = first[0]
                msg = getattr(gen0, "message", None)
                if msg is not None:
                    return _extract_usage(msg)
    except Exception:
        pass

    return 0, 0, 0


class _TokenUsageCallback(BaseCallbackHandler):
    def __init__(self, *, provider: str, model: str, parent: "RunUsageTracker"):
        self._provider = provider
        self._model = model
        self._parent = parent

    def on_chat_model_end(self, result: object, **kwargs: Any) -> Any:  # noqa: ANN401
        p, c, t = _extract_usage(result)
        if t:
            self._parent._add(self._provider, self._model, p, c, t)

    def on_llm_end(self, response: object, **kwargs: Any) -> Any:  # noqa: ANN401
        p, c, t = _extract_usage(response)
        if t:
            self._parent._add(self._provider, self._model, p, c, t)


class RunUsageTracker:
    """Accumulates token usage across multiple model invocations in a single run."""

    def __init__(self) -> None:
        self._entries: list[UsageTotals] = []

    def handler(self, *, provider: str, model: str) -> BaseCallbackHandler:
        return _TokenUsageCallback(provider=provider, model=model, parent=self)

    def _add(
        self, provider: str, model: str, input_tokens: int, output_tokens: int, total_tokens: int
    ) -> None:
        self._entries.append(
            UsageTotals(
                provider=provider,
                model=model,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                total_tokens=total_tokens,
            )
        )

    def grouped(self) -> dict[tuple[str, str], UsageTotals]:
        acc: dict[tuple[str, str], UsageTotals] = {}
        for e in self._entries:
            key = (e.provider, e.model)
            if key not in acc:
                acc[key] = e
            else:
                prev = acc[key]
                acc[key] = UsageTotals(
                    provider=e.provider,
                    model=e.model,
                    input_tokens=prev.input_tokens + e.input_tokens,
                    output_tokens=prev.output_tokens + e.output_tokens,
                    total_tokens=prev.total_tokens + e.total_tokens,
                )
        return acc

    def total_tokens(self) -> int:
        return sum(e.total_tokens for e in self._entries)
