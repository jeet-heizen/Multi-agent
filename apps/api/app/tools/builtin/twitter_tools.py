import os
from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal, cast

import httpx
from pydantic import BaseModel, Field

from app.core.settings import settings
from app.services.x_api_cost_service import log_x_api_call
from app.tools.types import ToolContext

_TWITTER_API_BASE = "https://api.twitter.com/2"

# X API requires end_time to be at least 10 seconds before the request time.
_END_TIME_BUFFER_SECONDS = 15


def _safe_end_time(end_time: str | None) -> str | None:
    """Clamp end_time so it's never within 15 s of now (X API requirement)."""
    if not end_time:
        return end_time
    try:
        dt = datetime.fromisoformat(end_time.replace("Z", "+00:00"))
        cutoff = datetime.now(tz=timezone.utc) - timedelta(seconds=_END_TIME_BUFFER_SECONDS)
        if dt > cutoff:
            return cutoff.strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        pass
    return end_time


# Matches https://x.com/user/status/ID and https://twitter.com/user/status/ID
_TWEET_URL_RE = re.compile(r"https?://(?:www\.)?(?:twitter\.com|x\.com)/\w+/status/(\d+)")


def _extract_tweet_id(url: str) -> str | None:
    m = _TWEET_URL_RE.search(url)
    return m.group(1) if m else None


def _parse_rate_limit(resp: httpx.Response) -> dict[str, object] | None:
    """Extract rate limit info from response headers."""
    remaining = resp.headers.get("x-rate-limit-remaining")
    reset = resp.headers.get("x-rate-limit-reset")
    if remaining is None and reset is None:
        return None
    result: dict[str, object] = {}
    if remaining is not None:
        try:
            result["remaining"] = int(remaining)
        except ValueError:
            result["remaining"] = remaining
    if reset is not None:
        result["reset_at"] = f"Unix {reset}"
    return result if result else None


# ---------------------------------------------------------------------------
# Input model
# ---------------------------------------------------------------------------


class ReplyFilters(BaseModel):
    """Optional filters for reply search. All fields are optional."""

    lang: str | None = Field(default=None, description="Language code, e.g. 'en', 'ja'")
    has_images: bool | None = Field(default=None, description="Only replies with images")
    has_videos: bool | None = Field(default=None, description="Only replies with videos")
    has_links: bool | None = Field(default=None, description="Only replies with links")
    exclude_retweets: bool = Field(
        default=True,
        description="Exclude retweets from replies (default True)",
    )


class TwitterFetchTweetInput(BaseModel):
    tweet_url: str = Field(
        description=("Full URL of the tweet to fetch, e.g. https://x.com/elonmusk/status/123456789")
    )
    max_replies: int = Field(
        default=20,
        ge=1,
        le=100,
        description="Maximum number of replies to retrieve per page (1–100).",
    )
    max_reply_pages: int = Field(
        default=1,
        ge=1,
        le=10,
        description="Maximum pages of replies to fetch. 1 = one page only.",
    )
    include_media: bool = Field(
        default=True,
        description="Include media URLs (images, videos) in tweet and replies.",
    )
    include_polls: bool = Field(
        default=True,
        description="Include poll data if the tweet has a poll.",
    )
    include_quoted_tweet: bool = Field(
        default=True,
        description="Include quoted tweet when present.",
    )
    reply_filters: ReplyFilters | None = Field(
        default=None,
        description="Optional filters for replies (lang, has_images, has_links, etc.).",
    )
    build_thread_tree: bool = Field(
        default=False,
        description="Build parent-child thread structure instead of flat list.",
    )
    include_reply_count: bool = Field(
        default=False,
        description="Fetch total reply count from counts endpoint (extra API call).",
    )


# ---------------------------------------------------------------------------
# Tool
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TwitterFetchTweetTool:
    name: str = "twitter_fetch_tweet"
    description: str = (
        "Fetch a tweet and its top replies from X.com (Twitter) given a tweet URL. "
        "Returns the original tweet's text, author details, engagement metrics, "
        "media, polls, and quoted tweet when present. "
        "Supports pagination, reply filters, and optional thread tree structure. "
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

        fetch_opts = _FetchTweetOptions(
            include_media=p.include_media,
            include_polls=p.include_polls,
            include_quoted_tweet=p.include_quoted_tweet,
        )
        reply_opts = _FetchRepliesOptions(
            max_replies=p.max_replies,
            max_reply_pages=p.max_reply_pages,
            reply_filters=p.reply_filters,
            include_media=p.include_media,
            build_thread_tree=p.build_thread_tree,
        )

        async with httpx.AsyncClient(timeout=30) as client:
            original_tweet, fetch_error, rate_limit = await _fetch_tweet(
                client, headers, tweet_id, fetch_opts
            )
            if fetch_error:
                result: dict[str, object] = {"error": fetch_error}
                if rate_limit:
                    result["rate_limit"] = rate_limit
                return result

            conversation_id = str(original_tweet.get("conversation_id") or tweet_id)
            replies, replies_meta, replies_error = await _fetch_replies(
                client, headers, conversation_id, tweet_id, reply_opts
            )

            total_reply_count: int | None = None
            if p.include_reply_count:
                total_reply_count, _ = await _fetch_conversation_count(
                    client, headers, conversation_id
                )

        result = {
            "original_tweet": original_tweet,
            "replies": replies,
            "reply_count": len(replies),
        }
        if total_reply_count is not None:
            result["total_reply_count"] = total_reply_count
        if replies_meta:
            result["replies_meta"] = replies_meta
        if replies_error:
            result["replies_warning"] = replies_error
        if rate_limit:
            result["rate_limit"] = rate_limit

        await log_x_api_call(
            user_id=ctx.user_id,
            operation="TWITTER_FETCH_TWEET",
            conversation_id=ctx.conversation_id,
            agent_id=ctx.agent_id,
            meta={"tweet_url": p.tweet_url, "max_replies": p.max_replies},
        )

        return result


# ---------------------------------------------------------------------------
# Twitter Search (Phase 2)
# ---------------------------------------------------------------------------


class TwitterSearchInput(BaseModel):
    query: str = Field(
        description=(
            "Search query using X operators. Examples: "
            "'python lang:en -is:retweet', '#AI has:images', 'from:elonmusk', "
            "'machine learning -is:reply'"
        )
    )
    max_results: int = Field(
        default=10,
        ge=1,
        le=100,
        description="Maximum number of tweets to return (1–100).",
    )
    sort_order: Literal["recency", "relevancy"] = Field(
        default="recency",
        description="Sort by recency (newest first) or relevancy.",
    )
    start_time: str | None = Field(
        default=None,
        description="ISO 8601 start time (last 7 days for recent search).",
    )
    end_time: str | None = Field(
        default=None,
        description="ISO 8601 end time (exclusive).",
    )
    next_token: str | None = Field(
        default=None,
        description="Pagination token from previous response.",
    )
    include_media: bool = Field(
        default=True,
        description="Include media URLs in tweets.",
    )


@dataclass(frozen=True)
class TwitterSearchTool:
    name: str = "twitter_search"
    description: str = (
        "Search tweets by keyword, hashtag, user, or phrase using X.com (Twitter) search. "
        "Use query operators: lang:en, -is:retweet, has:images, from:username, #hashtag, "
        "url:domain.com. Returns tweets from the last 7 days. "
        "Use for brand monitoring, trend research, or finding tweets by topic."
    )
    input_model: type[BaseModel] = TwitterSearchInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(TwitterSearchInput, payload)

        bearer_token = settings.X_BEARER_TOKEN
        if not bearer_token:
            return {
                "error": (
                    "X API Bearer Token is not configured. "
                    "Set X_BEARER_TOKEN in your environment variables."
                )
            }

        headers = {
            "Authorization": f"Bearer {bearer_token}",
            "User-Agent": "MultiAgentBot/1.0",
        }

        tweet_fields = [
            "author_id",
            "created_at",
            "public_metrics",
            "text",
            "lang",
            "conversation_id",
            "note_tweet",
        ]
        if p.include_media:
            tweet_fields.append("attachments")

        params: dict[str, str | int] = {
            "query": p.query,
            "max_results": min(p.max_results, 100),
            "sort_order": p.sort_order,
            "tweet.fields": ",".join(tweet_fields),
            "expansions": "author_id" + (",attachments.media_keys" if p.include_media else ""),
            "user.fields": "name,username,description,public_metrics,profile_image_url,verified",
        }
        if p.start_time:
            params["start_time"] = p.start_time
        safe_end = _safe_end_time(p.end_time)
        if safe_end:
            params["end_time"] = safe_end
        if p.next_token:
            params["next_token"] = p.next_token
        if p.include_media:
            params["media.fields"] = "url,preview_image_url,type"

        async with httpx.AsyncClient(timeout=30) as client:
            try:
                resp = await _get_with_retry(
                    client,
                    f"{_TWITTER_API_BASE}/tweets/search/recent",
                    headers=headers,
                    params=params,
                )
            except httpx.RequestError as exc:
                return {"error": f"Network error while searching: {exc}"}

        rate_limit = _parse_rate_limit(resp)

        if resp.status_code == 401:
            return {"error": "X API authentication failed — check that X_BEARER_TOKEN is valid."}
        if resp.status_code == 403:
            return {
                "error": (
                    "Search unavailable — your X API access tier may not support "
                    "the recent-search endpoint."
                )
            }
        if resp.status_code == 429:
            reset_ts = resp.headers.get("x-rate-limit-reset", "unknown")
            return {
                "error": f"X API rate limit exceeded. Limit resets at Unix timestamp: {reset_ts}."
            }
        if resp.status_code != 200:
            return {"error": f"X API returned HTTP {resp.status_code}: {resp.text[:300]}"}

        body = resp.json()
        raw_tweets: list[dict] = body.get("data") or []
        includes = body.get("includes") or {}
        users_by_id = {u["id"]: u for u in includes.get("users") or []}
        media_by_key = {m["media_key"]: m for m in includes.get("media") or []}

        tweets: list[dict[str, object]] = []
        for t in raw_tweets:
            author = users_by_id.get(str(t.get("author_id") or ""), {})
            author_metrics = author.get("public_metrics") or {}
            note_tweet = t.get("note_tweet") or {}
            full_text = note_tweet.get("text") or t.get("text")

            tweet_obj: dict[str, object] = {
                "id": t.get("id"),
                "url": (f"https://x.com/{author.get('username', 'unknown')}/status/{t.get('id')}"),
                "text": full_text,
                "created_at": t.get("created_at"),
                "lang": t.get("lang"),
                "author": {
                    "id": author.get("id"),
                    "name": author.get("name"),
                    "username": author.get("username"),
                    "description": author.get("description"),
                    "verified": author.get("verified", False),
                    "profile_image_url": author.get("profile_image_url"),
                    "followers_count": author_metrics.get("followers_count"),
                },
                "metrics": t.get("public_metrics"),
            }
            if p.include_media:
                att = t.get("attachments") or {}
                keys = att.get("media_keys") or []
                if keys:
                    tweet_obj["media"] = [
                        {
                            "type": media_by_key.get(k, {}).get("type"),
                            "url": media_by_key.get(k, {}).get("url"),
                            "preview_image_url": media_by_key.get(k, {}).get("preview_image_url"),
                        }
                        for k in keys
                    ]
            tweets.append(tweet_obj)

        meta = body.get("meta") or {}
        result: dict[str, object] = {
            "tweets": tweets,
            "meta": {
                "result_count": len(tweets),
                "newest_id": meta.get("newest_id"),
                "oldest_id": meta.get("oldest_id"),
                "next_token": meta.get("next_token"),
            },
        }
        if rate_limit:
            result["rate_limit"] = rate_limit

        await log_x_api_call(
            user_id=ctx.user_id,
            operation="TWITTER_SEARCH",
            conversation_id=ctx.conversation_id,
            agent_id=ctx.agent_id,
            meta={"query": p.query, "max_results": p.max_results},
        )

        return result


# ---------------------------------------------------------------------------
# Twitter User Timeline (Phase 3)
# ---------------------------------------------------------------------------


class TwitterUserTimelineInput(BaseModel):
    username: str = Field(
        description="X username without @ (e.g. elonmusk, XDevelopers)",
    )
    max_results: int = Field(
        default=10,
        ge=1,
        le=100,
        description="Maximum number of tweets to return (1–100).",
    )
    exclude: Literal["retweets", "replies", "none"] = Field(
        default="none",
        description="Exclude retweets, replies, or neither.",
    )
    start_time: str | None = Field(
        default=None,
        description="ISO 8601 start time (oldest tweets).",
    )
    end_time: str | None = Field(
        default=None,
        description="ISO 8601 end time (newest tweets, exclusive).",
    )
    pagination_token: str | None = Field(
        default=None,
        description="Pagination token from previous response.",
    )
    include_media: bool = Field(
        default=True,
        description="Include media URLs in tweets.",
    )


@dataclass(frozen=True)
class TwitterUserTimelineTool:
    name: str = "twitter_user_timeline"
    description: str = (
        "Fetch recent tweets from a specific X.com (Twitter) user by username. "
        "Returns up to 3,200 most recent posts. Use to get a user's timeline, "
        "their latest posts, or monitor what someone is posting. "
        "Optional: exclude retweets or replies."
    )
    input_model: type[BaseModel] = TwitterUserTimelineInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(TwitterUserTimelineInput, payload)

        bearer_token = settings.X_BEARER_TOKEN
        if not bearer_token:
            return {
                "error": (
                    "X API Bearer Token is not configured. "
                    "Set X_BEARER_TOKEN in your environment variables."
                )
            }

        username = p.username.lstrip("@")
        headers = {
            "Authorization": f"Bearer {bearer_token}",
            "User-Agent": "MultiAgentBot/1.0",
        }

        async with httpx.AsyncClient(timeout=30) as client:
            # Step 1: Resolve username to user ID
            try:
                user_resp = await client.get(
                    f"{_TWITTER_API_BASE}/users/by/username/{username}",
                    headers=headers,
                    params={
                        "user.fields": "id,name,username,description,public_metrics,profile_image_url,verified",
                    },
                )
            except httpx.RequestError as exc:
                return {"error": f"Network error while fetching user: {exc}"}

            if user_resp.status_code == 404:
                return {"error": f"User @{username} not found."}
            if user_resp.status_code == 401:
                return {
                    "error": "X API authentication failed — check that X_BEARER_TOKEN is valid."
                }
            if user_resp.status_code == 429:
                reset_ts = user_resp.headers.get("x-rate-limit-reset", "unknown")
                return {
                    "error": f"X API rate limit exceeded. Limit resets at Unix timestamp: {reset_ts}."
                }
            if user_resp.status_code != 200:
                return {
                    "error": f"X API returned HTTP {user_resp.status_code}: {user_resp.text[:300]}"
                }

            user_data = user_resp.json().get("data")
            if not user_data:
                return {"error": f"User @{username} not found."}

            user_id = str(user_data["id"])
            user_metrics = user_data.get("public_metrics") or {}

            # Step 2: Fetch user's tweets
            tweet_fields = [
                "author_id",
                "created_at",
                "public_metrics",
                "text",
                "lang",
                "conversation_id",
                "note_tweet",
            ]
            if p.include_media:
                tweet_fields.append("attachments")

            params: dict[str, str | int] = {
                "max_results": min(p.max_results, 100),
                "tweet.fields": ",".join(tweet_fields),
                "expansions": "author_id" + (",attachments.media_keys" if p.include_media else ""),
                "user.fields": "name,username,description,public_metrics,profile_image_url,verified",
            }
            if p.exclude != "none":
                params["exclude"] = p.exclude
            if p.start_time:
                params["start_time"] = p.start_time
            safe_end = _safe_end_time(p.end_time)
            if safe_end:
                params["end_time"] = safe_end
            if p.pagination_token:
                params["pagination_token"] = p.pagination_token
            if p.include_media:
                params["media.fields"] = "url,preview_image_url,type"

            try:
                tweets_resp = await _get_with_retry(
                    client,
                    f"{_TWITTER_API_BASE}/users/{user_id}/tweets",
                    headers=headers,
                    params=params,
                )
            except httpx.RequestError as exc:
                return {"error": f"Network error while fetching timeline: {exc}"}

        rate_limit = _parse_rate_limit(tweets_resp)

        if tweets_resp.status_code == 401:
            return {"error": "X API authentication failed — check that X_BEARER_TOKEN is valid."}
        if tweets_resp.status_code == 403:
            return {"error": "Access denied — the account may be private or suspended."}
        if tweets_resp.status_code == 429:
            reset_ts = tweets_resp.headers.get("x-rate-limit-reset", "unknown")
            return {
                "error": f"X API rate limit exceeded. Limit resets at Unix timestamp: {reset_ts}."
            }
        if tweets_resp.status_code != 200:
            return {
                "error": f"X API returned HTTP {tweets_resp.status_code}: {tweets_resp.text[:300]}"
            }

        body = tweets_resp.json()
        raw_tweets: list[dict] = body.get("data") or []
        includes = body.get("includes") or {}
        users_by_id = {u["id"]: u for u in includes.get("users") or []}
        media_by_key = {m["media_key"]: m for m in includes.get("media") or []}

        tweets: list[dict[str, object]] = []
        for t in raw_tweets:
            author = users_by_id.get(str(t.get("author_id") or ""), user_data)
            author_metrics = author.get("public_metrics") or {}
            note_tweet = t.get("note_tweet") or {}
            full_text = note_tweet.get("text") or t.get("text")

            tweet_obj: dict[str, object] = {
                "id": t.get("id"),
                "url": (f"https://x.com/{author.get('username', username)}/status/{t.get('id')}"),
                "text": full_text,
                "created_at": t.get("created_at"),
                "lang": t.get("lang"),
                "author": {
                    "id": author.get("id"),
                    "name": author.get("name"),
                    "username": author.get("username"),
                    "description": author.get("description"),
                    "verified": author.get("verified", False),
                    "profile_image_url": author.get("profile_image_url"),
                    "followers_count": author_metrics.get("followers_count"),
                },
                "metrics": t.get("public_metrics"),
            }
            if p.include_media:
                att = t.get("attachments") or {}
                keys = att.get("media_keys") or []
                if keys:
                    tweet_obj["media"] = [
                        {
                            "type": media_by_key.get(k, {}).get("type"),
                            "url": media_by_key.get(k, {}).get("url"),
                            "preview_image_url": media_by_key.get(k, {}).get("preview_image_url"),
                        }
                        for k in keys
                    ]
            tweets.append(tweet_obj)

        meta = body.get("meta") or {}
        result: dict[str, object] = {
            "tweets": tweets,
            "user": {
                "id": user_data.get("id"),
                "username": user_data.get("username"),
                "name": user_data.get("name"),
                "description": user_data.get("description"),
                "verified": user_data.get("verified", False),
                "profile_image_url": user_data.get("profile_image_url"),
                "followers_count": user_metrics.get("followers_count"),
                "following_count": user_metrics.get("following_count"),
                "tweet_count": user_metrics.get("tweet_count"),
            },
            "meta": {
                "result_count": len(tweets),
                "newest_id": meta.get("newest_id"),
                "oldest_id": meta.get("oldest_id"),
                "next_token": meta.get("next_token"),
            },
        }
        if rate_limit:
            result["rate_limit"] = rate_limit

        await log_x_api_call(
            user_id=ctx.user_id,
            operation="TWITTER_USER_TIMELINE",
            conversation_id=ctx.conversation_id,
            agent_id=ctx.agent_id,
            meta={"username": p.username, "max_results": p.max_results},
        )

        return result


# ---------------------------------------------------------------------------
# Twitter Batch Lookup (Phase 4)
# ---------------------------------------------------------------------------


class TwitterBatchLookupInput(BaseModel):
    tweet_ids: list[str] = Field(
        description="List of tweet IDs to fetch (1–100). Can extract from URLs like https://x.com/user/status/123.",
        min_length=1,
        max_length=100,
    )
    include_media: bool = Field(
        default=True,
        description="Include media URLs in tweets.",
    )
    include_author: bool = Field(
        default=True,
        description="Include author details for each tweet.",
    )


@dataclass(frozen=True)
class TwitterBatchLookupTool:
    name: str = "twitter_batch_lookup"
    description: str = (
        "Fetch multiple tweets by ID in a single request (up to 100). "
        "Use when you have a list of tweet IDs from search, timeline, or URLs. "
        "Returns tweets with text, author, metrics, and media. "
        "IDs not found are listed in not_found."
    )
    input_model: type[BaseModel] = TwitterBatchLookupInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(TwitterBatchLookupInput, payload)

        bearer_token = settings.X_BEARER_TOKEN
        if not bearer_token:
            return {
                "error": (
                    "X API Bearer Token is not configured. "
                    "Set X_BEARER_TOKEN in your environment variables."
                )
            }

        ids = []
        for i in p.tweet_ids:
            s = str(i).strip()
            if not s:
                continue
            # Extract ID from URL if present (e.g. https://x.com/user/status/123)
            extracted = (
                _extract_tweet_id(s)
                if "status/" in s or "twitter.com" in s or "x.com" in s
                else None
            )
            ids.append(extracted if extracted else s)
        if not ids:
            return {"error": "At least one tweet ID is required."}
        if len(ids) > 100:
            ids = ids[:100]

        headers = {
            "Authorization": f"Bearer {bearer_token}",
            "User-Agent": "MultiAgentBot/1.0",
        }

        tweet_fields = [
            "author_id",
            "created_at",
            "public_metrics",
            "text",
            "lang",
            "conversation_id",
            "note_tweet",
        ]
        if p.include_media:
            tweet_fields.append("attachments")

        expansions = ["author_id"]
        if p.include_media:
            expansions.append("attachments.media_keys")

        params: dict[str, str | int] = {
            "ids": ",".join(ids),
            "tweet.fields": ",".join(tweet_fields),
            "expansions": ",".join(expansions),
            "user.fields": "name,username,description,public_metrics,profile_image_url,verified",
        }
        if p.include_media:
            params["media.fields"] = "url,preview_image_url,type"

        async with httpx.AsyncClient(timeout=30) as client:
            try:
                resp = await _get_with_retry(
                    client,
                    f"{_TWITTER_API_BASE}/tweets",
                    headers=headers,
                    params=params,
                )
            except httpx.RequestError as exc:
                return {"error": f"Network error while fetching tweets: {exc}"}

        rate_limit = _parse_rate_limit(resp)

        if resp.status_code == 401:
            return {"error": "X API authentication failed — check that X_BEARER_TOKEN is valid."}
        if resp.status_code == 429:
            reset_ts = resp.headers.get("x-rate-limit-reset", "unknown")
            return {
                "error": f"X API rate limit exceeded. Limit resets at Unix timestamp: {reset_ts}."
            }
        if resp.status_code != 200:
            return {"error": f"X API returned HTTP {resp.status_code}: {resp.text[:300]}"}

        body = resp.json()
        raw_tweets: list[dict] = body.get("data") or []
        includes = body.get("includes") or {}
        users_by_id = {u["id"]: u for u in includes.get("users") or []}
        media_by_key = {m["media_key"]: m for m in includes.get("media") or []}

        found_ids = {str(t.get("id")) for t in raw_tweets}
        not_found = [i for i in ids if i not in found_ids]

        tweets: list[dict[str, object]] = []
        for t in raw_tweets:
            author = users_by_id.get(str(t.get("author_id") or ""), {}) if p.include_author else {}
            author_metrics = author.get("public_metrics") or {}
            note_tweet = t.get("note_tweet") or {}
            full_text = note_tweet.get("text") or t.get("text")

            tweet_obj: dict[str, object] = {
                "id": t.get("id"),
                "url": (f"https://x.com/{author.get('username', 'unknown')}/status/{t.get('id')}")
                if author
                else f"https://x.com/i/status/{t.get('id')}",
                "text": full_text,
                "created_at": t.get("created_at"),
                "lang": t.get("lang"),
                "metrics": t.get("public_metrics"),
            }
            if p.include_author and author:
                tweet_obj["author"] = {
                    "id": author.get("id"),
                    "name": author.get("name"),
                    "username": author.get("username"),
                    "description": author.get("description"),
                    "verified": author.get("verified", False),
                    "profile_image_url": author.get("profile_image_url"),
                    "followers_count": author_metrics.get("followers_count"),
                }
            if p.include_media:
                att = t.get("attachments") or {}
                keys = att.get("media_keys") or []
                if keys:
                    tweet_obj["media"] = [
                        {
                            "type": media_by_key.get(k, {}).get("type"),
                            "url": media_by_key.get(k, {}).get("url"),
                            "preview_image_url": media_by_key.get(k, {}).get("preview_image_url"),
                        }
                        for k in keys
                    ]
            tweets.append(tweet_obj)

        result: dict[str, object] = {
            "tweets": tweets,
            "not_found": not_found,
        }
        if rate_limit:
            result["rate_limit"] = rate_limit

        await log_x_api_call(
            user_id=ctx.user_id,
            operation="TWITTER_BATCH_LOOKUP",
            conversation_id=ctx.conversation_id,
            agent_id=ctx.agent_id,
            meta={"tweet_count": len(p.tweet_ids)},
        )

        return result


# ---------------------------------------------------------------------------
# Twitter Conversation Count (Phase 5)
# ---------------------------------------------------------------------------


class TwitterConversationCountInput(BaseModel):
    tweet_url: str = Field(
        description="URL of the tweet to count replies/conversation size (e.g. https://x.com/user/status/123)",
    )
    granularity: Literal["minute", "hour", "day"] = Field(
        default="day",
        description="Time granularity for counts: minute, hour, or day.",
    )


@dataclass(frozen=True)
class TwitterConversationCountTool:
    name: str = "twitter_conversation_count"
    description: str = (
        "Get the total tweet count for a conversation/thread without fetching all tweets. "
        "Use to quickly gauge reply volume, engagement velocity, or thread size. "
        "Pass the tweet URL; returns total count and optional breakdown by time period (last 7 days)."
    )
    input_model: type[BaseModel] = TwitterConversationCountInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(TwitterConversationCountInput, payload)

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
                    f"Could not extract tweet ID from URL: {p.tweet_url!r}. "
                    "Expected format: https://x.com/<user>/status/<tweet_id>"
                )
            }

        headers = {
            "Authorization": f"Bearer {bearer_token}",
            "User-Agent": "MultiAgentBot/1.0",
        }

        async with httpx.AsyncClient(timeout=30) as client:
            # Step 1: Fetch tweet to get conversation_id (handles both root and reply URLs)
            try:
                tweet_resp = await client.get(
                    f"{_TWITTER_API_BASE}/tweets/{tweet_id}",
                    headers=headers,
                    params={"tweet.fields": "conversation_id"},
                )
            except httpx.RequestError as exc:
                return {"error": f"Network error while fetching tweet: {exc}"}

            if tweet_resp.status_code == 404:
                return {"error": "Tweet not found — it may have been deleted."}
            if tweet_resp.status_code == 401:
                return {
                    "error": "X API authentication failed — check that X_BEARER_TOKEN is valid."
                }
            if tweet_resp.status_code == 429:
                reset_ts = tweet_resp.headers.get("x-rate-limit-reset", "unknown")
                return {
                    "error": f"X API rate limit exceeded. Limit resets at Unix timestamp: {reset_ts}."
                }
            if tweet_resp.status_code != 200:
                return {
                    "error": f"X API returned HTTP {tweet_resp.status_code}: {tweet_resp.text[:300]}"
                }

            tweet_data = tweet_resp.json().get("data")
            if not tweet_data:
                return {"error": "Tweet not found."}

            conversation_id = str(tweet_data.get("conversation_id") or tweet_id)

            # Step 2: Fetch counts
            try:
                count_resp = await client.get(
                    f"{_TWITTER_API_BASE}/tweets/counts/recent",
                    headers=headers,
                    params={
                        "query": f"conversation_id:{conversation_id}",
                        "granularity": p.granularity,
                    },
                )
            except httpx.RequestError as exc:
                return {
                    "error": (
                        f"Network error while fetching counts: {exc}"
                        if os.environ.get("DEBUG", "").lower() == "true"
                        else "Network error while fetching counts."
                    )
                }

        rate_limit = _parse_rate_limit(count_resp)

        if count_resp.status_code == 401:
            return {"error": "X API authentication failed — check that X_BEARER_TOKEN is valid."}
        if count_resp.status_code == 429:
            reset_ts = count_resp.headers.get("x-rate-limit-reset", "unknown")
            return {
                "error": f"X API rate limit exceeded. Limit resets at Unix timestamp: {reset_ts}."
            }
        if count_resp.status_code != 200:
            return {
                "error": f"X API returned HTTP {count_resp.status_code}: {count_resp.text[:300]}"
            }

        body = count_resp.json()
        count_data = body.get("data") or []
        meta = body.get("meta") or {}
        total = meta.get("total_tweet_count", 0)

        result: dict[str, object] = {
            "conversation_id": conversation_id,
            "total_tweet_count": int(total),
            "counts_by_period": [
                {
                    "start": c.get("start"),
                    "end": c.get("end"),
                    "tweet_count": c.get("tweet_count"),
                }
                for c in count_data
            ],
        }
        if rate_limit:
            result["rate_limit"] = rate_limit

        await log_x_api_call(
            user_id=ctx.user_id,
            operation="TWITTER_CONVERSATION_COUNT",
            conversation_id=ctx.conversation_id,
            agent_id=ctx.agent_id,
            meta={"tweet_url": p.tweet_url, "granularity": p.granularity},
        )

        return result


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------


@dataclass
class _FetchTweetOptions:
    include_media: bool = True
    include_polls: bool = True
    include_quoted_tweet: bool = True


@dataclass
class _FetchRepliesOptions:
    max_replies: int = 20
    max_reply_pages: int = 1
    reply_filters: ReplyFilters | None = None
    include_media: bool = True
    build_thread_tree: bool = False


def _build_reply_query(conversation_id: str, filters: ReplyFilters | None) -> str:
    """Build search query for replies with optional filters."""
    parts = [f"conversation_id:{conversation_id}", "is:reply"]
    if filters:
        if filters.exclude_retweets:
            parts.append("-is:retweet")
        if filters.lang:
            parts.append(f"lang:{filters.lang}")
        if filters.has_images:
            parts.append("has:images")
        if filters.has_videos:
            parts.append("has:videos")
        if filters.has_links:
            parts.append("has:links")
    return " ".join(parts)


async def _fetch_tweet(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    tweet_id: str,
    opts: _FetchTweetOptions,
) -> tuple[dict[str, object], str | None, dict[str, object] | None]:
    """Fetch a single tweet with author expansion, public metrics, media, polls, quoted tweet.

    For X Premium long tweets (>280 chars) the API truncates `data.text` by default.
    Requesting `note_tweet` in tweet.fields causes the full body in `data.note_tweet.text`.
    """
    tweet_fields = [
        "author_id",
        "created_at",
        "public_metrics",
        "conversation_id",
        "text",
        "lang",
        "note_tweet",
        "attachments",
    ]
    expansions = ["author_id"]
    if opts.include_media:
        expansions.append("attachments.media_keys")
    if opts.include_polls:
        expansions.append("attachments.poll_ids")
    if opts.include_quoted_tweet:
        expansions.append("referenced_tweets.id")
        expansions.append("referenced_tweets.id.author_id")

    params: dict[str, str | int] = {
        "tweet.fields": ",".join(tweet_fields),
        "expansions": ",".join(expansions),
        "user.fields": "name,username,description,public_metrics,profile_image_url,verified",
    }
    if opts.include_media:
        params["media.fields"] = "url,preview_image_url,type,alt_text"
    if opts.include_polls:
        params["poll.fields"] = "options,voting_status,end_datetime"

    try:
        resp = await _get_with_retry(
            client,
            f"{_TWITTER_API_BASE}/tweets/{tweet_id}",
            headers=headers,
            params=params,
        )
    except httpx.RequestError as exc:
        return {}, f"Network error while fetching tweet: {exc}", None
    rate_limit = _parse_rate_limit(resp)

    if resp.status_code == 401:
        return {}, "X API authentication failed — check that X_BEARER_TOKEN is valid.", rate_limit
    if resp.status_code == 403:
        return (
            {},
            "Access denied — the tweet may belong to a private or suspended account.",
            rate_limit,
        )
    if resp.status_code == 404:
        return {}, "Tweet not found — it may have been deleted or the ID is incorrect.", rate_limit
    if resp.status_code == 429:
        reset_ts = resp.headers.get("x-rate-limit-reset", "unknown")
        return (
            {},
            f"X API rate limit exceeded. Limit resets at Unix timestamp: {reset_ts}.",
            rate_limit,
        )
    if resp.status_code != 200:
        return {}, f"X API returned HTTP {resp.status_code}: {resp.text[:300]}", rate_limit

    body = resp.json()

    if "errors" in body and "data" not in body:
        errs: list[dict] = body["errors"]
        msg = (errs[0].get("detail") or errs[0].get("title")) if errs else "Unknown API error"
        return {}, str(msg), rate_limit

    tweet = body.get("data") or {}
    includes = body.get("includes") or {}
    users_by_id: dict[str, dict] = {u["id"]: u for u in includes.get("users") or []}
    media_by_key: dict[str, dict] = {m["media_key"]: m for m in includes.get("media") or []}
    polls_by_id: dict[str, dict] = {p["id"]: p for p in includes.get("polls") or []}
    tweets_by_id: dict[str, dict] = {t["id"]: t for t in includes.get("tweets") or []}

    author = users_by_id.get(str(tweet.get("author_id") or ""), {})
    author_metrics: dict = author.get("public_metrics") or {}

    note_tweet: dict = tweet.get("note_tweet") or {}
    full_text: str | None = note_tweet.get("text") or tweet.get("text")

    # Media
    media_list: list[dict[str, object]] | None = None
    if opts.include_media:
        att = tweet.get("attachments") or {}
        keys = att.get("media_keys") or []
        if keys:
            media_list = [
                {
                    "type": media_by_key.get(k, {}).get("type"),
                    "url": media_by_key.get(k, {}).get("url"),
                    "preview_image_url": media_by_key.get(k, {}).get("preview_image_url"),
                    "alt_text": media_by_key.get(k, {}).get("alt_text"),
                }
                for k in keys
            ]

    # Poll
    poll_data: dict[str, object] | None = None
    if opts.include_polls:
        att = tweet.get("attachments") or {}
        poll_ids = att.get("poll_ids") or []
        if poll_ids:
            p = polls_by_id.get(str(poll_ids[0]), {})
            if p:
                poll_data = {
                    "options": p.get("options"),
                    "voting_status": p.get("voting_status"),
                    "end_datetime": p.get("end_datetime"),
                }

    # Quoted tweet
    quoted: dict[str, object] | None = None
    if opts.include_quoted_tweet:
        refs = tweet.get("referenced_tweets") or []
        quoted_ref = next((r for r in refs if r.get("type") == "quoted"), None)
        if quoted_ref:
            qt = tweets_by_id.get(str(quoted_ref.get("id") or ""), {})
            qa = users_by_id.get(str(qt.get("author_id") or ""), {})
            if qt:
                quoted = {
                    "id": qt.get("id"),
                    "text": qt.get("text"),
                    "author": {
                        "id": qa.get("id"),
                        "name": qa.get("name"),
                        "username": qa.get("username"),
                    },
                }

    result: dict[str, object] = {
        "id": tweet.get("id"),
        "url": (f"https://x.com/{author.get('username', 'unknown')}/status/{tweet.get('id')}"),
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
    }
    if media_list is not None:
        result["media"] = media_list
    if poll_data is not None:
        result["poll"] = poll_data
    if quoted is not None:
        result["quoted_tweet"] = quoted

    return result, None, rate_limit


async def _get_with_retry(
    client: httpx.AsyncClient,
    url: str,
    *,
    headers: dict[str, str],
    params: dict[str, str | int],
    max_retries: int = 2,
) -> httpx.Response:
    """GET with optional retry on 429."""
    last_resp: httpx.Response | None = None
    for attempt in range(max_retries + 1):
        try:
            resp = await client.get(url, headers=headers, params=params)
        except httpx.RequestError:
            raise
        last_resp = resp
        if resp.status_code != 429 or attempt >= max_retries:
            return resp
        reset = int(resp.headers.get("x-rate-limit-reset", 0))
        if reset > 0:
            wait = max(reset - int(__import__("time").time()), 1) + (attempt * 2)
            wait = min(wait, 60)
            await asyncio.sleep(wait)
    return last_resp  # type: ignore[return-value]


def _normalize_reply(
    t: dict,
    users_by_id: dict[str, dict],
    media_by_key: dict[str, dict],
    original_tweet_id: str,
    include_media: bool,
) -> dict[str, object] | None:
    """Build a single reply dict, excluding the original tweet."""
    if str(t.get("id")) == original_tweet_id:
        return None
    author = users_by_id.get(str(t.get("author_id") or ""), {})
    reply: dict[str, object] = {
        "id": t.get("id"),
        "text": t.get("text"),
        "created_at": t.get("created_at"),
        "in_reply_to_user_id": t.get("in_reply_to_user_id"),
        "referenced_tweets": t.get("referenced_tweets"),
        "author": {
            "id": author.get("id"),
            "name": author.get("name"),
            "username": author.get("username"),
            "verified": author.get("verified", False),
            "profile_image_url": author.get("profile_image_url"),
        },
        "metrics": t.get("public_metrics"),
    }
    if include_media:
        att = t.get("attachments") or {}
        keys = att.get("media_keys") or []
        if keys:
            reply["media"] = [
                {
                    "type": media_by_key.get(k, {}).get("type"),
                    "url": media_by_key.get(k, {}).get("url"),
                    "preview_image_url": media_by_key.get(k, {}).get("preview_image_url"),
                }
                for k in keys
            ]
    return reply


def _build_thread_tree(
    replies: list[dict[str, object]],
    original_tweet_id: str,
) -> list[dict[str, object]]:
    """Build parent-child thread structure from flat replies."""
    by_id: dict[str, dict[str, object]] = {str(r["id"]): {**r, "children": []} for r in replies}
    root: list[dict[str, object]] = []
    for r in replies:
        rid = str(r["id"])
        node = by_id[rid]
        refs = r.get("referenced_tweets") or []
        parent_ref = next((ref for ref in refs if ref.get("type") == "replied_to"), None)
        parent_id = str(parent_ref["id"]) if parent_ref else None
        if parent_id and parent_id in by_id:
            by_id[parent_id].setdefault("children", []).append(node)
        elif parent_id == original_tweet_id or not parent_id:
            root.append(node)
        else:
            root.append(node)
    # Sort root by created_at
    root.sort(key=lambda n: (n.get("created_at") or ""), reverse=True)
    return root


async def _fetch_replies(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    conversation_id: str,
    original_tweet_id: str,
    opts: _FetchRepliesOptions,
) -> tuple[list[dict[str, object]], dict[str, object] | None, str | None]:
    """Fetch replies with pagination, filters, media, and optional thread tree."""
    query = _build_reply_query(conversation_id, opts.reply_filters)
    tweet_fields = [
        "author_id",
        "created_at",
        "public_metrics",
        "in_reply_to_user_id",
        "text",
        "referenced_tweets",
    ]
    if opts.include_media:
        tweet_fields.append("attachments")

    params: dict[str, str | int] = {
        "query": query,
        "max_results": min(opts.max_replies, 100),
        "tweet.fields": ",".join(tweet_fields),
        "expansions": "author_id" + (",attachments.media_keys" if opts.include_media else ""),
        "user.fields": "name,username,verified,profile_image_url",
        "sort_order": "recency",
    }
    if opts.include_media:
        params["media.fields"] = "url,preview_image_url,type"

    all_replies: list[dict[str, object]] = []
    next_token: str | None = None
    pages_fetched = 0
    replies_error: str | None = None

    for _ in range(opts.max_reply_pages):
        if next_token:
            params["next_token"] = next_token
        try:
            resp = await client.get(
                f"{_TWITTER_API_BASE}/tweets/search/recent",
                headers=headers,
                params=params,
            )
        except httpx.RequestError as exc:
            replies_error = f"Network error fetching replies: {exc}"
            break

        if resp.status_code == 429:
            reset_ts = resp.headers.get("x-rate-limit-reset", "unknown")
            replies_error = f"Rate limit exceeded when fetching replies. Resets at: {reset_ts}."
            break
        if resp.status_code == 403:
            replies_error = (
                "Replies unavailable — your X API access tier may not support "
                "the recent-search endpoint."
            )
            break
        if resp.status_code != 200:
            replies_error = f"Could not fetch replies (HTTP {resp.status_code}): {resp.text[:200]}"
            break

        body = resp.json()
        raw_tweets: list[dict] = body.get("data") or []
        includes = body.get("includes") or {}
        users_by_id = {u["id"]: u for u in includes.get("users") or []}
        media_by_key = {m["media_key"]: m for m in includes.get("media") or []}

        for t in raw_tweets:
            norm = _normalize_reply(
                t, users_by_id, media_by_key, original_tweet_id, opts.include_media
            )
            if norm:
                all_replies.append(norm)

        pages_fetched += 1
        meta = body.get("meta") or {}
        next_token = meta.get("next_token")
        if not next_token or len(raw_tweets) < min(opts.max_replies, 100):
            break

    if opts.build_thread_tree and all_replies:
        all_replies = _build_thread_tree(all_replies, original_tweet_id)

    replies_meta: dict[str, object] = {
        "pages_fetched": pages_fetched,
        "next_token_available": next_token is not None,
    }

    return all_replies, replies_meta, replies_error


async def _fetch_conversation_count(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    conversation_id: str,
) -> tuple[int | None, str | None]:
    """Fetch total tweet count for a conversation via counts endpoint."""
    try:
        resp = await client.get(
            f"{_TWITTER_API_BASE}/tweets/counts/recent",
            headers=headers,
            params={"query": f"conversation_id:{conversation_id}"},
        )
    except httpx.RequestError as exc:
        return None, f"Network error fetching count: {exc}"

    if resp.status_code != 200:
        return None, None

    body = resp.json()
    meta = body.get("meta") or {}
    total = meta.get("total_tweet_count")
    if total is not None:
        return int(total), None
    return None, None
