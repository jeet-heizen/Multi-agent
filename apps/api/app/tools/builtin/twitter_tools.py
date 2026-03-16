from __future__ import annotations

import re
from dataclasses import dataclass
from typing import cast

import httpx
from pydantic import BaseModel, Field

from app.core.settings import settings
from app.tools.types import ToolContext

_TWITTER_API_BASE = "https://api.twitter.com/2"

# Matches https://x.com/user/status/ID and https://twitter.com/user/status/ID
_TWEET_URL_RE = re.compile(
    r"https?://(?:www\.)?(?:twitter\.com|x\.com)/\w+/status/(\d+)"
)


def _extract_tweet_id(url: str) -> str | None:
    m = _TWEET_URL_RE.search(url)
    return m.group(1) if m else None


# ---------------------------------------------------------------------------
# Input model
# ---------------------------------------------------------------------------

class TwitterFetchTweetInput(BaseModel):
    tweet_url: str = Field(
        description=(
            "Full URL of the tweet to fetch, e.g. "
            "https://x.com/elonmusk/status/123456789"
        )
    )
    max_replies: int = Field(
        default=20,
        ge=1,
        le=100,
        description="Maximum number of replies to retrieve (1–100).",
    )


# ---------------------------------------------------------------------------
# Tool
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class TwitterFetchTweetTool:
    name: str = "twitter_fetch_tweet"
    description: str = (
        "Fetch a tweet and its top replies from X.com (Twitter) given a tweet URL. "
        "Returns the original tweet's text, author details, and engagement metrics, "
        "plus a list of replies ordered by recency. "
        "Handles deleted tweets, private accounts, and API rate limits gracefully."
    )
    input_model: type[BaseModel] = TwitterFetchTweetInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(TwitterFetchTweetInput, payload)

        bearer_token = settings.X_BEARER_TOKEN
        if not bearer_token:
            return {
                "error": (
                    "X API Bearer Token is not configured. "
                    "Set X_BEARER_TOKEN in your environment variables."
                )
            }

        tweet_id = _extract_tweet_id(p.tweet_url)
        if not tweet_id:
            return {
                "error": (
                    f"Could not extract a valid tweet ID from URL: {p.tweet_url!r}. "
                    "Expected format: https://x.com/<user>/status/<tweet_id>"
                )
            }

        headers = {
            "Authorization": f"Bearer {bearer_token}",
            "User-Agent": "MultiAgentBot/1.0",
        }

        async with httpx.AsyncClient(timeout=20) as client:
            original_tweet, fetch_error = await _fetch_tweet(client, headers, tweet_id)
            if fetch_error:
                return {"error": fetch_error}

            conversation_id = str(original_tweet.get("conversation_id") or tweet_id)
            replies, replies_error = await _fetch_replies(
                client, headers, conversation_id, tweet_id, p.max_replies
            )

        result: dict[str, object] = {
            "original_tweet": original_tweet,
            "replies": replies,
            "reply_count": len(replies),
        }
        if replies_error:
            result["replies_warning"] = replies_error

        return result


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------

async def _fetch_tweet(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    tweet_id: str,
) -> tuple[dict[str, object], str | None]:
    """Fetch a single tweet with author expansion and public metrics.

    For X Premium long tweets (>280 chars) the API truncates `data.text` by
    default. Requesting `note_tweet.fields=text` and including `note_tweet` in
    expansions causes the full body to appear in `data.note_tweet.text`, which
    we prefer over the truncated field when present.
    """
    params: dict[str, str | int] = {
        # note_tweet is a tweet field (not an expansion) — requesting it here
        # causes the API to inline the full long-tweet body in data.note_tweet.text
        "tweet.fields": "author_id,created_at,public_metrics,conversation_id,text,lang,note_tweet",
        "expansions": "author_id",
        "user.fields": "name,username,description,public_metrics,profile_image_url,verified",
    }
    try:
        resp = await client.get(
            f"{_TWITTER_API_BASE}/tweets/{tweet_id}",
            headers=headers,
            params=params,
        )
    except httpx.RequestError as exc:
        return {}, f"Network error while fetching tweet: {exc}"

    if resp.status_code == 401:
        return {}, "X API authentication failed — check that X_BEARER_TOKEN is valid."
    if resp.status_code == 403:
        return {}, "Access denied — the tweet may belong to a private or suspended account."
    if resp.status_code == 404:
        return {}, "Tweet not found — it may have been deleted or the ID is incorrect."
    if resp.status_code == 429:
        reset_ts = resp.headers.get("x-rate-limit-reset", "unknown")
        return {}, f"X API rate limit exceeded. Limit resets at Unix timestamp: {reset_ts}."
    if resp.status_code != 200:
        return {}, f"X API returned HTTP {resp.status_code}: {resp.text[:300]}"

    body = resp.json()

    # Surface API-level errors (e.g. suspended account reported as 200 + errors)
    if "errors" in body and "data" not in body:
        errs: list[dict] = body["errors"]
        msg = (errs[0].get("detail") or errs[0].get("title")) if errs else "Unknown API error"
        return {}, str(msg)

    tweet = body.get("data") or {}
    users_by_id: dict[str, dict] = {
        u["id"]: u
        for u in (body.get("includes") or {}).get("users") or []
    }
    author = users_by_id.get(str(tweet.get("author_id") or ""), {})
    author_metrics: dict = author.get("public_metrics") or {}

    # Prefer full long-tweet body when available; fall back to standard text field.
    note_tweet: dict = tweet.get("note_tweet") or {}
    full_text: str | None = note_tweet.get("text") or tweet.get("text")

    return {
        "id": tweet.get("id"),
        "url": (
            f"https://x.com/{author.get('username', 'unknown')}"
            f"/status/{tweet.get('id')}"
        ),
        "text": full_text,
        "is_long_tweet": bool(note_tweet),
        "created_at": tweet.get("created_at"),
        "lang": tweet.get("lang"),
        "conversation_id": tweet.get("conversation_id"),
        "author": {
            "id": author.get("id"),
            "name": author.get("name"),
            "username": author.get("username"),
            "description": author.get("description"),
            "verified": author.get("verified", False),
            "profile_image_url": author.get("profile_image_url"),
            "followers_count": author_metrics.get("followers_count"),
            "following_count": author_metrics.get("following_count"),
            "tweet_count": author_metrics.get("tweet_count"),
        },
        "metrics": tweet.get("public_metrics"),
    }, None


async def _fetch_replies(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    conversation_id: str,
    original_tweet_id: str,
    max_replies: int,
) -> tuple[list[dict[str, object]], str | None]:
    """
    Fetch replies in a tweet thread via the recent-search endpoint.

    Uses `conversation_id` to capture all replies to the original tweet.
    Note: The X API free tier may not support this endpoint — the tool degrades
    gracefully by returning an empty list with a descriptive warning.
    """
    params: dict[str, str | int] = {
        "query": f"conversation_id:{conversation_id} is:reply",
        "max_results": min(max_replies, 100),
        "tweet.fields": "author_id,created_at,public_metrics,in_reply_to_user_id,text",
        "expansions": "author_id",
        "user.fields": "name,username,verified,profile_image_url",
        "sort_order": "recency",
    }
    try:
        resp = await client.get(
            f"{_TWITTER_API_BASE}/tweets/search/recent",
            headers=headers,
            params=params,
        )
    except httpx.RequestError as exc:
        return [], f"Network error fetching replies: {exc}"

    if resp.status_code == 429:
        reset_ts = resp.headers.get("x-rate-limit-reset", "unknown")
        return [], f"Rate limit exceeded when fetching replies. Resets at: {reset_ts}."
    if resp.status_code == 403:
        return [], (
            "Replies unavailable — your X API access tier may not support "
            "the recent-search endpoint."
        )
    if resp.status_code != 200:
        return [], f"Could not fetch replies (HTTP {resp.status_code}): {resp.text[:200]}"

    body = resp.json()
    raw_tweets: list[dict] = body.get("data") or []
    users_by_id: dict[str, dict] = {
        u["id"]: u
        for u in (body.get("includes") or {}).get("users") or []
    }

    replies: list[dict[str, object]] = []
    for t in raw_tweets:
        if str(t.get("id")) == original_tweet_id:
            continue
        author = users_by_id.get(str(t.get("author_id") or ""), {})
        replies.append({
            "id": t.get("id"),
            "text": t.get("text"),
            "created_at": t.get("created_at"),
            "author": {
                "name": author.get("name"),
                "username": author.get("username"),
                "verified": author.get("verified", False),
                "profile_image_url": author.get("profile_image_url"),
            },
            "metrics": t.get("public_metrics"),
        })

    return replies, None
