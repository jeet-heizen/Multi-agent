"""Sanitize workflow feedback to remove PII before persisting."""
from __future__ import annotations

import re
from typing import Any


def _redact_pii(text: str, max_len: int = 500) -> str:
    """Redact common PII patterns and truncate."""
    if not text or not isinstance(text, str):
        return ""
    out = text
    # URLs
    out = re.sub(r"https?://[^\s'\"<>]+", "[URL]", out)
    # Emails
    out = re.sub(
        r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+",
        "[EMAIL]",
        out,
    )
    # Bearer tokens
    out = re.sub(r"Bearer\s+[A-Za-z0-9\-_.]+", "[BEARER_TOKEN]", out)
    # API key patterns
    out = re.sub(
        r'api[_-]?key["\']?\s*[:=]\s*["\']?[A-Za-z0-9\-_]+',
        "[API_KEY]",
        out,
        flags=re.IGNORECASE,
    )
    return out[:max_len].strip()


def sanitize_issues(issues: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return PII-free issue records for storage."""
    sanitized: list[dict[str, Any]] = []
    for iss in issues:
        entry: dict[str, Any] = {
            "issue_type": iss.get("issue_type", "unknown"),
            "node_type": iss.get("node_type", "unknown"),
            "node_label": (iss.get("node_label") or "")[:100],
            "error_type": iss.get("error_type"),
        }
        et = str(entry.get("error_type") or "")
        if "auth" in et.lower() or "401" in et or "403" in et:
            entry["error_category"] = "auth"
        elif "http" in et.lower() or "connection" in et.lower():
            entry["error_category"] = "api"
        elif "key" in et.lower() or "attribute" in et.lower():
            entry["error_category"] = "config"
        else:
            entry["error_category"] = "unknown" if et else None
        sanitized.append(entry)
    return sanitized


def sanitize_text(text: str | None, max_len: int = 300) -> str:
    """Redact PII and truncate."""
    if not text:
        return ""
    return _redact_pii(str(text), max_len=max_len)
