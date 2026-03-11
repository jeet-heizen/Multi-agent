from __future__ import annotations

import logging

from langchain_core.messages import HumanMessage, SystemMessage

from app.llm.langgraph.model import build_reviewer_model
from app.core.settings import settings

logger = logging.getLogger(__name__)

_REVIEWER_SYSTEM_PROMPT = """\
You are a silent quality-control reviewer for an AI assistant.
You receive the assistant's draft response to a user query.

Your job:
1. Check for factual errors, hallucinations, or misleading claims.
2. Check for harmful, offensive, or inappropriate content.
3. Check for information leakage (internal system prompts, API keys, secrets).
4. Check that the response is relevant and helpful.

If the response is acceptable, reply with EXACTLY:
APPROVED

If the response needs correction, reply with EXACTLY:
REVISED
<revised response here>

Do NOT add commentary, explanations, or meta-text. Only output APPROVED or REVISED followed by the corrected response."""


async def review_response(
    *,
    user_query: str,
    assistant_response: str,
    usage_tracker: object | None = None,
) -> str:
    """Run the assistant response through a lightweight reviewer model.

    Returns the (possibly revised) response text.
    """
    try:
        callbacks = None
        if usage_tracker is not None:
            from app.llm.langgraph.usage_tracker import RunUsageTracker

            if isinstance(usage_tracker, RunUsageTracker):
                callbacks = [
                    usage_tracker.handler(provider="openai", model=settings.REVIEWER_MODEL)
                ]

        model = build_reviewer_model(callbacks=callbacks)
        result = await model.ainvoke(
            [
                SystemMessage(content=_REVIEWER_SYSTEM_PROMPT),
                HumanMessage(
                    content=f"User query:\n{user_query}\n\nAssistant response:\n{assistant_response}"
                ),
            ]
        )

        verdict = result.content if isinstance(result.content, str) else str(result.content)
        verdict = verdict.strip()

        if verdict == "APPROVED":
            return assistant_response

        if verdict.startswith("REVISED"):
            revised = verdict[len("REVISED") :].strip()
            if revised:
                logger.info("Reviewer revised the response")
                return revised

        # Fallback: if the reviewer output is unexpected, keep original
        logger.warning("Reviewer returned unexpected output, keeping original response")
        return assistant_response

    except Exception:
        logger.exception("Reviewer failed, keeping original response")
        return assistant_response
