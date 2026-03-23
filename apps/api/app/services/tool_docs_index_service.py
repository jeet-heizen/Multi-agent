"""Tool Documentation RAG Index Service.

On every startup, checks if TOOLS_DOCUMENTATION.md has changed (via MD5 hash).
If changed, re-chunks the file per tool, creates OpenAI embeddings, and stores
them in MongoDB (ToolDocChunk / ToolDocMeta models).

Provides `search_tool_docs()` for RAG retrieval during workflow building.
"""

from __future__ import annotations

import hashlib
import logging
import re
from pathlib import Path
from typing import Any

import numpy as np
import openai
from prisma import Json

from app.core.settings import settings

logger = logging.getLogger(__name__)

_EMBED_MODEL = "text-embedding-3-small"
_VECTOR_SIZE = 1536

# Path to the documentation file (repo root)
_DOCS_PATH = Path(__file__).resolve().parents[4] / "TOOLS_DOCUMENTATION.md"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _md5(content: str) -> str:
    return hashlib.md5(content.encode()).hexdigest()


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    """Compute cosine similarity between two vectors."""
    a_arr = np.array(a, dtype=np.float32)
    b_arr = np.array(b, dtype=np.float32)
    dot = np.dot(a_arr, b_arr)
    norm = np.linalg.norm(a_arr) * np.linalg.norm(b_arr)
    if norm == 0:
        return 0.0
    return float(dot / norm)


async def _embed_texts(texts: list[str]) -> list[list[float]]:
    """Embed a batch of texts using OpenAI embeddings API."""
    if not settings.OPENAI_API_KEY:
        raise RuntimeError("OPENAI_API_KEY required for tool doc embeddings")

    client = openai.AsyncOpenAI(
        api_key=settings.OPENAI_API_KEY,
        base_url=settings.OPENAI_BASE_URL,
    )

    # OpenAI allows up to 2048 inputs per call; our chunks are ~80, so single call
    # Truncate each text to stay within token limits
    truncated = [t[:16000] for t in texts]
    resp = await client.embeddings.create(model=_EMBED_MODEL, input=truncated)
    return [item.embedding for item in resp.data]


async def _embed_single(text: str) -> list[float]:
    """Embed a single text string."""
    results = await _embed_texts([text])
    return results[0]


# ---------------------------------------------------------------------------
# Chunking — splits TOOLS_DOCUMENTATION.md into per-tool chunks
# ---------------------------------------------------------------------------

def _parse_tool_chunks(content: str) -> list[dict[str, str]]:
    """Parse the documentation into chunks, one per tool (#### `tool_name`).

    Each chunk includes the category heading (### ...) for context.
    Returns list of {"tool_name": ..., "heading": ..., "content": ...}
    """
    lines = content.split("\n")
    chunks: list[dict[str, str]] = []
    current_category = ""
    current_tool: dict[str, str] | None = None

    for line in lines:
        # Track category headings (### ...)
        if line.startswith("### ") and not line.startswith("#### "):
            current_category = line.lstrip("# ").strip()
            continue

        # Detect tool heading (#### `tool_name`)
        tool_match = re.match(r"^####\s+`(\w+)`", line)
        if tool_match:
            # Save previous tool chunk
            if current_tool:
                chunks.append(current_tool)

            tool_name = tool_match.group(1)
            current_tool = {
                "tool_name": tool_name,
                "heading": f"{current_category} > {tool_name}",
                "content": f"Category: {current_category}\n{line}\n",
            }
            continue

        # Accumulate content into current tool chunk
        if current_tool is not None:
            # Stop accumulating if we hit a major section (## ...)
            if line.startswith("## ") and not line.startswith("### ") and not line.startswith("#### "):
                chunks.append(current_tool)
                current_tool = None
            else:
                current_tool["content"] += line + "\n"

    # Don't forget the last chunk
    if current_tool:
        chunks.append(current_tool)

    return chunks


# ---------------------------------------------------------------------------
# Indexing — called on startup
# ---------------------------------------------------------------------------

async def check_and_reindex_tool_docs() -> None:
    """Check if TOOLS_DOCUMENTATION.md changed and re-index if needed.

    Safe to call on every startup — returns immediately if hash matches.
    """
    from app.db.client import prisma

    if not _DOCS_PATH.exists():
        logger.warning("tool_docs_index: %s not found, skipping indexing", _DOCS_PATH)
        return

    if not settings.OPENAI_API_KEY:
        logger.warning("tool_docs_index: OPENAI_API_KEY not set, skipping indexing")
        return

    content = _DOCS_PATH.read_text(encoding="utf-8")
    current_hash = _md5(content)

    # Check stored hash
    meta = await prisma.tooldocmeta.find_first(where={"key": "tools_doc_hash"})
    if meta and meta.hash == current_hash:
        logger.info(
            "tool_docs_index: TOOLS_DOCUMENTATION.md unchanged (%d chunks cached), skipping",
            meta.chunkCount,
        )
        return

    logger.info("tool_docs_index: TOOLS_DOCUMENTATION.md changed — re-indexing…")

    # Parse into chunks
    chunks = _parse_tool_chunks(content)
    if not chunks:
        logger.warning("tool_docs_index: no tool chunks found in documentation")
        return

    # Generate embeddings in batch
    texts = [c["content"] for c in chunks]
    try:
        embeddings = await _embed_texts(texts)
    except Exception as exc:
        logger.error("tool_docs_index: embedding generation failed: %s", exc)
        return

    # Clear old chunks and insert new ones
    await prisma.tooldocchunk.delete_many()

    for chunk, embedding in zip(chunks, embeddings):
        await prisma.tooldocchunk.create(
            data={
                "toolName": chunk["tool_name"],
                "heading": chunk["heading"],
                "content": chunk["content"],
                "embedding": Json(embedding),
            }
        )

    # Upsert the meta record
    if meta:
        await prisma.tooldocmeta.update(
            where={"id": meta.id},
            data={"hash": current_hash, "chunkCount": len(chunks)},
        )
    else:
        await prisma.tooldocmeta.create(
            data={
                "key": "tools_doc_hash",
                "hash": current_hash,
                "chunkCount": len(chunks),
            }
        )

    logger.info("tool_docs_index: indexed %d tool doc chunks", len(chunks))


# ---------------------------------------------------------------------------
# RAG Search — used during workflow building
# ---------------------------------------------------------------------------

async def search_tool_docs(
    query: str,
    *,
    tool_names: list[str] | None = None,
    limit: int = 5,
) -> list[dict[str, Any]]:
    """Semantic search over tool documentation chunks.

    Args:
        query: Natural language query describing what tools/capabilities are needed.
        tool_names: Optional list of tool names to restrict search to.
        limit: Max number of results to return.

    Returns:
        List of dicts with keys: tool_name, heading, content, score
    """
    from app.db.client import prisma

    if not settings.OPENAI_API_KEY:
        logger.warning("tool_docs_search: OPENAI_API_KEY not set")
        return []

    # Get query embedding
    try:
        query_embedding = await _embed_single(query)
    except Exception as exc:
        logger.warning("tool_docs_search: embedding failed: %s", exc)
        return []

    # Fetch all chunks (or filtered by tool names)
    where: dict[str, Any] = {}
    if tool_names:
        where["toolName"] = {"in": tool_names}

    all_chunks = await prisma.tooldocchunk.find_many(where=where if where else None)

    if not all_chunks:
        return []

    # Compute cosine similarity for each chunk
    scored: list[dict[str, Any]] = []
    for chunk in all_chunks:
        chunk_embedding = chunk.embedding  # type: ignore[union-attr]
        if not isinstance(chunk_embedding, list):
            continue

        score = _cosine_similarity(query_embedding, chunk_embedding)
        scored.append({
            "tool_name": chunk.toolName,
            "heading": chunk.heading,
            "content": chunk.content,
            "score": score,
        })

    # Sort by score descending and return top results
    scored.sort(key=lambda x: x["score"], reverse=True)
    return scored[:limit]


async def get_tool_docs_for_names(tool_names: list[str]) -> dict[str, str]:
    """Fetch exact documentation for specific tool names.

    Returns a dict mapping tool_name -> documentation content.
    Useful when you already know which tools you need docs for.
    """
    from app.db.client import prisma

    if not tool_names:
        return {}

    chunks = await prisma.tooldocchunk.find_many(
        where={"toolName": {"in": tool_names}},
    )

    return {chunk.toolName: chunk.content for chunk in chunks}
