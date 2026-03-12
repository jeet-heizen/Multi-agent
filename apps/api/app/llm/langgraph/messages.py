from __future__ import annotations

import base64
import json
import logging
from collections.abc import Sequence
from pathlib import Path

from langchain_core.messages import HumanMessage

from app.api.routes.uploads import ALLOWED_IMAGE_TYPES, get_upload_path

_log = logging.getLogger(__name__)


def _parse_metadata(raw: object) -> dict:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else {}
        except (json.JSONDecodeError, TypeError):
            return {}
    return {}


def _build_image_block(path: Path, mime: str) -> dict | None:
    try:
        data = path.read_bytes()
        b64 = base64.b64encode(data).decode("ascii")
        return {
            "type": "image_url",
            "image_url": {"url": f"data:{mime};base64,{b64}"},
        }
    except Exception:
        _log.warning("Failed to read image attachment: %s", path, exc_info=True)
        return None


def _read_text_file(path: Path) -> str | None:
    try:
        return path.read_text(errors="replace")[:10_000]
    except Exception:
        _log.warning("Failed to read text attachment: %s", path, exc_info=True)
        return None


def _build_attachment_blocks(
    attachments: list[dict], user_id: str
) -> tuple[list[dict], list[str]]:
    """Build LLM content blocks from attachment metadata.

    Returns (image_blocks, text_snippets).
    """
    image_blocks: list[dict] = []
    text_snippets: list[str] = []

    for att in attachments:
        att_id = att.get("id", "")
        mime = att.get("mimeType", "")
        filename = att.get("filename", "file")
        file_path = get_upload_path(user_id, att_id)
        if file_path is None:
            continue

        if mime in ALLOWED_IMAGE_TYPES:
            block = _build_image_block(file_path, mime)
            if block:
                image_blocks.append(block)
        elif mime == "application/pdf":
            text = _extract_pdf_text(file_path)
            if text:
                text_snippets.append(f"[Attached PDF: {filename}]\n{text}")
        else:
            text = _read_text_file(file_path)
            if text:
                text_snippets.append(f"[Attached file: {filename}]\n{text}")

    return image_blocks, text_snippets


def _extract_pdf_text(path: Path) -> str | None:
    """Best-effort PDF text extraction. Returns None on failure."""
    try:
        import fitz  # PyMuPDF

        doc = fitz.open(str(path))
        pages = []
        for page in doc:
            pages.append(page.get_text())
        doc.close()
        return "\n".join(pages)[:15_000]
    except ImportError:
        _log.debug("PyMuPDF not installed; skipping PDF text extraction")
        return f"[PDF file: {path.name} — text extraction unavailable]"
    except Exception:
        _log.warning("Failed to extract PDF text: %s", path, exc_info=True)
        return None


def history_to_langgraph_messages(
    history: Sequence[object], *, user_id: str | None = None
) -> list:
    messages: list = []
    for m in history:
        if not hasattr(m, "role") or not hasattr(m, "content"):
            continue
        role = getattr(m, "role")
        content = getattr(m, "content")
        if not isinstance(role, str) or not isinstance(content, str):
            continue
        if role not in {"user", "assistant"}:
            continue

        if role == "user" and user_id:
            meta = _parse_metadata(getattr(m, "metadata", None))
            attachments = meta.get("attachments", [])
            if attachments:
                image_blocks, text_snippets = _build_attachment_blocks(
                    attachments, user_id
                )
                content_blocks: list[dict] = []
                combined_text = content
                if text_snippets:
                    combined_text = "\n\n".join(text_snippets) + "\n\n" + content
                content_blocks.append({"type": "text", "text": combined_text})
                content_blocks.extend(image_blocks)
                messages.append(HumanMessage(content=content_blocks))
                continue

        messages.append({"role": role, "content": content})
    return messages


def extract_last_assistant_text(result: object) -> str | None:
    if not isinstance(result, dict):
        return None
    msgs = result.get("messages")
    if not isinstance(msgs, list) or not msgs:
        return None
    for item in reversed(msgs):
        if isinstance(item, dict):
            role = item.get("role")
            content = item.get("content")
            if role == "assistant" and isinstance(content, str) and content.strip():
                return content
        else:
            if hasattr(item, "type") and hasattr(item, "content"):
                typ = getattr(item, "type")
                content = getattr(item, "content")
                if typ == "ai" and isinstance(content, str) and content.strip():
                    return content
    return None
