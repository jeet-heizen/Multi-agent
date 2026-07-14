from __future__ import annotations

from dataclasses import dataclass

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.language_models import BaseChatModel

from app.core.settings import settings


class LangGraphModelError(Exception):
    pass


# Supported providers and their available models.
# This is the single source of truth — consumed by the /agents/providers endpoint
# and the frontend model selector.
PROVIDER_MODELS: dict[str, list[str]] = {
    "openai": ["gpt-4o", "gpt-4o-mini", "gpt-4-turbo", "gpt-3.5-turbo"],
    "anthropic": ["claude-opus-4-6", "claude-sonnet-4-6", "claude-haiku-4-5-20251001"],
    "google": ["gemini-2.0-flash", "gemini-1.5-pro", "gemini-1.5-flash"],
    "moonshot": ["moonshot-v1-8k", "moonshot-v1-32k", "moonshot-v1-128k"],
}

# Maps provider name → secret key name users must store in Settings → Secrets.
KEY_NAME_FOR_PROVIDER: dict[str, str] = {
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "google": "GOOGLE_API_KEY",
    "moonshot": "MOONSHOT_API_KEY",
}


@dataclass(frozen=True)
class ModelConfig:
    """Carries per-agent provider/model selection from the DB record to the builder."""

    provider: str
    model: str
    api_key: str  # pre-decrypted by the caller


# Extended-thinking / reasoning token budgets per effort level (Anthropic).
_ANTHROPIC_THINKING_BUDGET: dict[str, int] = {
    "minimal": 1024,
    "low": 1024,
    "medium": 4096,
    "high": 8192,
}

# OpenAI model families that are reasoning-capable (accept the `reasoning_effort` param).
_OPENAI_REASONING_PREFIXES = ("o1", "o3", "o4", "gpt-5")


def _openai_reasoning_effort(model: str, requested: str | None) -> str | None:
    """Compute the effective `reasoning_effort` for an OpenAI chat-completions request.

    Reasoning models (e.g. gpt-5.6-terra) apply a non-"none" default reasoning effort,
    and OpenAI's /v1/chat/completions API rejects function tools whenever reasoning is
    active ("Function tools with reasoning_effort are not supported ... set reasoning_effort
    to 'none'"). Since nearly every agent binds tools, we must send "none" explicitly by
    default and only turn reasoning on for callers that opt in AND bind no tools.

    - Reasoning model: use the requested level, or "none" when nothing is requested.
    - Non-reasoning model (gpt-4o, *-chat, etc.): return None so the param is omitted
      entirely (sending it would be an unsupported-parameter error).
    """
    m = (model or "").lower()
    is_reasoning = m.startswith(_OPENAI_REASONING_PREFIXES) and "chat" not in m
    if not is_reasoning:
        return None
    return requested or "none"


def build_chat_model(
    *,
    streaming: bool,
    config: ModelConfig | None = None,
    callbacks: list[BaseCallbackHandler] | None = None,
    reasoning_effort: str | None = None,
) -> BaseChatModel:
    """
    Build a LangChain chat model.

    When `config` is None (agent has no provider/model set), falls back to the
    environment-configured OpenAI defaults — preserving existing behavior.

    When `config` is provided, constructs the appropriate provider-specific model.

    `reasoning_effort` enables extended thinking / reasoning when set to one of
    "minimal" | "low" | "medium" | "high". OpenAI-family models receive it as the
    `reasoning_effort` request param; Anthropic models receive an equivalent
    extended-thinking budget. Leave as None to preserve default (no thinking).
    """
    if config is None:
        # Default: environment-configured OpenAI
        if settings.OPENAI_API_KEY is None or settings.OPENAI_MODEL is None:
            raise LangGraphModelError("OPENAI_API_KEY and OPENAI_MODEL must be set")
        from langchain_openai import ChatOpenAI

        model_kwargs: dict[str, object] = {}
        if streaming:
            # OpenAI usage metadata is not included in streaming by default.
            # Enable it so callbacks can extract token usage and we can log costs.
            model_kwargs["stream_options"] = {"include_usage": True}

        # `reasoning_effort` is a first-class ChatOpenAI field — pass it directly, NOT
        # via model_kwargs (that collides with the known field and raises at init).
        # For gpt-5 reasoning models langchain_openai drops the unsupported temperature.
        # Default to "none" on reasoning models so function tools keep working; the
        # tool-less workflow-builder calls opt into a real level.
        return ChatOpenAI(
            api_key=settings.OPENAI_API_KEY,
            model=settings.OPENAI_MODEL,
            base_url=settings.OPENAI_BASE_URL,
            streaming=streaming,
            temperature=0.1,
            reasoning_effort=_openai_reasoning_effort(settings.OPENAI_MODEL, reasoning_effort),
            callbacks=callbacks,
            model_kwargs=model_kwargs,
        )

    provider = config.provider
    model = config.model
    api_key = config.api_key

    if provider == "openai":
        from langchain_openai import ChatOpenAI

        model_kwargs: dict[str, object] = {}
        if streaming:
            model_kwargs["stream_options"] = {"include_usage": True}

        # Pass reasoning_effort as a first-class field (see note in the config=None branch).
        return ChatOpenAI(
            api_key=api_key,
            model=model,
            streaming=streaming,
            temperature=0.1,
            reasoning_effort=_openai_reasoning_effort(model, reasoning_effort),
            callbacks=callbacks,
            model_kwargs=model_kwargs,
        )

    if provider == "anthropic":
        from langchain_anthropic import ChatAnthropic

        anthropic_kwargs: dict[str, object] = {}
        if reasoning_effort:
            budget = _ANTHROPIC_THINKING_BUDGET.get(reasoning_effort, 4096)
            anthropic_kwargs["thinking"] = {"type": "enabled", "budget_tokens": budget}

        return ChatAnthropic(
            api_key=api_key,
            model_name=model,
            streaming=streaming,
            # Extended thinking requires temperature=1; otherwise keep it low/deterministic.
            temperature=1.0 if reasoning_effort else 0.1,
            callbacks=callbacks,
            **anthropic_kwargs,
        )

    if provider == "google":
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(
            google_api_key=api_key,
            model=model,
            streaming=streaming,
            temperature=0.1,
            callbacks=callbacks,
        )

    if provider == "moonshot":
        # Moonshot uses the OpenAI-compatible API
        from langchain_openai import ChatOpenAI

        model_kwargs: dict[str, object] = {}
        if streaming:
            # Best-effort: Moonshot is OpenAI-compatible; usage-in-stream support may vary.
            model_kwargs["stream_options"] = {"include_usage": True}

        return ChatOpenAI(
            api_key=api_key,
            model=model,
            base_url="https://api.moonshot.cn/v1",
            streaming=streaming,
            temperature=0.1,
            callbacks=callbacks,
            model_kwargs=model_kwargs,
        )

    raise LangGraphModelError(f"Unknown provider: {provider!r}")


def build_reviewer_model(*, callbacks: list[BaseCallbackHandler] | None = None) -> BaseChatModel:
    if settings.OPENAI_API_KEY is None:
        raise LangGraphModelError("OPENAI_API_KEY must be set")
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(
        api_key=settings.OPENAI_API_KEY,
        model=settings.REVIEWER_MODEL,
        base_url=settings.OPENAI_BASE_URL,
        streaming=False,
        callbacks=callbacks,
    )


def resolve_provider_model(*, config: ModelConfig | None) -> tuple[str, str]:
    """Return the effective provider+model for a given ModelConfig (or env defaults)."""
    if config is None:
        return "openai", settings.OPENAI_MODEL or "unknown"
    return config.provider, config.model
