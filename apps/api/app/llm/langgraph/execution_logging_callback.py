from __future__ import annotations

import time
from typing import Any


try:
    from langchain_core.callbacks import BaseCallbackHandler
except Exception:  # pragma: no cover
    # Keep import-safe for minimal environments.
    class BaseCallbackHandler:  # type: ignore[no-redef]
        pass


def execution_logging_enabled() -> bool:
    """Whether per-LLM-call execution logging should run.

    Off by default (saves per-turn DB writes + verbose logs); auto-on when the
    self-improving sandbox is enabled, which consumes these spans.
    """
    try:
        from app.core.settings import settings

        return bool(settings.EXECUTION_LOGGING_ENABLED or settings.SELF_IMPROVING_SANDBOX)
    except Exception:
        return False


def _safe_serialize(obj: object) -> object:
    if obj is None:
        return None
    if isinstance(obj, (str, int, float, bool)):
        return obj
    if isinstance(obj, (list, dict)):
        return obj
    if hasattr(obj, "model_dump"):
        try:
            return getattr(obj, "model_dump")()
        except Exception:
            pass
    if hasattr(obj, "dict"):
        try:
            return getattr(obj, "dict")()
        except Exception:
            pass
    if hasattr(obj, "to_dict"):
        try:
            return getattr(obj, "to_dict")()
        except Exception:
            pass
    return str(obj)


class ExecutionLoggingCallback(BaseCallbackHandler):
    def __init__(self, *, provider: str, model: str) -> None:
        self._provider = provider
        self._model = model
        self._prompt_span_by_run_id: dict[str, str] = {}
        self._start_by_run_id: dict[str, float] = {}
        self._streaming_started: set[str] = set()

    def on_chat_model_start(self, serialized: Any, messages: Any, **kwargs: Any) -> Any:  # noqa: ANN401
        import logging
        from uuid import uuid4

        from app.services.execution_logger import execution_logger

        logger = logging.getLogger("execution_logging")

        try:
            # Use provided run_id or generate a temporary one for this call
            run_id = str(kwargs.get("run_id") or "") or f"temp-{uuid4().hex[:8]}"

            # If we already have a pending prompt for this run_id, it means the previous LLM call
            # didn't fire on_chat_model_end (common in streaming). Emit a synthetic LLM_OUTPUT now.
            if run_id in self._prompt_span_by_run_id:
                old_prompt_span = self._prompt_span_by_run_id.pop(run_id, None)
                old_start = self._start_by_run_id.pop(run_id, None)
                duration_ms = int((time.monotonic() - old_start) * 1000) if old_start else None
                logger.warning(
                    "EXECUTION_CALLBACK: previous call didn't END, emitting synthetic LLM_OUTPUT"
                )
                out_span = execution_logger.log_sync(
                    event_type="LLM_OUTPUT",
                    parent_span_id=old_prompt_span or None,
                    duration_ms=duration_ms,
                    content={
                        "provider": self._provider,
                        "model": self._model,
                        "response": {"synthetic": "previous call did not fire on_chat_model_end"},
                    },
                )
                if out_span:
                    execution_logger.set_parent_span_id_sync(out_span)

            self._start_by_run_id[run_id] = time.monotonic()
            span = execution_logger.log_sync(
                event_type="PROMPT_INPUT",
                content={
                    "provider": self._provider,
                    "model": self._model,
                    "messages": _safe_serialize(messages),
                },
            )
            if span:
                self._prompt_span_by_run_id[run_id] = span
                logger.warning("EXECUTION_CALLBACK logged PROMPT_INPUT span=%s", span)
            else:
                logger.warning("EXECUTION_CALLBACK log_sync returned empty span (no context set?)")
        except Exception as e:
            logger.exception("EXECUTION_CALLBACK on_chat_model_start error: %s", e)

        return None

    # Some providers/models emit LLM callbacks (not chat-model callbacks), especially in streaming.
    def on_llm_start(self, serialized: Any, prompts: Any, **kwargs: Any) -> Any:  # noqa: ANN401
        import logging
        from uuid import uuid4

        from app.services.execution_logger import execution_logger

        logger = logging.getLogger("execution_logging")

        try:
            # Use provided run_id or generate a temporary one for this call
            run_id = str(kwargs.get("run_id") or "") or f"temp-{uuid4().hex[:8]}"

            self._start_by_run_id[run_id] = time.monotonic()
            span = execution_logger.log_sync(
                event_type="PROMPT_INPUT",
                content={
                    "provider": self._provider,
                    "model": self._model,
                    "prompts": _safe_serialize(prompts),
                },
            )
            if span:
                self._prompt_span_by_run_id[run_id] = span
                logger.warning("EXECUTION_CALLBACK on_llm_start logged PROMPT_INPUT span=%s", span)
            else:
                logger.warning("EXECUTION_CALLBACK on_llm_start log_sync returned empty span")
        except Exception as e:
            logger.exception("EXECUTION_CALLBACK on_llm_start error: %s", e)

        return None

    def on_chat_model_end(self, result: Any, **kwargs: Any) -> Any:  # noqa: ANN401
        import logging
        from uuid import uuid4

        from app.services.execution_logger import execution_logger

        logger = logging.getLogger("execution_logging")

        try:
            # Use provided run_id or generate a temporary one for this call
            run_id = str(kwargs.get("run_id") or "") or f"temp-{uuid4().hex[:8]}"

            start = self._start_by_run_id.pop(run_id, None)
            duration_ms = int((time.monotonic() - start) * 1000) if start is not None else None

            prompt_span = self._prompt_span_by_run_id.pop(run_id, None)
            logger.warning("EXECUTION_CALLBACK on_chat_model_end prompt_span=%s", prompt_span)
            out_span = execution_logger.log_sync(
                event_type="LLM_OUTPUT",
                parent_span_id=prompt_span or None,
                duration_ms=duration_ms,
                content={
                    "provider": self._provider,
                    "model": self._model,
                    "response": _safe_serialize(result),
                },
            )
            logger.warning(
                "EXECUTION_CALLBACK on_chat_model_end logged LLM_OUTPUT span=%s", out_span
            )

            # Attach subsequent tool calls to this model output by default.
            if out_span:
                execution_logger.set_parent_span_id_sync(out_span)
        except Exception as e:
            logger.exception("EXECUTION_CALLBACK on_chat_model_end error: %s", e)

        return None

    def on_llm_end(self, response: Any, **kwargs: Any) -> Any:  # noqa: ANN401
        import logging
        from uuid import uuid4

        from app.services.execution_logger import execution_logger

        logger = logging.getLogger("execution_logging")

        try:
            # Use provided run_id or generate a temporary one for this call
            run_id = str(kwargs.get("run_id") or "") or f"temp-{uuid4().hex[:8]}"

            start = self._start_by_run_id.pop(run_id, None)
            duration_ms = int((time.monotonic() - start) * 1000) if start is not None else None

            prompt_span = self._prompt_span_by_run_id.pop(run_id, None)
            logger.warning("EXECUTION_CALLBACK on_llm_end prompt_span=%s", prompt_span)
            out_span = execution_logger.log_sync(
                event_type="LLM_OUTPUT",
                parent_span_id=prompt_span or None,
                duration_ms=duration_ms,
                content={
                    "provider": self._provider,
                    "model": self._model,
                    "response": _safe_serialize(response),
                },
            )
            logger.warning("EXECUTION_CALLBACK on_llm_end logged LLM_OUTPUT span=%s", out_span)
            if out_span:
                execution_logger.set_parent_span_id_sync(out_span)
        except Exception as e:
            logger.exception("EXECUTION_CALLBACK on_llm_end error: %s", e)

        return None

    def on_chat_model_stream(self, token: Any, **kwargs: Any) -> Any:  # noqa: ANN401
        import logging

        logger = logging.getLogger("execution_logging")
        logger.warning("EXECUTION_CALLBACK on_chat_model_stream called (streaming mode)")

        # In streaming mode, END may never fire. Track streaming state and emit fake END when we see next START or at agent finish.
        # Just log - don't try to log individual tokens as that would be too much

        # If we see a token come through and we have a pending prompt, mark streaming started
        if run_id in self._prompt_span_by_run_id and run_id not in self._streaming_started:
            self._streaming_started.add(run_id)
            logger.warning("EXECUTION_CALLBACK streaming started for run_id=%s", run_id)

        return None

    def on_llm_error(self, error: BaseException, **kwargs: Any) -> Any:  # noqa: ANN401
        import logging
        from app.services.execution_logger import execution_logger

        logger = logging.getLogger("execution_logging")
        logger.warning("EXECUTION_CALLBACK on_llm_error called!")

        run_id = str(kwargs.get("run_id") or "")
        prompt_span = self._prompt_span_by_run_id.pop(run_id, None) if run_id else None
        execution_logger.log_sync(
            event_type="ERROR",
            parent_span_id=prompt_span or None,
            content={
                "error": str(error),
                "errorType": type(error).__name__,
                "context": {"provider": self._provider, "model": self._model},
            },
        )
        return None
