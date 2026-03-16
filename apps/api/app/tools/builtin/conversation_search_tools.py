from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import cast

from pydantic import BaseModel, Field

from app.db.client import prisma
from app.services.conversation_index_service import search_conversation_messages
from app.tools.types import ToolContext


class ConversationSearchInput(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    topK: int = Field(default=5, ge=1, le=20)
    agentId: str | None = Field(default=None, description="Filter by a specific agent ID")
    channel: str | None = Field(default=None, description="Filter by channel: web, telegram, discord, etc.")
    since: str | None = Field(default=None, description="ISO 8601 date string to filter messages after this date, e.g. 2025-01-01")
    until: str | None = Field(default=None, description="ISO 8601 date string to filter messages before this date")


def _parse_ts(value: str | None) -> float | None:
    if value is None:
        return None
    try:
        return datetime.fromisoformat(value).replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return None


@dataclass(frozen=True)
class ConversationSearchTool:
    name: str = "conversation_search"
    description: str = (
        "Semantic search over all past conversation messages for the current user. "
        "Use this to recall what was discussed about a topic across any past conversation. "
        "Returns relevant message excerpts with surrounding context (up to 2 messages before and after the match)."
    )
    input_model: type[BaseModel] = ConversationSearchInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(ConversationSearchInput, payload)

        hits = await search_conversation_messages(
            user_id=ctx.user_id,
            query=p.query,
            limit=p.topK,
            agent_id=p.agentId or None,
            channel=p.channel or None,
            since_ts=_parse_ts(p.since),
            until_ts=_parse_ts(p.until),
        )

        if not hits:
            return {"results": [], "total": 0}

        results = []
        for hit in hits:
            conversation_id = hit.get("conversationId", "")
            matched_ts = hit.get("createdAt_ts")
            window = []

            if conversation_id and matched_ts is not None:
                # Fetch surrounding messages (2 before and 2 after) from MongoDB
                try:
                    all_msgs = await prisma.message.find_many(
                        where={"conversationId": conversation_id},
                        order={"createdAt": "asc"},
                    )
                    # Find the matched message index by timestamp proximity
                    matched_idx = None
                    for i, msg in enumerate(all_msgs):
                        msg_ts = msg.createdAt.timestamp() if msg.createdAt else 0
                        if abs(msg_ts - matched_ts) < 2:  # within 2 seconds
                            matched_idx = i
                            break

                    if matched_idx is not None:
                        start = max(0, matched_idx - 2)
                        end = min(len(all_msgs), matched_idx + 3)
                        for msg in all_msgs[start:end]:
                            window.append({
                                "role": msg.role,
                                "content": msg.content,
                                "at": msg.createdAt.isoformat() if msg.createdAt else None,
                            })
                    else:
                        # Fallback: just show the matched message content
                        window.append({
                            "role": hit.get("role", ""),
                            "content": hit.get("content_preview", ""),
                            "at": None,
                        })
                except Exception:
                    window.append({
                        "role": hit.get("role", ""),
                        "content": hit.get("content_preview", ""),
                        "at": None,
                    })

            results.append({
                "conversationId": conversation_id,
                "conversationTitle": hit.get("conversation_title", ""),
                "agentId": hit.get("agentId", ""),
                "channel": hit.get("channel", ""),
                "matchedAt": datetime.fromtimestamp(matched_ts, tz=timezone.utc).isoformat() if matched_ts else None,
                "score": hit.get("score", 0.0),
                "window": window,
            })

        return {"results": results, "total": len(results)}
