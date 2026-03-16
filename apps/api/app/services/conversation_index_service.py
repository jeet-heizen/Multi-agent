from __future__ import annotations

import logging
import uuid
from datetime import datetime
from functools import lru_cache

import openai
from qdrant_client import AsyncQdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    FilterSelector,
    MatchValue,
    PayloadSchemaType,
    PointStruct,
    Range,
    VectorParams,
)

from app.core.settings import settings

logger = logging.getLogger(__name__)

_VECTOR_SIZE = 1536
_EMBED_MODEL = "text-embedding-3-small"
_NAMESPACE = uuid.NAMESPACE_URL
_collection_ready = False


class ConvIndexUnavailableError(Exception):
    """Raised when Qdrant is unreachable for conversation indexing."""
    pass


@lru_cache(maxsize=1)
def _get_client() -> AsyncQdrantClient:
    return AsyncQdrantClient(
        host=settings.QDRANT_HOST,
        port=settings.QDRANT_PORT,
        check_compatibility=False,
    )


async def _ensure_collection() -> None:
    global _collection_ready
    if _collection_ready:
        return

    client = _get_client()
    collection_name = settings.QDRANT_CONV_COLLECTION
    try:
        collections = await client.get_collections()
        existing = {c.name for c in collections.collections}
        if collection_name not in existing:
            await client.create_collection(
                collection_name=collection_name,
                vectors_config=VectorParams(size=_VECTOR_SIZE, distance=Distance.COSINE),
            )
            for field, schema_type in [
                ("userId", PayloadSchemaType.KEYWORD),
                ("conversationId", PayloadSchemaType.KEYWORD),
                ("agentId", PayloadSchemaType.KEYWORD),
                ("role", PayloadSchemaType.KEYWORD),
                ("channel", PayloadSchemaType.KEYWORD),
                ("createdAt_ts", PayloadSchemaType.FLOAT),
            ]:
                await client.create_payload_index(
                    collection_name=collection_name,
                    field_name=field,
                    field_schema=schema_type,
                )
    except Exception as exc:
        msg = str(exc)
        if "already exists" not in msg.lower():
            _check_connection_error(exc)
            raise
    _collection_ready = True


def _check_connection_error(exc: BaseException) -> None:
    msg = str(exc)
    if "Connection refused" in msg or "ECONNREFUSED" in msg or "Errno 61" in msg:
        raise ConvIndexUnavailableError(
            "Conversation index unavailable: Qdrant is not running."
        ) from exc


def _point_id(message_id: str) -> str:
    return str(uuid.uuid5(_NAMESPACE, message_id))


async def _embed(text: str) -> list[float]:
    if settings.OPENAI_API_KEY is None:
        raise ConvIndexUnavailableError("OPENAI_API_KEY must be set for conversation indexing")
    aclient = openai.AsyncOpenAI(api_key=settings.OPENAI_API_KEY, base_url=settings.OPENAI_BASE_URL)
    # Truncate to avoid exceeding model token limit (~8k tokens ≈ 32k chars)
    truncated = text[:32000]
    resp = await aclient.embeddings.create(model=_EMBED_MODEL, input=truncated)
    return resp.data[0].embedding


async def index_message(
    *,
    message_id: str,
    content: str,
    role: str,
    conversation_id: str,
    user_id: str,
    agent_id: str | None,
    channel: str,
    created_at: datetime,
    title: str | None,
) -> None:
    try:
        await _ensure_collection()
        vector = await _embed(content)
        client = _get_client()
        point = PointStruct(
            id=_point_id(message_id),
            vector=vector,
            payload={
                "userId": user_id,
                "messageId": message_id,
                "conversationId": conversation_id,
                "agentId": agent_id or "",
                "role": role,
                "channel": channel,
                "createdAt_ts": created_at.timestamp(),
                "content_preview": content[:500],
                "conversation_title": title or "",
            },
        )
        await client.upsert(collection_name=settings.QDRANT_CONV_COLLECTION, points=[point])
    except ConvIndexUnavailableError:
        logger.warning("conv_index: skipped indexing message %s — Qdrant unavailable", message_id)
    except Exception as exc:
        _check_connection_error(exc)
        logger.warning("conv_index: failed to index message %s: %s", message_id, exc)


async def search_conversation_messages(
    *,
    user_id: str,
    query: str,
    limit: int = 5,
    agent_id: str | None = None,
    channel: str | None = None,
    since_ts: float | None = None,
    until_ts: float | None = None,
) -> list[dict]:
    try:
        await _ensure_collection()
        vector = await _embed(query)
        client = _get_client()

        must: list = [FieldCondition(key="userId", match=MatchValue(value=user_id))]
        if agent_id:
            must.append(FieldCondition(key="agentId", match=MatchValue(value=agent_id)))
        if channel:
            must.append(FieldCondition(key="channel", match=MatchValue(value=channel)))
        if since_ts is not None or until_ts is not None:
            must.append(FieldCondition(key="createdAt_ts", range=Range(gte=since_ts, lte=until_ts)))

        response = await client.query_points(
            collection_name=settings.QDRANT_CONV_COLLECTION,
            query=vector,
            query_filter=Filter(must=must),
            limit=limit,
            with_payload=True,
        )
        return [{"score": r.score, **(r.payload or {})} for r in response.points]
    except ConvIndexUnavailableError:
        logger.warning("conv_index: search skipped — Qdrant unavailable")
        return []
    except Exception as exc:
        _check_connection_error(exc)
        logger.warning("conv_index: search failed: %s", exc)
        return []


async def delete_conversation_from_index(*, conversation_id: str) -> None:
    try:
        client = _get_client()
        await client.delete(
            collection_name=settings.QDRANT_CONV_COLLECTION,
            points_selector=FilterSelector(
                filter=Filter(
                    must=[FieldCondition(key="conversationId", match=MatchValue(value=conversation_id))]
                )
            ),
        )
    except ConvIndexUnavailableError:
        logger.warning("conv_index: delete skipped — Qdrant unavailable")
    except Exception as exc:
        _check_connection_error(exc)
        logger.warning("conv_index: failed to delete conversation %s from index: %s", conversation_id, exc)
