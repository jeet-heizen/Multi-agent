from __future__ import annotations

from langchain_openai import ChatOpenAI

from app.core.settings import settings


class LangGraphModelError(Exception):
    pass


def build_chat_model(*, streaming: bool) -> ChatOpenAI:
    if settings.OPENAI_API_KEY is None or settings.OPENAI_MODEL is None:
        raise LangGraphModelError("OPENAI_API_KEY and OPENAI_MODEL must be set")

    return ChatOpenAI(
        api_key=settings.OPENAI_API_KEY,
        model=settings.OPENAI_MODEL,
        base_url=settings.OPENAI_BASE_URL,
        streaming=streaming,
    )


def build_reviewer_model() -> ChatOpenAI:
    if settings.OPENAI_API_KEY is None:
        raise LangGraphModelError("OPENAI_API_KEY must be set")

    return ChatOpenAI(
        api_key=settings.OPENAI_API_KEY,
        model=settings.REVIEWER_MODEL,
        base_url=settings.OPENAI_BASE_URL,
        streaming=False,
    )

