# X (Twitter) API Integration — Summary

## Overview

The Multi-agent platform integrates with the X API v2 to fetch, search, and analyze tweets. This document summarizes the improvements made across five implementation phases and the end-user use cases and value propositions now supported.

---

## Implementation Phases

### Phase 1 — Enhanced `twitter_fetch_tweet`

**Improvements:**
- Single tweet lookup by URL or ID with full metadata
- **Replies:** Paginated replies (`max_reply_pages`), configurable `max_replies`
- **Filters:** `ReplyFilters` — exclude retweets, filter by language, require images/videos/links
- **Media:** Optional inclusion of media in tweet and replies
- **Polls:** Optional inclusion of poll data
- **Quoted tweets:** Optional inclusion of quoted tweet content
- **Thread tree:** Optional `build_thread_tree` for parent-child reply structure
- **Reply count:** Optional `include_reply_count` for total conversation size
- **Rate limiting:** Parsing of rate-limit headers and retry on 429

### Phase 2 — `twitter_search`

**New tool for keyword, hashtag, and phrase search:**
- `query` — keyword, hashtag, phrase, or mention
- `max_results` (default 10)
- `sort_order` — recency or relevance
- `start_time` / `end_time` — time-bounded search
- `next_token` — pagination
- `include_media` — optional media in results
- Uses `GET /2/tweets/search/recent`

### Phase 3 — `twitter_user_timeline`

**New tool for user timelines:**
- Fetch tweets by `username` (resolves via `GET /2/users/by/username/:username`)
- `max_results`, `pagination_token`
- `exclude` — retweets, replies, or none
- `start_time` / `end_time` — time filters
- `include_media` — optional media

### Phase 4 — `twitter_batch_lookup`

**New tool for bulk tweet lookup:**
- Fetch up to 100 tweets by ID in a single request
- Accepts tweet IDs or URLs (IDs extracted automatically)
- `include_media`, `include_author`
- Returns `not_found` for missing or inaccessible IDs
- Uses `GET /2/tweets?ids=...`

### Phase 5 — `twitter_conversation_count`

**New tool for conversation metrics:**
- Total tweet/reply count for a conversation without fetching all tweets
- Input: tweet URL (resolves `conversation_id` automatically)
- `granularity` — minute, hour, or day
- Returns `total_tweet_count` and `counts_by_period` (breakdown by time)
- Uses `GET /2/tweets/counts/recent`

---

## End-User Use Cases & Value Props

| Use Case | What Users Get | Tool(s) |
|----------|----------------|---------|
| **Fetch a single post + thread** | One tweet by URL/ID plus its replies, with pagination, filters, and optional thread structure | `twitter_fetch_tweet` |
| **Keyword / hashtag / phrase search** | Search by keyword, phrase, hashtag, or mention with time bounds and sort order | `twitter_search` |
| **User timeline** | Recent tweets from a user by username, with optional exclusion of retweets/replies | `twitter_user_timeline` |
| **Conversation / thread replies** | All replies in a thread with pagination, filters, and optional tree view | `twitter_fetch_tweet` |
| **Batch lookup by IDs** | Up to 100 tweets by ID in one call; IDs or URLs accepted | `twitter_batch_lookup` |
| **Conversation size at a glance** | Total reply count and time-series breakdown without loading all tweets | `twitter_conversation_count` |
| **Quote tweet content** | Quoted tweet included when a tweet quotes another | `twitter_fetch_tweet` |
| **Engagement metrics** | Likes, retweets, replies, quotes, impressions via `public_metrics` | `twitter_fetch_tweet`, `twitter_batch_lookup`, `twitter_user_timeline`, `twitter_search` |

---

## Value Propositions

1. **Low-friction research** — Search, timelines, and batch lookup support quick discovery and analysis.
2. **Thread and conversation analysis** — Full thread fetch, reply filters, and conversation counts support engagement and reply analysis.
3. **Efficient bulk operations** — Batch lookup and conversation count reduce API calls when working with many tweets.
4. **Flexible filtering** — Reply filters (language, media, links) and timeline exclusions (retweets/replies) support focused analysis.
5. **Robust handling** — Rate-limit parsing, retries on 429, and clear error messages improve reliability.
6. **Agent-ready** — Tools are wired into Social/X agents, Workflow Manager, and Web Researcher for automated workflows.

---

## Tools Reference

| Tool | Primary Use |
|------|-------------|
| `twitter_fetch_tweet` | Single tweet + replies by URL |
| `twitter_search` | Keyword/hashtag/phrase search |
| `twitter_user_timeline` | User's recent tweets |
| `twitter_batch_lookup` | Up to 100 tweets by ID |
| `twitter_conversation_count` | Reply count and time-series for a conversation |

---

## Twitter Lookup Agent

A dedicated sub-agent (**Twitter Lookup Agent**) is available with access to all five tools. The main agent delegates Twitter-related requests to it. The agent's system prompt encodes tool-selection logic:

- Single tweet + thread → `twitter_fetch_tweet`
- Keyword/hashtag search → `twitter_search`
- User timeline → `twitter_user_timeline`
- Multiple tweets by ID → `twitter_batch_lookup`
- Conversation size only → `twitter_conversation_count`

---

## Not Yet Supported

- **User mentions** — Posts that mention a user (`GET /2/users/:id/mentions`)
- **Who quoted / retweeted** — `quote_tweets` and `retweeted_by` endpoints
- **Who liked** — `liking_users` endpoint
- **Real-time stream** — `GET /2/tweets/search/stream`
- **List timeline** — `GET /2/lists/:id/tweets`
