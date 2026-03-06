"""Markdown-to-Telegram-HTML conversion and message chunking utilities.

Kept in a standalone module to avoid circular imports between
tools and services.
"""
from __future__ import annotations

import re

from telegram.constants import MessageLimit

_TG_MAX = MessageLimit.MAX_TEXT_LENGTH  # 4096


def md_to_telegram_html(text: str) -> str:
    """Convert standard Markdown to Telegram-compatible HTML.

    Telegram HTML supports: <b>, <i>, <u>, <s>, <code>, <pre>, <a href>.
    No <br>, <p>, <h1> etc. — use newlines for line breaks.
    """
    lines = text.split("\n")
    result: list[str] = []
    in_code_block = False
    code_block_lines: list[str] = []
    code_lang = ""

    for line in lines:
        # Handle fenced code blocks
        if line.strip().startswith("```"):
            if not in_code_block:
                in_code_block = True
                code_lang = line.strip()[3:].strip()
                code_block_lines = []
                continue
            else:
                in_code_block = False
                code_content = _escape_html("\n".join(code_block_lines))
                if code_lang:
                    result.append(
                        f'<pre><code class="language-{_escape_html(code_lang)}">'
                        f"{code_content}</code></pre>"
                    )
                else:
                    result.append(f"<pre>{code_content}</pre>")
                continue

        if in_code_block:
            code_block_lines.append(line)
            continue

        line = _convert_inline(line)
        result.append(line)

    # Handle unclosed code block
    if in_code_block and code_block_lines:
        code_content = _escape_html("\n".join(code_block_lines))
        result.append(f"<pre>{code_content}</pre>")

    return "\n".join(result)


def _escape_html(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _convert_inline(line: str) -> str:
    heading_match = re.match(r"^(#{1,6})\s+(.+)$", line)
    if heading_match:
        content = _convert_inline_formatting(heading_match.group(2))
        return f"<b>{content}</b>"

    if re.match(r"^---+$", line.strip()):
        return "———"

    return _convert_inline_formatting(line)


def _convert_inline_formatting(text: str) -> str:
    result: list[str] = []
    i = 0
    n = len(text)

    while i < n:
        # Inline code
        if text[i] == "`" and text[i : i + 3] != "```":
            end = text.find("`", i + 1)
            if end != -1:
                result.append(f"<code>{_escape_html(text[i + 1 : end])}</code>")
                i = end + 1
                continue

        # Links
        if text[i] == "[":
            m = re.match(r"\[([^\]]+)\]\(([^)]+)\)", text[i:])
            if m:
                link_text = _escape_html(m.group(1))
                url = m.group(2)
                result.append(f'<a href="{url}">{link_text}</a>')
                i += m.end()
                continue

        # Bold **text**
        if text[i : i + 2] == "**":
            end = text.find("**", i + 2)
            if end != -1:
                inner = _convert_inline_formatting(text[i + 2 : end])
                result.append(f"<b>{inner}</b>")
                i = end + 2
                continue

        # Italic *text*
        if text[i] == "*" and (i + 1 < n and text[i + 1] != "*"):
            end = text.find("*", i + 1)
            if end != -1 and (end + 1 >= n or text[end + 1] != "*"):
                inner = _convert_inline_formatting(text[i + 1 : end])
                result.append(f"<i>{inner}</i>")
                i = end + 1
                continue

        # Strikethrough ~~text~~
        if text[i : i + 2] == "~~":
            end = text.find("~~", i + 2)
            if end != -1:
                inner = _convert_inline_formatting(text[i + 2 : end])
                result.append(f"<s>{inner}</s>")
                i = end + 2
                continue

        # Escape HTML chars in plain text
        if text[i] in ("&", "<", ">"):
            result.append(_escape_html(text[i]))
        else:
            result.append(text[i])
        i += 1

    return "".join(result)


def chunk_message(text: str, limit: int = _TG_MAX) -> list[str]:
    """Split text into chunks that fit Telegram's message limit."""
    if len(text) <= limit:
        return [text]

    chunks: list[str] = []
    while text:
        if len(text) <= limit:
            chunks.append(text)
            break
        split_at = text.rfind("\n", 0, limit)
        if split_at == -1:
            split_at = text.rfind(" ", 0, limit)
        if split_at == -1:
            split_at = limit
        chunks.append(text[:split_at])
        text = text[split_at:].lstrip("\n")
    return chunks
