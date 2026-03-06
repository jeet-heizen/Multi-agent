"""Markdown-to-Telegram-HTML conversion and message chunking utilities.

Kept in a standalone module to avoid circular imports between
tools and services.
"""
from __future__ import annotations

import re

from telegram.constants import MessageLimit

_TG_MAX = MessageLimit.MAX_TEXT_LENGTH  # 4096

# Telegram HTML only allows these tags. Anything else causes a parse error.
_ALLOWED_TAGS = {"b", "i", "u", "s", "code", "pre", "a"}


def md_to_telegram_html(text: str) -> str:
    """Convert standard Markdown to Telegram-compatible HTML.

    Telegram HTML supports: <b>, <i>, <u>, <s>, <code>, <pre>, <a href>.
    No <br>, <p>, <h1> etc. — use newlines for line breaks.

    Uses a two-pass approach:
    1. Convert fenced code blocks (``` ... ```) to <pre> tags first
    2. Apply inline formatting via regex on non-code lines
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

    output = "\n".join(result)

    # Safety: validate that all opened tags are properly closed.
    # If not, fall back to a simpler conversion.
    if not _validate_telegram_html(output):
        return _safe_fallback(text)

    return output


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
    """Convert inline markdown to Telegram HTML using regex.

    Process inline code first (to protect its contents), then bold,
    italic, strikethrough, and links.
    """
    # Step 1: Extract inline code spans to protect them
    segments: list[str] = []
    code_placeholders: dict[str, str] = {}
    placeholder_idx = 0

    def _replace_code(m: re.Match) -> str:
        nonlocal placeholder_idx
        key = f"\x00CODE{placeholder_idx}\x00"
        placeholder_idx += 1
        code_placeholders[key] = f"<code>{_escape_html(m.group(1))}</code>"
        return key

    # Match backtick-delimited code (non-greedy, single backtick only)
    text = re.sub(r"`([^`]+)`", _replace_code, text)

    # Step 2: Escape HTML in the remaining text (not inside code spans)
    parts = re.split(r"(\x00CODE\d+\x00)", text)
    escaped_parts = []
    for part in parts:
        if part in code_placeholders:
            escaped_parts.append(part)
        else:
            escaped_parts.append(_escape_html(part))
    text = "".join(escaped_parts)

    # Step 3: Convert markdown links [text](url)
    text = re.sub(
        r"\[([^\]]+)\]\(([^)]+)\)",
        lambda m: f'<a href="{m.group(2)}">{m.group(1)}</a>',
        text,
    )

    # Step 4: Bold **text** (non-greedy)
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)

    # Step 5: Italic *text* (but not ** which is bold)
    text = re.sub(r"(?<!\*)\*([^*]+?)\*(?!\*)", r"<i>\1</i>", text)

    # Step 6: Strikethrough ~~text~~
    text = re.sub(r"~~(.+?)~~", r"<s>\1</s>", text)

    # Step 7: Restore code placeholders
    for key, value in code_placeholders.items():
        text = text.replace(key, value)

    return text


def _validate_telegram_html(html: str) -> bool:
    """Check that all Telegram HTML tags are properly opened and closed."""
    # Find all tags
    tag_pattern = re.compile(r"<(/?)(\w+)(?:\s[^>]*)?>")
    stack: list[str] = []

    for m in tag_pattern.finditer(html):
        is_close = m.group(1) == "/"
        tag_name = m.group(2).lower()

        if tag_name not in _ALLOWED_TAGS:
            return False

        if is_close:
            if not stack or stack[-1] != tag_name:
                return False
            stack.pop()
        else:
            stack.append(tag_name)

    return len(stack) == 0


def _safe_fallback(text: str) -> str:
    """Minimal safe conversion: only escape HTML and convert headings/rules.

    Used when the full converter produces invalid HTML.
    """
    lines = text.split("\n")
    result: list[str] = []
    in_code_block = False
    code_block_lines: list[str] = []

    for line in lines:
        if line.strip().startswith("```"):
            if not in_code_block:
                in_code_block = True
                code_block_lines = []
                continue
            else:
                in_code_block = False
                code_content = _escape_html("\n".join(code_block_lines))
                result.append(f"<pre>{code_content}</pre>")
                continue

        if in_code_block:
            code_block_lines.append(line)
            continue

        # Headings → bold
        heading_match = re.match(r"^(#{1,6})\s+(.+)$", line)
        if heading_match:
            result.append(f"<b>{_escape_html(heading_match.group(2))}</b>")
            continue

        # Horizontal rules
        if re.match(r"^---+$", line.strip()):
            result.append("———")
            continue

        # Simple bold only (safest conversion)
        escaped = _escape_html(line)
        escaped = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escaped)
        result.append(escaped)

    if in_code_block and code_block_lines:
        code_content = _escape_html("\n".join(code_block_lines))
        result.append(f"<pre>{code_content}</pre>")

    return "\n".join(result)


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
