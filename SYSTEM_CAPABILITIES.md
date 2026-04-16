# Multi Agent Platform - Complete Tools & API Documentation

---

## Table of Contents

1. [Builtin Tools (95+)](#builtin-tools)
2. [API Routes (40+)](#api-routes)
3. [External Integrations (15+)](#external-integrations)
4. [Schema Definitions](#schema-definitions)
5. [Architecture Patterns](#architecture-patterns)

---

## Builtin Tools

### Agent Management

#### `agents_list`

- **Description:** List agents for the current user
- **Parameters:** None
- **Output:** `{agents: [{id, name, kind, systemPrompt}]}`
- **File:** `apps/api/app/tools/builtin/agents_tools.py`

#### `agents_create`

- **Description:** Create a new sub-agent with auto-generated system prompt and tool selection
- **Parameters:**

  | Name           | Type   | Required | Constraints     | Description       |
  | -------------- | ------ | -------- | --------------- | ----------------- |
  | `name`         | string | Yes      | 1-120 chars     | Agent name        |
  | `kind`         | string | Yes      | `sub` or `main` | Agent kind        |
  | `purpose`      | string | Yes      | ≤2000 chars     | Agent purpose     |
  | `systemPrompt` | string | Yes      | ≤8000 chars     | System prompt     |
  | `argsRaw`      | string | No       | ≤2000 chars     | Raw arguments     |
  | `description`  | string | No       | ≤200 chars      | Short description |

- **Output:** `{agent: {id, name, kind, description, systemPrompt, enabledToolNames}}`
- **File:** `apps/api/app/tools/builtin/agents_tools.py`

#### `agents_update`

- **Description:** Update an existing agent's name, system prompt, or description
- **Parameters:**

  | Name           | Type   | Required | Constraints | Description       |
  | -------------- | ------ | -------- | ----------- | ----------------- |
  | `agentId`      | string | Yes      | —           | Agent ID          |
  | `name`         | string | No       | 1-120 chars | New name          |
  | `systemPrompt` | string | No       | ≤8000 chars | New system prompt |
  | `description`  | string | No       | ≤200 chars  | New description   |

- **Output:** `{agent: {id, name, kind}}`
- **File:** `apps/api/app/tools/builtin/agents_tools.py`

---

### Memory

#### `memory_add`

- **Description:** Add a memory for the current user
- **Parameters:**

  | Name             | Type   | Required | Constraints   | Description             |
  | ---------------- | ------ | -------- | ------------- | ----------------------- |
  | `text`           | string | Yes      | 1-20000 chars | Memory content          |
  | `agentId`        | string | No       | —             | Associated agent        |
  | `conversationId` | string | No       | —             | Associated conversation |

- **Output:** `{memory created response}`
- **File:** `apps/api/app/tools/builtin/memory_tools.py`

#### `memory_search`

- **Description:** Search memories using semantic search
- **Parameters:**

  | Name    | Type    | Required | Constraints     | Description       |
  | ------- | ------- | -------- | --------------- | ----------------- |
  | `query` | string  | Yes      | 1-2000 chars    | Search query      |
  | `topK`  | integer | No       | 1-50, default 8 | Number of results |

- **Output:** `{memories: []}`
- **File:** `apps/api/app/tools/builtin/memory_tools.py`

#### `memory_delete`

- **Description:** Delete a memory by ID
- **Parameters:**

  | Name       | Type   | Required | Constraints | Description |
  | ---------- | ------ | -------- | ----------- | ----------- |
  | `memoryId` | string | Yes      | 1-200 chars | Memory ID   |

- **Output:** `{success/error}`
- **File:** `apps/api/app/tools/builtin/memory_tools.py`

---

### Conversation & Search

#### `conversation_search`

- **Description:** Semantic search over all past conversation messages
- **Parameters:**

  | Name      | Type    | Required | Constraints     | Description       |
  | --------- | ------- | -------- | --------------- | ----------------- |
  | `query`   | string  | Yes      | 1-2000 chars    | Search query      |
  | `topK`    | integer | No       | 1-20, default 5 | Number of results |
  | `agentId` | string  | No       | —               | Filter by agent   |
  | `channel` | string  | No       | —               | Filter by channel |
  | `since`   | string  | No       | ISO date        | Start date filter |
  | `until`   | string  | No       | ISO date        | End date filter   |

- **Output:** `{results: [{conversationId, title, agentId, channel, matchedAt, score, window}], total}`
- **File:** `apps/api/app/tools/builtin/conversation_search_tools.py`

---

### Scheduled Tasks (Cron)

#### `cron_create`

- **Description:** Create a scheduled cron job
- **Parameters:**

  | Name              | Type   | Required | Constraints  | Description     |
  | ----------------- | ------ | -------- | ------------ | --------------- |
  | `name`            | string | Yes      | 1-200 chars  | Job name        |
  | `cron_expression` | string | Yes      | 1-100 chars  | Cron expression |
  | `prompt`          | string | Yes      | 1-5000 chars | Prompt to run   |

- **Output:** `{id, name, cronExpression, prompt, enabled, message}`
- **File:** `apps/api/app/tools/builtin/cron_tools.py`

#### `cron_list`

- **Description:** List all cron jobs for the current user
- **Parameters:** None
- **Output:** `{jobs: [{id, name, cronExpression, prompt, enabled, lastRunAt}]}`
- **File:** `apps/api/app/tools/builtin/cron_tools.py`

#### `cron_delete`

- **Description:** Delete a cron job
- **Parameters:**

  | Name     | Type   | Required | Constraints | Description |
  | -------- | ------ | -------- | ----------- | ----------- |
  | `job_id` | string | Yes      | —           | Job ID      |

- **Output:** `{message}`
- **File:** `apps/api/app/tools/builtin/cron_tools.py`

---

### HTTP & Web

#### `http_request`

- **Description:** Make HTTP requests to public URLs
- **Parameters:**

  | Name      | Type        | Required | Constraints       | Description                                 |
  | --------- | ----------- | -------- | ----------------- | ------------------------------------------- |
  | `method`  | string      | No       | Default `GET`     | HTTP method (GET, POST, PUT, DELETE, PATCH) |
  | `url`     | string      | Yes      | —                 | Target URL                                  |
  | `headers` | dict        | No       | —                 | Request headers                             |
  | `body`    | dict/string | No       | —                 | Request body                                |
  | `timeout` | integer     | No       | 1-60s, default 30 | Request timeout                             |

- **Output:** `{status, headers, body, truncated}`
- **File:** `apps/api/app/tools/builtin/http_tools.py`

#### `web_search`

- **Description:** Search the web using Exa (with Tavily and DuckDuckGo fallbacks)
- **Parameters:**

  | Name          | Type    | Required | Constraints     | Description  |
  | ------------- | ------- | -------- | --------------- | ------------ |
  | `query`       | string  | Yes      | 1-500 chars     | Search query |
  | `max_results` | integer | No       | 1-50, default 5 | Max results  |

- **Output:** `{results: [{title, url, snippet}]}`
- **Requires:** `EXA_API_KEY` (primary), `TAVILY_API_KEY` (fallback)
- **File:** `apps/api/app/tools/builtin/web_tools.py`

#### `serper_search`

- **Description:** Search using Serper (Google Search API)
- **Parameters:**

  | Name          | Type    | Required | Constraints                          | Description       |
  | ------------- | ------- | -------- | ------------------------------------ | ----------------- |
  | `query`       | string  | Yes      | 1-500 chars                          | Search query      |
  | `num_results` | integer | No       | 1-20, default 10                     | Number of results |
  | `search_type` | string  | No       | `search`, `news`, `images`, `places` | Type of search    |

- **Output:** `{results, knowledge_graph, answer_box, total_found}`
- **Requires:** `SERPER_API_KEY`
- **File:** `apps/api/app/tools/builtin/scraping_tools.py`

#### `firecrawl_scrape`

- **Description:** Scrape a webpage with clean markdown output
- **Parameters:**

  | Name                | Type    | Required | Constraints            | Description               |
  | ------------------- | ------- | -------- | ---------------------- | ------------------------- |
  | `url`               | string  | Yes      | —                      | URL to scrape             |
  | `formats`           | list    | No       | Default `["markdown"]` | Output formats            |
  | `only_main_content` | boolean | No       | Default `true`         | Extract main content only |

- **Output:** `{url, title, description, markdown, html, links, metadata}`
- **Requires:** `FIRECRAWL_API_KEY`
- **File:** `apps/api/app/tools/builtin/scraping_tools.py`

#### `firecrawl_crawl`

- **Description:** Crawl an entire website following links
- **Parameters:**

  | Name            | Type    | Required | Constraints     | Description          |
  | --------------- | ------- | -------- | --------------- | -------------------- |
  | `url`           | string  | Yes      | —               | Starting URL         |
  | `max_pages`     | integer | No       | 1-20, default 5 | Max pages to crawl   |
  | `include_paths` | list    | No       | —               | URL paths to include |
  | `exclude_paths` | list    | No       | —               | URL paths to exclude |

- **Output:** `{pages, status, total_pages_crawled}`
- **Requires:** `FIRECRAWL_API_KEY`
- **File:** `apps/api/app/tools/builtin/scraping_tools.py`

---

### File & Code Execution

#### `file_read`

- **Description:** Read a text file from sandbox workspace
- **Parameters:**

  | Name     | Type    | Required | Constraints              | Description       |
  | -------- | ------- | -------- | ------------------------ | ----------------- |
  | `path`   | string  | Yes      | Relative to `/workspace` | File path         |
  | `offset` | integer | No       | —                        | Start line        |
  | `limit`  | integer | No       | —                        | Max lines to read |

- **Output:** `{content, lines, truncated}`
- **File:** `apps/api/app/tools/builtin/file_tools.py`

#### `file_write`

- **Description:** Write or append text to a file in sandbox
- **Parameters:**

  | Name      | Type   | Required | Constraints                                  | Description  |
  | --------- | ------ | -------- | -------------------------------------------- | ------------ |
  | `path`    | string | Yes      | —                                            | File path    |
  | `content` | string | Yes      | ≤1MB                                         | File content |
  | `mode`    | string | No       | `overwrite` or `append`, default `overwrite` | Write mode   |

- **Output:** `{path, bytes_written}`
- **File:** `apps/api/app/tools/builtin/file_tools.py`

#### `code_execute`

- **Description:** Execute Python or JavaScript in sandbox
- **Parameters:**

  | Name       | Type    | Required | Constraints              | Description       |
  | ---------- | ------- | -------- | ------------------------ | ----------------- |
  | `code`     | string  | Yes      | 1-50000 chars            | Code to execute   |
  | `language` | string  | Yes      | `python` or `javascript` | Language          |
  | `timeout`  | integer | No       | 1-600s, default 60       | Execution timeout |

- **Output:** `{stdout, stderr, exitCode, result, timedOut, status}`
- **File:** `apps/api/app/tools/builtin/code_tools.py`

#### `shell_exec`

- **Description:** Execute shell commands in sandboxed Ubuntu environment
- **Parameters:**

  | Name      | Type    | Required | Constraints        | Description     |
  | --------- | ------- | -------- | ------------------ | --------------- |
  | `command` | string  | Yes      | 1-4000 chars       | Shell command   |
  | `timeout` | integer | No       | 1-300s, default 60 | Command timeout |

- **Output:** `{stdout, stderr, exitCode, timedOut}`
- **File:** `apps/api/app/tools/builtin/shell_tools.py`

---

### Email & Messaging

#### `email_send`

- **Description:** Send email via SMTP
- **Parameters:**

  | Name       | Type   | Required | Constraints    | Description      |
  | ---------- | ------ | -------- | -------------- | ---------------- |
  | `to`       | list   | Yes      | List of emails | Recipients       |
  | `subject`  | string | Yes      | 1-500 chars    | Email subject    |
  | `body`     | string | Yes      | —              | Plain text body  |
  | `bodyHtml` | string | No       | —              | HTML body        |
  | `replyTo`  | string | No       | —              | Reply-to address |

- **Output:** `{sent, messageId, error}`
- **Requires:** `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS`
- **File:** `apps/api/app/tools/builtin/email_tools.py`

#### `notification_send`

- **Description:** Send notification to Slack, Discord, or custom webhook
- **Parameters:**

  | Name         | Type   | Required | Constraints                   | Description        |
  | ------------ | ------ | -------- | ----------------------------- | ------------------ |
  | `channel`    | string | Yes      | `slack`, `discord`, `webhook` | Channel type       |
  | `message`    | string | Yes      | 1-4000 chars                  | Message content    |
  | `webhookUrl` | string | No       | —                             | Custom webhook URL |
  | `channelId`  | string | No       | —                             | Channel ID         |

- **Output:** `{sent, channel, error}`
- **File:** `apps/api/app/tools/builtin/notification_tools.py`

#### `in_app_notification`

- **Description:** Send in-app notification to user
- **Parameters:**

  | Name       | Type   | Required | Constraints | Description        |
  | ---------- | ------ | -------- | ----------- | ------------------ |
  | `title`    | string | Yes      | 1-200 chars | Notification title |
  | `body`     | string | No       | ≤1000 chars | Notification body  |
  | `link_url` | string | No       | ≤500 chars  | Action link URL    |

- **Output:** `{sent, notificationId}`
- **File:** `apps/api/app/tools/builtin/in_app_notification_tools.py`

#### `telegram_send_message`

- **Description:** Send message to Telegram chat channel
- **Parameters:**

  | Name         | Type   | Required | Constraints    | Description                       |
  | ------------ | ------ | -------- | -------------- | --------------------------------- |
  | `channel_id` | string | Yes      | —              | Telegram channel ID               |
  | `text`       | string | Yes      | 1-100000 chars | Message text (markdown supported) |

- **Output:** `{sent, channelId, messagesSent, totalChunks}`
- **File:** `apps/api/app/tools/builtin/telegram_tools.py`

---

### Google Integrations

#### `gmail_list_emails`

- **Description:** List emails from Gmail
- **Parameters:**

  | Name          | Type    | Required | Constraints         | Description  |
  | ------------- | ------- | -------- | ------------------- | ------------ |
  | `label_ids`   | list    | No       | Default `["INBOX"]` | Gmail labels |
  | `max_results` | integer | No       | 1-100, default 10   | Max emails   |

- **Output:** `{emails: [{id, subject, from, date, snippet}], total}`
- **Requires:** Google OAuth connection
- **File:** `apps/api/app/tools/builtin/gmail_tools.py`

#### `gmail_get_email`

- **Description:** Get full content of a Gmail message
- **Parameters:**

  | Name         | Type   | Required | Constraints | Description      |
  | ------------ | ------ | -------- | ----------- | ---------------- |
  | `message_id` | string | Yes      | —           | Gmail message ID |

- **Output:** `{id, subject, from, to, cc, date, body, attachments}`
- **Requires:** Google OAuth connection
- **File:** `apps/api/app/tools/builtin/gmail_tools.py`

#### `gmail_send_email`

- **Description:** Send email via Gmail
- **Parameters:**

  | Name      | Type   | Required | Constraints | Description    |
  | --------- | ------ | -------- | ----------- | -------------- |
  | `to`      | list   | Yes      | —           | Recipients     |
  | `subject` | string | Yes      | —           | Subject        |
  | `body`    | string | Yes      | —           | Email body     |
  | `cc`      | list   | No       | —           | CC recipients  |
  | `bcc`     | list   | No       | —           | BCC recipients |

- **Output:** `{sent, messageId}`
- **Requires:** Google OAuth connection
- **File:** `apps/api/app/tools/builtin/gmail_tools.py`

#### `gmail_search_emails`

- **Description:** Search Gmail with query
- **Parameters:**

  | Name          | Type    | Required | Constraints | Description        |
  | ------------- | ------- | -------- | ----------- | ------------------ |
  | `q`           | string  | Yes      | —           | Gmail search query |
  | `max_results` | integer | No       | 1-100       | Max results        |

- **Output:** `{emails, total}`
- **Requires:** Google OAuth connection
- **File:** `apps/api/app/tools/builtin/gmail_tools.py`

#### `send_email_from_app`

- **Description:** Send email from the app's own address
- **Parameters:**

  | Name      | Type   | Required | Constraints | Description |
  | --------- | ------ | -------- | ----------- | ----------- |
  | `to`      | list   | Yes      | —           | Recipients  |
  | `subject` | string | Yes      | —           | Subject     |
  | `body`    | string | Yes      | —           | Email body  |

- **Output:** `{sent, messageId}`
- **File:** `apps/api/app/tools/builtin/gmail_tools.py`

#### `gcal_list_events`

- **Description:** List events from Google Calendar
- **Parameters:**

  | Name          | Type    | Required | Constraints         | Description       |
  | ------------- | ------- | -------- | ------------------- | ----------------- |
  | `calendar_id` | string  | No       | Default `"primary"` | Calendar ID       |
  | `time_min`    | string  | No       | RFC3339             | Start time filter |
  | `time_max`    | string  | No       | RFC3339             | End time filter   |
  | `max_results` | integer | No       | 1-250, default 10   | Max events        |

- **Output:** `{events: [{id, summary, start, end, description, attendees, location, status}], total}`
- **Requires:** Google OAuth connection
- **File:** `apps/api/app/tools/builtin/gcal_tools.py`

#### `gcal_get_event`

- **Description:** Get full details of a Google Calendar event
- **Parameters:**

  | Name          | Type   | Required | Constraints         | Description |
  | ------------- | ------ | -------- | ------------------- | ----------- |
  | `event_id`    | string | Yes      | —                   | Event ID    |
  | `calendar_id` | string | No       | Default `"primary"` | Calendar ID |

- **Output:** `{id, summary, start, end, description, attendees, location, status, htmlLink}`
- **Requires:** Google OAuth connection
- **File:** `apps/api/app/tools/builtin/gcal_tools.py`

#### `gcal_create_event`

- **Description:** Create a new Google Calendar event
- **Parameters:**

  | Name          | Type   | Required | Constraints         | Description     |
  | ------------- | ------ | -------- | ------------------- | --------------- |
  | `summary`     | string | Yes      | 1-500 chars         | Event title     |
  | `start`       | string | Yes      | RFC3339             | Start time      |
  | `end`         | string | Yes      | RFC3339             | End time        |
  | `description` | string | No       | ≤8000 chars         | Description     |
  | `attendees`   | list   | No       | —                   | Attendee emails |
  | `location`    | string | No       | ≤500 chars          | Location        |
  | `calendar_id` | string | No       | Default `"primary"` | Calendar ID     |

- **Output:** `{created, event: {id, summary, start, end, link}}`
- **Requires:** Google OAuth connection
- **File:** `apps/api/app/tools/builtin/gcal_tools.py`

#### `gcal_update_event`

- **Description:** Update a Google Calendar event
- **Parameters:**

  | Name          | Type   | Required | Constraints | Description     |
  | ------------- | ------ | -------- | ----------- | --------------- |
  | `event_id`    | string | Yes      | —           | Event ID        |
  | `calendar_id` | string | Yes      | —           | Calendar ID     |
  | `summary`     | string | No       | —           | New title       |
  | `start`       | string | No       | RFC3339     | New start time  |
  | `end`         | string | No       | RFC3339     | New end time    |
  | `description` | string | No       | —           | New description |

- **Output:** `{updated, event}`
- **Requires:** Google OAuth connection
- **File:** `apps/api/app/tools/builtin/gcal_tools.py`

#### `gcal_delete_event`

- **Description:** Delete a Google Calendar event
- **Parameters:**

  | Name          | Type   | Required | Constraints         | Description |
  | ------------- | ------ | -------- | ------------------- | ----------- |
  | `event_id`    | string | Yes      | —                   | Event ID    |
  | `calendar_id` | string | No       | Default `"primary"` | Calendar ID |

- **Output:** `{deleted}`
- **Requires:** Google OAuth connection
- **File:** `apps/api/app/tools/builtin/gcal_tools.py`

---

### Social Media (X/Twitter)

#### `twitter_fetch_tweet`

- **Description:** Fetch tweet and top replies from X.com
- **Parameters:**

  | Name                   | Type    | Required | Constraints       | Description          |
  | ---------------------- | ------- | -------- | ----------------- | -------------------- |
  | `tweet_url`            | string  | Yes      | —                 | Tweet URL            |
  | `max_replies`          | integer | No       | 1-100, default 20 | Max replies          |
  | `max_reply_pages`      | integer | No       | 1-10, default 1   | Max reply pages      |
  | `include_media`        | boolean | No       | —                 | Include media        |
  | `include_polls`        | boolean | No       | —                 | Include polls        |
  | `include_quoted_tweet` | boolean | No       | —                 | Include quotes       |
  | `reply_filters`        | object  | No       | —                 | Reply filter options |
  | `build_thread_tree`    | boolean | No       | —                 | Build reply tree     |
  | `include_reply_count`  | boolean | No       | —                 | Include reply count  |

- **Output:** `{tweet, replies, rate_limit}`
- **Requires:** `X_BEARER_TOKEN`
- **File:** `apps/api/app/tools/builtin/twitter_tools.py`

#### `twitter_search`

- **Description:** Search for tweets on X.com
- **Parameters:**

  | Name          | Type    | Required | Constraints | Description     |
  | ------------- | ------- | -------- | ----------- | --------------- |
  | `query`       | string  | Yes      | —           | Search query    |
  | `max_results` | integer | No       | 1-100       | Max results     |
  | `lang`        | string  | No       | —           | Language filter |

- **Output:** `{tweets, rate_limit}`
- **Requires:** `X_BEARER_TOKEN`
- **File:** `apps/api/app/tools/builtin/twitter_tools.py`

#### `twitter_user_timeline`

- **Description:** Get recent tweets from a user
- **Parameters:**

  | Name          | Type    | Required | Constraints | Description     |
  | ------------- | ------- | -------- | ----------- | --------------- |
  | `user_id`     | string  | Yes      | —           | Twitter user ID |
  | `max_results` | integer | No       | 1-100       | Max results     |

- **Output:** `{tweets}`
- **Requires:** `X_BEARER_TOKEN`
- **File:** `apps/api/app/tools/builtin/twitter_tools.py`

#### `twitter_batch_lookup`

- **Description:** Batch lookup tweets by IDs
- **Parameters:**

  | Name        | Type | Required | Constraints     | Description |
  | ----------- | ---- | -------- | --------------- | ----------- |
  | `tweet_ids` | list | Yes      | List of strings | Tweet IDs   |

- **Output:** `{tweets}`
- **Requires:** `X_BEARER_TOKEN`
- **File:** `apps/api/app/tools/builtin/twitter_tools.py`

#### `twitter_conversation_count`

- **Description:** Get total reply count for a conversation
- **Parameters:**

  | Name              | Type   | Required | Constraints | Description           |
  | ----------------- | ------ | -------- | ----------- | --------------------- |
  | `conversation_id` | string | Yes      | —           | Conversation/tweet ID |

- **Output:** `{count}`
- **Requires:** `X_BEARER_TOKEN`
- **File:** `apps/api/app/tools/builtin/twitter_tools.py`

---

### Social Media (Buffer)

#### `buffer_get_profiles`

- **Description:** List all social media profiles connected to the Buffer account
- **Parameters:** None
- **Output:** `{profiles: [{id, service, service_username, avatar, timezone, follower_count, default}], total}`
- **Requires:** `BUFFER_ACCESS_TOKEN`
- **File:** `apps/api/app/tools/builtin/buffer_tools.py`

#### `buffer_get_sent_updates`

- **Description:** Get published social media posts for a Buffer profile with engagement metrics
- **Parameters:**

  | Name         | Type    | Required | Constraints       | Description                  |
  | ------------ | ------- | -------- | ----------------- | ---------------------------- |
  | `profile_id` | string  | Yes      | —                 | Buffer profile ID            |
  | `count`      | integer | No       | 1-100, default 10 | Number of updates to fetch   |
  | `page`       | integer | No       | ≥1, default 1     | Page number for pagination   |
  | `since`      | integer | No       | Unix timestamp    | Only updates after this time |
  | `utc`        | boolean | No       | Default true      | Return times in UTC          |

- **Output:** `{updates: [{id, text, service, sent_at, media, metrics: {clicks, reach, likes, comments, retweets, mentions, shares, favorites}}], total, page, count_returned}`
- **Requires:** `BUFFER_ACCESS_TOKEN`
- **File:** `apps/api/app/tools/builtin/buffer_tools.py`

#### `buffer_get_update_analytics`

- **Description:** Get interaction analytics (clicks, likes, retweets, etc.) for a specific Buffer post
- **Parameters:**

  | Name        | Type    | Required | Constraints                              | Description                  |
  | ----------- | ------- | -------- | ---------------------------------------- | ---------------------------- |
  | `update_id` | string  | Yes      | —                                        | Buffer update ID             |
  | `event`     | string  | No       | clicks/likes/retweets/mentions/shares    | Interaction type (default clicks) |
  | `count`     | integer | No       | 1-100, default 10                        | Number of interactions       |
  | `page`      | integer | No       | ≥1, default 1                            | Page number for pagination   |
  | `utc`       | boolean | No       | Default true                             | Return times in UTC          |

- **Output:** `{update_id, event, interactions, total, page, count_returned}`
- **Requires:** `BUFFER_ACCESS_TOKEN`
- **File:** `apps/api/app/tools/builtin/buffer_tools.py`

---

### Notion (via Nango)

#### `notion_search`

- **Description:** Search all pages and databases in Notion
- **Parameters:**

  | Name    | Type    | Required | Constraints     | Description     |
  | ------- | ------- | -------- | --------------- | --------------- |
  | `query` | string  | Yes      | 1-500 chars     | Search query    |
  | `filter`| string  | No       | `page` or `database` | Filter type |
  | `sort`  | dict    | No       | —               | Sort direction  |

- **Output:** `{results: [{id, title, type, url}]}`
- **Requires:** Notion connection via Nango
- **File:** `app/services/notion_nango_actions_catalog.py`

#### `notion_query_database`

- **Description:** Query a Notion database
- **Parameters:**

  | Name         | Type    | Required | Constraints | Description        |
  | ------------ | ------- | -------- | ----------- | ------------------ |
  | `database_id`| string  | Yes      | —           | Database ID        |
  | `filter`    | dict    | No       | —           | Notion filter      |
  | `sorts`     | list    | No       | —           | Sort options       |
  | `page_size` | integer | No       | 1-100       | Results per page   |

- **Output:** `{results, hasMore, nextCursor}`
- **Requires:** Notion connection via Nango
- **File:** `app/services/notion_nango_actions_catalog.py`

#### `notion_get_page`

- **Description:** Get a Notion page by ID
- **Parameters:**

  | Name      | Type   | Required | Constraints | Description |
  | --------- | ------ | -------- | ----------- | ----------- |
  | `page_id` | string | Yes      | —           | Page ID     |

- **Output:** `{id, createdTime, lastEditedTime, properties, url}`
- **Requires:** Notion connection via Nango
- **File:** `app/services/notion_nango_actions_catalog.py`

#### `notion_create_page`

- **Description:** Create a new Notion page
- **Parameters:**

  | Name         | Type   | Required | Constraints | Description        |
  | ------------ | ------ | -------- | ----------- | ------------------ |
  | `parent`     | dict   | Yes      | —           | Parent page/database|
  | `properties` | dict  | Yes      | —           | Page properties    |
  | `children`   | list   | No       | —           | Block children     |

- **Output:** `{id, createdTime, url}`
- **Requires:** Notion connection via Nango
- **File:** `app/services/notion_nango_actions_catalog.py`

#### `notion_update_page`

- **Description:** Update a Notion page
- **Parameters:**

  | Name         | Type   | Required | Constraints | Description        |
  | ------------ | ------ | -------- | ----------- | ------------------ |
  | `page_id`    | string | Yes      | —           | Page ID            |
  | `properties` | dict   | Yes      | —           | Properties to update|

- **Output:** `{id, lastEditedTime}`
- **Requires:** Notion connection via Nango
- **File:** `app/services/notion_nango_actions_catalog.py`

#### `notion_append_blocks`

- **Description:** Append blocks to a Notion page
- **Parameters:**

  | Name      | Type   | Required | Constraints | Description        |
  | --------- | ------ | -------- | ----------- | ------------------ |
  | `block_id`| string | Yes      | —           | Parent block ID    |
  | `children`| list   | Yes      | —           | Blocks to append   |

- **Output:** `{results, blockIds}`
- **Requires:** Notion connection via Nango
- **File:** `app/services/notion_nango_actions_catalog.py`

#### `notion_get_block_children`

- **Description:** Get children of a Notion block
- **Parameters:**

  | Name      | Type    | Required | Constraints     | Description        |
  | --------- | ------- | -------- | --------------- | ------------------ |
  | `block_id`| string  | Yes      | —               | Block ID           |
  | `page_size`| integer | No       | 1-100, default 100 | Max blocks      |

- **Output:** `{results, hasMore, nextCursor}`
- **Requires:** Notion connection via Nango
- **File:** `app/services/notion_nango_actions_catalog.py`

#### `notion_create_database`

- **Description:** Create a new Notion database
- **Parameters:**

  | Name         | Type   | Required | Constraints | Description        |
  | ------------ | ------ | -------- | ----------- | ------------------ |
  | `parent`     | dict   | Yes      | —           | Parent page        |
  | `title`      | list   | Yes      | —           | Database title     |
  | `properties` | dict   | Yes      | —           | Schema properties  |

- **Output:** `{id, createdTime, url}`
- **Requires:** Notion connection via Nango
- **File:** `app/services/notion_nango_actions_catalog.py`

---

### Data & Document Processing

#### `json_transform`

- **Description:** Parse, query, or transform JSON data
- **Parameters:**

  | Name         | Type        | Required | Constraints                                  | Description      |
  | ------------ | ----------- | -------- | -------------------------------------------- | ---------------- |
  | `data`       | string/dict | Yes      | —                                            | JSON data        |
  | `expression` | string      | No       | ≤2000 chars                                  | Query expression |
  | `operation`  | string      | No       | `query`, `keys`, `flatten` (default `query`) | Operation type   |

- **Output:** `{result, error}`
- **File:** `apps/api/app/tools/builtin/json_tools.py`

#### `pdf_extract`

- **Description:** Extract text from PDF (URL or sandbox path)
- **Parameters:**

  | Name    | Type   | Required | Constraints | Description           |
  | ------- | ------ | -------- | ----------- | --------------------- |
  | `url`   | string | No       | —           | PDF URL               |
  | `path`  | string | No       | —           | Sandbox file path     |
  | `pages` | list   | No       | —           | Specific page numbers |

- **Output:** `{text, pageCount, pages: [{page, text}]}`
- **File:** `apps/api/app/tools/builtin/pdf_tools.py`

#### `image_describe`

- **Description:** Analyze image with vision model
- **Parameters:**

  | Name     | Type   | Required | Constraints | Description       |
  | -------- | ------ | -------- | ----------- | ----------------- |
  | `url`    | string | No       | —           | Image URL         |
  | `path`   | string | No       | —           | Sandbox file path |
  | `prompt` | string | No       | ≤2000 chars | Analysis prompt   |

- **Output:** `{description}`
- **File:** `apps/api/app/tools/builtin/image_tools.py`

#### `data_store`

- **Description:** Persistent key-value store
- **Parameters:**

  | Name        | Type   | Required | Constraints                    | Description       |
  | ----------- | ------ | -------- | ------------------------------ | ----------------- |
  | `operation` | string | Yes      | `get`, `set`, `delete`, `list` | Operation         |
  | `key`       | string | Yes      | 1-500 chars                    | Key               |
  | `value`     | any    | No       | —                              | Value (for `set`) |
  | `namespace` | string | No       | ≤200 chars                     | Namespace         |

- **Output:** `{key, value, found}` (get) / `{key, value}` (set) / `{deleted}` (delete) / `{keys}` (list)
- **File:** `apps/api/app/tools/builtin/data_store_tools.py`

#### `db_collection_create`

- **Description:** Create a user database collection
- **Parameters:**

  | Name    | Type   | Required | Constraints   | Description        |
  | ------- | ------ | -------- | ------------- | ------------------ |
  | `name`  | string | Yes      | 1-100 chars   | Collection name    |
  | `schema`| dict   | No       | JSON Schema   | Record schema      |

- **Output:** `{id, name, schema, recordCount}`
- **File:** `apps/api/app/tools/builtin/user_db_tools.py`

#### `db_record_insert`

- **Description:** Insert a record into a collection
- **Parameters:**

  | Name         | Type   | Required | Constraints | Description        |
  | ------------ | ------ | -------- | ----------- | ------------------ |
  | `collection` | string | Yes      | —           | Collection name    |
  | `record`     | dict   | Yes      | —           | Record to insert   |

- **Output:** `{id, collection, record}`
- **File:** `apps/api/app/tools/builtin/user_db_tools.py`

#### `db_records_list`

- **Description:** List records from a collection
- **Parameters:**

  | Name         | Type    | Required | Constraints     | Description        |
  | ------------ | ------- | -------- | --------------- | ------------------ |
  | `collection` | string  | Yes      | —               | Collection name    |
  | `limit`     | integer | No       | 1-100, default 20 | Max records       |
  | `offset`    | integer | No       | —               | Pagination offset  |

- **Output:** `{records, total, limit, offset}`
- **File:** `apps/api/app/tools/builtin/user_db_tools.py`

#### `db_record_update`

- **Description:** Update a record in a collection
- **Parameters:**

  | Name         | Type   | Required | Constraints | Description        |
  | ------------ | ------ | -------- | ----------- | ------------------ |
  | `collection` | string | Yes      | —           | Collection name    |
  | `id`         | string | Yes      | —           | Record ID          |
  | `record`     | dict   | Yes      | —           | New record data    |

- **Output:** `{id, collection, record}`
- **File:** `apps/api/app/tools/builtin/user_db_tools.py`

#### `db_record_delete`

- **Description:** Delete a record from a collection
- **Parameters:**

  | Name         | Type   | Required | Constraints | Description        |
  | ------------ | ------ | -------- | ----------- | ------------------ |
  | `collection` | string | Yes      | —           | Collection name    |
  | `id`         | string | Yes      | —           | Record ID          |

- **Output:** `{deleted, id}`
- **File:** `apps/api/app/tools/builtin/user_db_tools.py`

#### `db_record_patch`

- **Description:** Patch specific fields of a record
- **Parameters:**

  | Name         | Type   | Required | Constraints | Description        |
  | ------------ | ------ | -------- | ----------- | ------------------ |
  | `collection` | string | Yes      | —           | Collection name    |
  | `id`         | string | Yes      | —           | Record ID          |
  | `patch`      | dict   | Yes      | —           | Fields to update   |

- **Output:** `{id, collection, patch, result}`
- **File:** `apps/api/app/tools/builtin/user_db_tools.py`

#### `db_record_upsert`

- **Description:** Insert or update a record
- **Parameters:**

  | Name         | Type   | Required | Constraints | Description        |
  | ------------ | ------ | -------- | ----------- | ------------------ |
  | `collection` | string | Yes      | —           | Collection name    |
  | `id`         | string | No       | —           | Record ID (for update) |
  | `record`     | dict   | Yes      | —           | Record data        |

- **Output:** `{created, id, collection, record}`
- **File:** `apps/api/app/tools/builtin/user_db_tools.py`

#### `db_records_query`

- **Description:** Query records with filters
- **Parameters:**

  | Name         | Type   | Required | Constraints | Description        |
  | ------------ | ------ | -------- | ----------- | ------------------ |
  | `collection` | string | Yes      | —           | Collection name    |
  | `filter`     | dict   | Yes      | MongoDB-style filter | Filter query |
  | `limit`     | integer | No       | 1-100       | Max results        |
  | `offset`    | integer | No       | —           | Pagination offset  |

- **Output:** `{records, total, limit, offset}`
- **File:** `apps/api/app/tools/builtin/user_db_tools.py`

#### `db_aggregate`

- **Description:** Run aggregation pipeline on records
- **Parameters:**

  | Name          | Type   | Required | Constraints | Description          |
  | ------------- | ------ | -------- | ----------- | -------------------- |
  | `collection`  | string | Yes      | —           | Collection name      |
  | `pipeline`    | list   | Yes      | —           | Aggregation pipeline |

- **Output:** `{results}`
- **File:** `apps/api/app/tools/builtin/user_db_tools.py`

---

### Skills Management

#### `skills_list`

- **Description:** List skills available to user (bundled + installed)
- **Parameters:** None
- **Output:** `{skills: [{name, description, enabled}]}`
- **File:** `apps/api/app/tools/builtin/skills_tools.py`

#### `skills_load`

- **Description:** Load full SKILL.md instructions for a skill
- **Parameters:**

  | Name        | Type   | Required | Constraints | Description |
  | ----------- | ------ | -------- | ----------- | ----------- |
  | `skillName` | string | Yes      | 1-64 chars  | Skill name  |

- **Output:** `{name, body}`
- **File:** `apps/api/app/tools/builtin/skills_tools.py`

#### `skills_readResource`

- **Description:** Read a text resource file inside skill folder
- **Parameters:**

  | Name           | Type   | Required | Constraints | Description   |
  | -------------- | ------ | -------- | ----------- | ------------- |
  | `skillName`    | string | Yes      | 1-64 chars  | Skill name    |
  | `relativePath` | string | Yes      | 1-400 chars | Resource path |

- **Output:** `{name, path, content}`
- **File:** `apps/api/app/tools/builtin/skills_tools.py`

#### `skills_enable_bundled`

- **Description:** Enable a bundled skill for the user
- **Parameters:**

  | Name         | Type   | Required | Constraints | Description |
  | ------------ | ------ | -------- | ----------- | ----------- |
  | `skill_name` | string | Yes      | 1-64 chars  | Skill name  |

- **Output:** `{enabled, skill, error}`
- **File:** `apps/api/app/tools/builtin/skills_tools.py`

#### `skills_invokeCommand`

- **Description:** Invoke a skill slash-command
- **Parameters:**

  | Name          | Type   | Required | Constraints  | Description  |
  | ------------- | ------ | -------- | ------------ | ------------ |
  | `skillName`   | string | Yes      | 1-64 chars   | Skill name   |
  | `commandName` | string | Yes      | 1-120 chars  | Command name |
  | `command`     | string | Yes      | 0-2000 chars | Command text |

- **Output:** `{dispatchedTool, result}`
- **File:** `apps/api/app/tools/builtin/skills_tools.py`

---

### Workflows

#### `create_workflow`

- **Description:** Create a new workflow
- **Parameters:**

  | Name              | Type   | Required | Constraints                          | Description    |
  | ----------------- | ------ | -------- | ------------------------------------ | -------------- |
  | `name`            | string | Yes      | 1-200 chars                          | Workflow name  |
  | `description`     | string | No       | ≤500 chars                           | Description    |
  | `graph`           | dict   | Yes      | `{nodes, edges}`                     | Workflow graph |
  | `trigger_type`    | string | No       | `manual` or `cron`, default `manual` | Trigger type   |
  | `cron_expression` | string | No       | ≤100 chars                           | Cron schedule  |

- **Output:** `{created, workflow: {id, name, enabled, triggerType, cronExpression, url}}`
- **File:** `apps/api/app/tools/builtin/workflows_tools.py`

#### `workflow_run`

- **Description:** Run an existing workflow by ID
- **Parameters:**

  | Name          | Type   | Required | Constraints          | Description     |
  | ------------- | ------ | -------- | -------------------- | --------------- |
  | `workflow_id` | string | Yes      | 24-char hex ObjectID | Workflow ID     |
  | `variables`   | dict   | No       | —                    | Input variables |

- **Output:** `{ran, run_id, status}`
- **File:** `apps/api/app/tools/builtin/workflows_tools.py`

#### `workflow_list_runs`

- **Description:** Get recent runs and outputs for a workflow
- **Parameters:**

  | Name          | Type    | Required | Constraints          | Description |
  | ------------- | ------- | -------- | -------------------- | ----------- |
  | `workflow_id` | string  | Yes      | 24-char hex ObjectID | Workflow ID |
  | `limit`       | integer | No       | 1-20, default 5      | Max runs    |

- **Output:** `{workflow_id, workflow_name, total_runs_returned, runs: [{run_id, status, started_at, finished_at, output}]}`
- **File:** `apps/api/app/tools/builtin/workflows_tools.py`

#### `workflow_update`

- **Description:** Update workflow name, graph, or trigger schedule
- **Parameters:**

  | Name              | Type   | Required | Constraints        | Description       |
  | ----------------- | ------ | -------- | ------------------ | ----------------- |
  | `workflow_id`     | string | Yes      | —                  | Workflow ID       |
  | `name`            | string | No       | ≤200 chars         | New name          |
  | `description`     | string | No       | ≤5000 chars        | New description   |
  | `graph`           | dict   | No       | —                  | New graph         |
  | `trigger_type`    | string | No       | `manual` or `cron` | New trigger type  |
  | `cron_expression` | string | No       | ≤100 chars         | New cron schedule |

- **Output:** `{updated, workflow}`
- **File:** `apps/api/app/tools/builtin/workflows_tools.py`

#### `workflow_list`

- **Description:** List all workflows for the user
- **Parameters:** None
- **Output:** `{workflows: [{id, name, description, enabled, triggerType}]}`
- **File:** `apps/api/app/tools/builtin/workflows_tools.py`

#### `workflow_build`

- **Description:** AI-generate a workflow from natural language
- **Parameters:**

  | Name          | Type   | Required | Constraints | Description                  |
  | ------------- | ------ | -------- | ----------- | ---------------------------- |
  | `description` | string | Yes      | ≤5000 chars | Natural language description |

- **Output:** `{graph, description, error}`
- **File:** `apps/api/app/tools/builtin/workflows_tools.py`

#### `workflow_verify_intent`

- **Description:** Verify workflow intent matches user's goal
- **Parameters:**

  | Name            | Type   | Required | Constraints | Description             |
  | --------------- | ------ | -------- | ----------- | ----------------------- |
  | `description`   | string | Yes      | —           | Intent description      |
  | `workflow_name` | string | Yes      | —           | Workflow name to verify |

- **Output:** `{matches, explanation}`
- **File:** `apps/api/app/tools/builtin/workflows_tools.py`

---

### Workflow Sessions (Multi-Stage Builder)

#### `workflow_session_start`

- **Description:** Start a new workflow creation session
- **Parameters:**

  | Name         | Type   | Required | Constraints   | Description          |
  | ------------ | ------ | -------- | ------------- | -------------------- |
  | `raw_prompt` | string | Yes      | 1-10000 chars | Workflow description |

- **Output:** `{session_id, status, message}`
- **File:** `apps/api/app/tools/builtin/workflow_session_tools.py`

#### `workflow_session_get_active`

- **Description:** Get active (in-progress) workflow session
- **Parameters:** None
- **Output:** `{session: {id, status, rawPrompt, workflowId, secretsRequired}}`
- **File:** `apps/api/app/tools/builtin/workflow_session_tools.py`

#### `workflow_session_clarify`

- **Description:** Ask clarifying questions for workflow
- **Parameters:**

  | Name         | Type   | Required | Constraints                   | Description       |
  | ------------ | ------ | -------- | ----------------------------- | ----------------- |
  | `session_id` | string | Yes      | —                             | Session ID        |
  | `questions`  | list   | Yes      | List of `{question, options}` | Questions to ask  |
  | `preamble`   | string | No       | ≤300 chars                    | Introduction text |

- **Output:** `{formatted_questions, question_count, session_id, next_action}`
- **File:** `apps/api/app/tools/builtin/workflow_session_tools.py`

#### `workflow_session_submit_clarification`

- **Description:** Submit answers to clarifying questions
- **Parameters:**

  | Name          | Type   | Required | Constraints | Description      |
  | ------------- | ------ | -------- | ----------- | ---------------- |
  | `session_id`  | string | Yes      | —           | Session ID       |
  | `answers`     | dict   | Yes      | —           | Answer map       |
  | `assumptions` | list   | No       | —           | Assumptions made |

- **Output:** `{advanced, session_id, status}`
- **File:** `apps/api/app/tools/builtin/workflow_session_tools.py`

#### `workflow_session_plan`

- **Description:** Submit workflow plan and advance to provisioning
- **Parameters:**

  | Name         | Type   | Required | Constraints                                                                                           | Description |
  | ------------ | ------ | -------- | ----------------------------------------------------------------------------------------------------- | ----------- |
  | `session_id` | string | Yes      | —                                                                                                     | Session ID  |
  | `plan_json`  | dict   | Yes      | `{trigger, steps, required_agents, required_tools, required_skills, output_destination, description}` | Plan object |

- **Output:** `{advanced, session_id, status}`
- **File:** `apps/api/app/tools/builtin/workflow_session_tools.py`

#### `workflow_session_provision`

- **Description:** Record provisioning and advance to building
- **Parameters:**

  | Name             | Type   | Required | Constraints | Description              |
  | ---------------- | ------ | -------- | ----------- | ------------------------ |
  | `session_id`     | string | Yes      | —           | Session ID               |
  | `agents_created` | list   | No       | —           | Agents that were created |
  | `skills_enabled` | list   | No       | —           | Skills that were enabled |
  | `checklist`      | list   | No       | —           | Provisioning checklist   |

- **Output:** `{advanced, session_id, status}`
- **File:** `apps/api/app/tools/builtin/workflow_session_tools.py`

---

### Content & Pages

#### `page_create`

- **Description:** Create AI-generated HTML dashboard/page
- **Parameters:**

  | Name          | Type   | Required | Constraints   | Description         |
  | ------------- | ------ | -------- | ------------- | ------------------- |
  | `title`       | string | Yes      | 1-200 chars   | Page title          |
  | `description` | string | Yes      | 1-10000 chars | Content description |

- **Output:** `{created, page: {id, title, view_url}}`
- **File:** `apps/api/app/tools/builtin/pages_tools.py`

#### `page_upsert`

- **Description:** Create or update persistent hub page
- **Parameters:**

  | Name                  | Type   | Required | Constraints   | Description         |
  | --------------------- | ------ | -------- | ------------- | ------------------- |
  | `page_key`            | string | Yes      | 1-100 chars   | Unique page key     |
  | `title`               | string | Yes      | 1-200 chars   | Page title          |
  | `content_description` | string | Yes      | 1-10000 chars | Content description |

- **Output:** `{created, updated, page: {id, title, view_url}}`
- **File:** `apps/api/app/tools/builtin/pages_tools.py`

#### `page_edit`

- **Description:** Edit existing page with natural language instruction
- **Parameters:**

  | Name          | Type   | Required | Constraints  | Description      |
  | ------------- | ------ | -------- | ------------ | ---------------- |
  | `page_id`     | string | Yes      | —            | Page ID          |
  | `instruction` | string | Yes      | 1-4000 chars | Edit instruction |

- **Output:** `{edited, page_id, view_url}`
- **File:** `apps/api/app/tools/builtin/pages_tools.py`

---

### Browser Automation

#### `browser_task`

- **Description:** Execute complex browser automation with AI agent
- **Parameters:**

  | Name        | Type    | Required | Constraints      | Description          |
  | ----------- | ------- | -------- | ---------------- | -------------------- |
  | `task`      | string  | Yes      | 1-4000 chars     | Task description     |
  | `max_steps` | integer | No       | 1-50, default 25 | Max automation steps |

- **Output:** `{result, error, _viewer_url}`
- **Requires:** `STEEL_API_KEY`
- **File:** `apps/api/app/tools/builtin/browser_tools.py`

#### `browser_session_info`

- **Description:** Get info about current browser session
- **Parameters:** None
- **Output:** `{active, current_url, viewer_url}`
- **File:** `apps/api/app/tools/builtin/browser_tools.py`

#### `browser_close_session`

- **Description:** Release the current remote browser session
- **Parameters:** None
- **Output:** `{released, message}`
- **File:** `apps/api/app/tools/builtin/browser_tools.py`

---

### User Interaction

#### `request_clarification`

- **Description:** Ask 1-4 structured clarifying questions with MCQ options
- **Parameters:**

  | Name        | Type   | Required | Constraints                   | Description       |
  | ----------- | ------ | -------- | ----------------------------- | ----------------- |
  | `questions` | list   | Yes      | List of `{question, options}` | Questions         |
  | `preamble`  | string | No       | ≤300 chars                    | Introduction text |

- **Output:** `{formatted_questions, question_count, status: "AWAITING_USER_INPUT"}`
- **File:** `apps/api/app/tools/builtin/clarification_tools.py`

---

### Todos & Notes

#### `todo_create`

- **Description:** Create a new todo item
- **Parameters:**

  | Name          | Type   | Required | Constraints                                | Description |
  | ------------- | ------ | -------- | ------------------------------------------ | ----------- |
  | `title`       | string | Yes      | 1-500 chars                                | Todo title  |
  | `description` | string | No       | —                                          | Description |
  | `priority`    | string | No       | `low`, `medium`, `high` (default `medium`) | Priority    |
  | `due_date`    | string | No       | ISO 8601                                   | Due date    |

- **Output:** `{id, title, description, completed, priority, dueDate, message}`
- **File:** `apps/api/app/tools/builtin/bucket_tools.py`

#### `todo_list`

- **Description:** List all todos
- **Parameters:**

  | Name        | Type    | Required | Constraints | Description          |
  | ----------- | ------- | -------- | ----------- | -------------------- |
  | `completed` | boolean | No       | —           | Filter by completion |

- **Output:** `{todos: [{id, title, description, completed, priority, dueDate}]}`
- **File:** `apps/api/app/tools/builtin/bucket_tools.py`

#### `todo_update`

- **Description:** Update an existing todo
- **Parameters:**

  | Name          | Type    | Required | Constraints             | Description       |
  | ------------- | ------- | -------- | ----------------------- | ----------------- |
  | `todo_id`     | string  | Yes      | —                       | Todo ID           |
  | `title`       | string  | No       | 1-500 chars             | New title         |
  | `description` | string  | No       | —                       | New description   |
  | `completed`   | boolean | No       | —                       | Completion status |
  | `priority`    | string  | No       | `low`, `medium`, `high` | New priority      |
  | `due_date`    | string  | No       | ISO 8601 or empty       | New due date      |

- **Output:** `{id, title, description, completed, priority, dueDate, message}`
- **File:** `apps/api/app/tools/builtin/bucket_tools.py`

#### `todo_delete`

- **Description:** Delete a todo
- **Parameters:**

  | Name      | Type   | Required | Constraints | Description |
  | --------- | ------ | -------- | ----------- | ----------- |
  | `todo_id` | string | Yes      | —           | Todo ID     |

- **Output:** `{message}`
- **File:** `apps/api/app/tools/builtin/bucket_tools.py`

#### `note_create`

- **Description:** Create a new note
- **Parameters:**

  | Name      | Type   | Required | Constraints | Description  |
  | --------- | ------ | -------- | ----------- | ------------ |
  | `title`   | string | Yes      | 1-500 chars | Note title   |
  | `content` | string | Yes      | ≥1 char     | Note content |

- **Output:** `{id, title, content, message}`
- **File:** `apps/api/app/tools/builtin/bucket_tools.py`

#### `note_list`

- **Description:** List all notes
- **Parameters:** None
- **Output:** `{notes: [{id, title, content}]}`
- **File:** `apps/api/app/tools/builtin/bucket_tools.py`

#### `note_update`

- **Description:** Update an existing note
- **Parameters:**

  | Name      | Type   | Required | Constraints | Description |
  | --------- | ------ | -------- | ----------- | ----------- |
  | `note_id` | string | Yes      | —           | Note ID     |
  | `title`   | string | No       | 1-500 chars | New title   |
  | `content` | string | No       | —           | New content |

- **Output:** `{id, title, content, message}`
- **File:** `apps/api/app/tools/builtin/bucket_tools.py`

#### `note_delete`

- **Description:** Delete a note
- **Parameters:**

  | Name      | Type   | Required | Constraints | Description |
  | --------- | ------ | -------- | ----------- | ----------- |
  | `note_id` | string | Yes      | —           | Note ID     |

- **Output:** `{message}`
- **File:** `apps/api/app/tools/builtin/bucket_tools.py`

---

### Chat Channels & Connectors

#### `chat_channels_list`

- **Description:** List configured chat channels
- **Parameters:** None
- **Output:** `{channels: [{id, name, kind, connected}]}`
- **File:** `apps/api/app/tools/builtin/chat_channels_tools.py`

#### `connectors_status`

- **Description:** Check which external accounts/services are connected
- **Parameters:** None
- **Output:** `{connectors: {google: {connected, services, details}}, summary}`
- **File:** `apps/api/app/tools/builtin/connectors_tools.py`

---

## API Routes

### Authentication (`/auth`)


| Method | Path                     | Description             | Body                | Response                      |
| ------ | ------------------------ | ----------------------- | ------------------- | ----------------------------- |
| `POST` | `/auth/register`         | Register new user       | `{email, password}` | `{user, tokens}`              |
| `POST` | `/auth/login`            | Login                   | `{email, password}` | `{user, tokens}`              |
| `POST` | `/auth/refresh`          | Refresh access token    | `{refreshToken}`    | `{accessToken, refreshToken}` |
| `POST` | `/auth/logout`           | Logout                  | `{refreshToken}`    | —                             |
| `GET`  | `/auth/google/authorize` | Start Google OAuth flow | —                   | Redirect                      |
| `GET`  | `/auth/google/callback`  | OAuth callback          | —                   | Tokens                        |


### User Profile (`/me`)


| Method | Path                | Description                 |
| ------ | ------------------- | --------------------------- |
| `GET`  | `/me`               | Get current user profile    |
| `PUT`  | `/me`               | Update current user profile |
| `GET`  | `/me/usage`         | Get usage statistics        |
| `GET`  | `/me/usage/ranking` | Get usage rankings          |


### Agents (`/agents`)


| Method   | Path                 | Description              | Body                                                                                                           |
| -------- | -------------------- | ------------------------ | -------------------------------------------------------------------------------------------------------------- |
| `GET`    | `/agents`            | List all agents          | —                                                                                                              |
| `POST`   | `/agents`            | Create agent             | `{name, description, systemPrompt, modelProvider, modelName, enabledToolNames, enabledSkillNames, templateId}` |
| `GET`    | `/agents/{agent_id}` | Get agent details        | —                                                                                                              |
| `PUT`    | `/agents/{agent_id}` | Update agent             | Partial agent fields                                                                                           |
| `DELETE` | `/agents/{agent_id}` | Delete agent             | —                                                                                                              |
| `GET`    | `/agents/providers`  | Get LLM providers/models | —                                                                                                              |
| `GET`    | `/agents/favorites`  | Get favorited agents     | —                                                                                                              |
| `PUT`    | `/agents/favorites`  | Update favorites         | `{agentIds}`                                                                                                   |


### Agent Library (`/agent-library`)


| Method | Path                               | Description                |
| ------ | ---------------------------------- | -------------------------- |
| `GET`  | `/agent-library`                   | Get agent templates        |
| `POST` | `/agent-library`                   | Create template            |
| `POST` | `/agent-library/{template_id}/add` | Add template to workspace  |
| `GET`  | `/agent-library/metrics/adds`      | Get template usage metrics |


### Skills (`/skills`)


| Method | Path                           | Description           |
| ------ | ------------------------------ | --------------------- |
| `GET`  | `/skills`                      | List available skills |
| `GET`  | `/skills/{skill_name}`         | Get skill details     |
| `POST` | `/skills/{skill_name}/enable`  | Enable skill          |
| `POST` | `/skills/{skill_name}/disable` | Disable skill         |
| `POST` | `/skills/{skill_name}/install` | Install skill         |


### Tools (`/tools`)


| Method | Path     | Description                 |
| ------ | -------- | --------------------------- |
| `GET`  | `/tools` | List all tools with schemas |


### User Tools (`/user-tools`)


| Method   | Path                    | Description        |
| -------- | ----------------------- | ------------------ |
| `GET`    | `/user-tools`           | List custom tools  |
| `POST`   | `/user-tools`           | Create custom tool |
| `GET`    | `/user-tools/{tool_id}` | Get custom tool    |
| `PUT`    | `/user-tools/{tool_id}` | Update custom tool |
| `DELETE` | `/user-tools/{tool_id}` | Delete custom tool |


### Conversations (`/conversations`)


| Method   | Path                  | Description         | Body                              |
| -------- | --------------------- | ------------------- | --------------------------------- |
| `GET`    | `/conversations`      | List conversations  | —                                 |
| `POST`   | `/conversations`      | Create conversation | `{title, agentId, channel, mode}` |
| `GET`    | `/conversations/{id}` | Get conversation    | —                                 |
| `PUT`    | `/conversations/{id}` | Update (rename)     | `{title}`                         |
| `DELETE` | `/conversations/{id}` | Delete conversation | —                                 |


### Messages (`/conversations/{id}/messages`)


| Method | Path                           | Description                    | Body                                     | Response                                                      |
| ------ | ------------------------------ | ------------------------------ | ---------------------------------------- | ------------------------------------------------------------- |
| `GET`  | `/conversations/{id}/messages` | Get messages                   | —                                        | `{messages}`                                                  |
| `POST` | `/conversations/{id}/messages` | Send message & get AI response | `{role, content, attachments, mentions}` | SSE stream (message, artifact, tool_call, tool_result events) |


### Workflows (`/workflows`)


| Method   | Path                            | Description              |
| -------- | ------------------------------- | ------------------------ |
| `GET`    | `/workflows`                    | List workflows           |
| `POST`   | `/workflows`                    | Create workflow          |
| `GET`    | `/workflows/{id}`               | Get workflow             |
| `PUT`    | `/workflows/{id}`               | Update workflow          |
| `DELETE` | `/workflows/{id}`               | Delete workflow          |
| `POST`   | `/workflows/{id}/run`           | Run workflow             |
| `GET`    | `/workflows/{id}/runs`          | Get run history          |
| `GET`    | `/workflows/{id}/runs/{run_id}` | Get specific run         |
| `POST`   | `/workflows/clarify`            | Get clarifying questions |
| `PUT`    | `/workflows/{id}/regenerate`    | Regenerate graph with AI |


### Workflow Builder (`/workflow-builder`)


| Method | Path                                     | Description                   |
| ------ | ---------------------------------------- | ----------------------------- |
| `POST` | `/workflow-builder`                      | Start Smart Builder session   |
| `GET`  | `/workflow-builder/{session_id}/stream`  | SSE stream for builder events |
| `POST` | `/workflow-builder/{session_id}/clarify` | Submit MCQ answers            |
| `GET`  | `/workflow-builder/{session_id}/status`  | Get session status            |


### Workflow Sessions (`/workflow-sessions`)


| Method | Path                                | Description          |
| ------ | ----------------------------------- | -------------------- |
| `POST` | `/workflow-sessions`                | Start session        |
| `GET`  | `/workflow-sessions/{id}`           | Get session          |
| `POST` | `/workflow-sessions/{id}/clarify`   | Ask questions        |
| `POST` | `/workflow-sessions/{id}/plan`      | Submit plan          |
| `POST` | `/workflow-sessions/{id}/provision` | Record provisioning  |
| `POST` | `/workflow-sessions/{id}/build`     | Build workflow graph |


### Workflow Library (`/workflow-library`)


| Method | Path                         | Description               |
| ------ | ---------------------------- | ------------------------- |
| `GET`  | `/workflow-library`          | Get workflow templates    |
| `POST` | `/workflow-library`          | Create template           |
| `POST` | `/workflow-library/{id}/add` | Add template to workspace |


### Pages (`/pages`)


| Method   | Path          | Description |
| -------- | ------------- | ----------- |
| `GET`    | `/pages`      | List pages  |
| `POST`   | `/pages`      | Create page |
| `GET`    | `/pages/{id}` | Get page    |
| `PUT`    | `/pages/{id}` | Update page |
| `DELETE` | `/pages/{id}` | Delete page |


### Notifications (`/notifications`)


| Method   | Path                       | Description         |
| -------- | -------------------------- | ------------------- |
| `GET`    | `/notifications`           | List notifications  |
| `POST`   | `/notifications/{id}/read` | Mark as read        |
| `DELETE` | `/notifications/{id}`      | Delete notification |


### Todos (`/todos`)


| Method   | Path          | Description |
| -------- | ------------- | ----------- |
| `GET`    | `/todos`      | List todos  |
| `POST`   | `/todos`      | Create todo |
| `GET`    | `/todos/{id}` | Get todo    |
| `PUT`    | `/todos/{id}` | Update todo |
| `DELETE` | `/todos/{id}` | Delete todo |


### Notes (`/notes`)


| Method   | Path          | Description |
| -------- | ------------- | ----------- |
| `GET`    | `/notes`      | List notes  |
| `POST`   | `/notes`      | Create note |
| `GET`    | `/notes/{id}` | Get note    |
| `PUT`    | `/notes/{id}` | Update note |
| `DELETE` | `/notes/{id}` | Delete note |


### Calendar (`/calendar`)


| Method  | Path                              | Description             |
| ------- | --------------------------------- | ----------------------- |
| `PATCH` | `/calendar/username`              | Set calendar username   |
| `GET`   | `/calendar/dashboard`             | Get dashboard stats     |
| `GET`   | `/calendar/availabilities`        | List availability slots |
| `POST`  | `/calendar/availabilities`        | Create availability     |
| `GET`   | `/calendar/availabilities/{id}`   | Get availability        |
| `PATCH` | `/calendar/availabilities/{id}`   | Update availability     |
| `GET`   | `/calendar/event-types`           | List event types        |
| `POST`  | `/calendar/event-types`           | Create event type       |
| `GET`   | `/calendar/event-types/{id}`      | Get event type          |
| `PATCH` | `/calendar/event-types/{id}`      | Update event type       |
| `GET`   | `/calendar/bookings`              | List bookings           |
| `GET`   | `/calendar/bookings/{id}`         | Get booking             |
| `POST`  | `/calendar/bookings/{id}/confirm` | Confirm booking         |
| `POST`  | `/calendar/bookings/{id}/cancel`  | Cancel booking          |


### Public Calendar (`/cal`)


| Method | Path                   | Description              |
| ------ | ---------------------- | ------------------------ |
| `GET`  | `/cal/{username}`      | Get public calendar page |
| `POST` | `/cal/{username}/book` | Create booking           |


### Chat Channels (`/settings/chat-channels`)


| Method   | Path                           | Description    |
| -------- | ------------------------------ | -------------- |
| `GET`    | `/settings/chat-channels`      | List channels  |
| `POST`   | `/settings/chat-channels`      | Create channel |
| `PUT`    | `/settings/chat-channels/{id}` | Update channel |
| `DELETE` | `/settings/chat-channels/{id}` | Delete channel |


### Webhooks (`/webhooks`)


| Method | Path                         | Description                   |
| ------ | ---------------------------- | ----------------------------- |
| `POST` | `/webhooks/telegram`         | Receive Telegram messages     |
| `POST` | `/webhooks/meeting`          | Meeting transcription webhook |
| `POST` | `/webhooks/meeting/callback` | Meeting callback              |


### Memory (`/memory`)


| Method   | Path             | Description     |
| -------- | ---------------- | --------------- |
| `GET`    | `/memory`        | List memories   |
| `POST`   | `/memory`        | Add memory      |
| `DELETE` | `/memory/{id}`   | Delete memory   |
| `POST`   | `/memory/search` | Search memories |


### Cron (`/cron`)


| Method   | Path         | Description     |
| -------- | ------------ | --------------- |
| `GET`    | `/cron`      | List cron jobs  |
| `GET`    | `/cron/{id}` | Get cron job    |
| `PUT`    | `/cron/{id}` | Update cron job |
| `DELETE` | `/cron/{id}` | Delete cron job |


### Gmail Agent (`/gmail-agent`)


| Method | Path                           | Description          |
| ------ | ------------------------------ | -------------------- |
| `GET`  | `/gmail-agent/auth-required`   | Check if auth needed |
| `POST` | `/gmail-agent/delegated-query` | Query Gmail agent    |


### Other Routes


| Method | Path                | Description                |
| ------ | ------------------- | -------------------------- |
| `GET`  | `/health`           | Health check               |
| `GET`  | `/mentions`         | Get mentions               |
| `POST` | `/uploads`          | Upload file                |
| `GET`  | `/workspace`        | Get workspace info         |
| `GET`  | `/workspace/config` | Get workspace config       |
| `POST` | `/phone/verify`     | Verify phone number        |
| `POST` | `/phone/confirm`    | Confirm phone verification |


### Admin Routes (`/admin`)


| Method   | Path                          | Description          |
| -------- | ----------------------------- | -------------------- |
| `GET`    | `/admin/agent-library`        | List templates       |
| `POST`   | `/admin/agent-library`        | Create template      |
| `GET`    | `/admin/agent-library/{id}`   | Get template         |
| `PUT`    | `/admin/agent-library/{id}`   | Update template      |
| `DELETE` | `/admin/agent-library/{id}`   | Delete template      |
| `GET`    | `/admin/users`                | List users           |
| `GET`    | `/admin/users/{id}`           | Get user             |
| `PUT`    | `/admin/users/{id}`           | Update user          |
| `POST`   | `/admin/users/{id}/balance`   | Set balance          |
| `POST`   | `/admin/users/{id}/plan`      | Set plan             |
| `GET`    | `/admin/usage`                | Usage analytics      |
| `GET`    | `/admin/social-build/metrics` | Social build metrics |


---

## External Integrations


| #   | Service                 | Purpose                                     | Auth/Secret                | File                                      |
| --- | ----------------------- | ------------------------------------------- | -------------------------- | ----------------------------------------- |
| 1   | **Google OAuth 2.0**    | Gmail, Calendar, Drive                      | OAuth 2.0 flow             | `app/services/google_oauth_service.py`    |
| 2   | **Notion**              | Search, pages, databases via Nango         | OAuth 2.0 (Nango)          | `app/services/notion_nango_actions_catalog.py` |
| 3   | **Slack**               | Notifications via webhooks                  | `SLACK_WEBHOOK_URL`        | `app/tools/builtin/notification_tools.py` |
| 4   | **Discord**             | Notifications via webhooks                  | `DISCORD_WEBHOOK_URL`      | `app/tools/builtin/notification_tools.py` |
| 5   | **Telegram**            | Bot messaging                               | Per-channel config         | `app/tools/builtin/telegram_tools.py`     |
| 6   | **X/Twitter API v2**    | Tweet fetch, search, timeline               | `X_BEARER_TOKEN`           | `app/tools/builtin/twitter_tools.py`      |
| 16  | **Buffer API v1**       | Social profile analytics, sent post metrics | `BUFFER_ACCESS_TOKEN`      | `app/tools/builtin/buffer_tools.py`       |
| 7   | **OpenAI**              | Chat completions, GPT-4, embeddings, vision | `OPENAI_API_KEY`           | Multiple files                            |
| 8   | **Exa Search**          | Web search (primary)                        | `EXA_API_KEY`              | `app/tools/builtin/web_tools.py`          |
| 9   | **Tavily Search**       | Web search (fallback)                       | `TAVILY_API_KEY`           | `app/tools/builtin/web_tools.py`          |
| 10  | **Serper**              | Google Search API                           | `SERPER_API_KEY`           | `app/tools/builtin/scraping_tools.py`     |
| 11  | **Firecrawl**           | Web scraping & crawling                     | `FIRECRAWL_API_KEY`        | `app/tools/builtin/scraping_tools.py`     |
| 12  | **Steel.dev**           | Browser automation                          | `STEEL_API_KEY`            | `app/tools/builtin/browser_tools.py`      |
| 13  | **LangChain/LangGraph** | LLM orchestration                           | —                          | `app/llm/langgraph/`                      |
| 14  | **Prisma ORM**          | MongoDB database                            | `DATABASE_URL`             | `app/db/client.py`                        |
| 15  | **SMTP**                | Outbound email                              | `SMTP_HOST/PORT/USER/PASS` | `app/tools/builtin/email_tools.py`        |


---

## Agents

The system includes pre-configured sub-agents for specialized tasks:

| Agent | Description | Tools Enabled |
| ---- | ----------- | -------------- |
| **Notion Manager** | Specialized in managing Notion workspaces - create, update, search, and delete data | `notion_search`, `notion_query_database`, `notion_get_page`, `notion_create_page`, `notion_update_page`, `notion_append_blocks`, `notion_get_block_children`, `notion_create_database`, `memory_search`, `memory_add` |
| **Twitter Lookup** | Fetch, search, and analyze tweets from X (Twitter) | `twitter_fetch_tweet`, `twitter_search`, `twitter_user_timeline`, `twitter_batch_lookup`, `twitter_conversation_count`, `memory_search`, `memory_add` |
| **Gmail Agent** | Read, search, and send emails via Gmail | `gmail_list_emails`, `gmail_get_email`, `gmail_send_email`, `gmail_search_emails`, `send_email_from_app` |
| **Calendar Agent** | Manage Google Calendar events | `gcal_list_events`, `gcal_get_event`, `gcal_create_event`, `gcal_update_event`, `gcal_delete_event` |
| **Meeting Summarizer** | Generate concise bullet-point summaries from meeting transcripts | Default tools + `summarize` skill |
| **Page Builder** | Create AI-generated HTML dashboards and pages | `page_create`, `page_upsert`, `page_edit` |
| **Researcher** | Web search and content extraction | `web_search`, `serper_search`, `firecrawl_scrape`, `firecrawl_crawl`, `http_request` |

Users can also create custom agents via the `/agents` API or in the UI.


---

## Schema Definitions

All input/output schemas use **Pydantic BaseModel** with field validation.

**Key schema files** in `apps/api/app/schemas/`:


| File               | Purpose                        |
| ------------------ | ------------------------------ |
| `agents.py`        | Agent creation/update requests |
| `conversations.py` | Conversation CRUD              |
| `workflows.py`     | Workflow schemas               |
| `messages.py`      | Message and attachment schemas |
| `user.py`          | User profile schema            |
| `auth.py`          | Auth request/response schemas  |
| `calendar.py`      | Calendar and booking schemas   |


---

## Architecture Patterns


| Pattern                          | Description                                                                        | File                                            |
| -------------------------------- | ---------------------------------------------------------------------------------- | ----------------------------------------------- |
| **Tool Context**                 | `ToolContext` passed to every tool: `user_id`, `agent_id`, `conversation_id`       | `app/tools/types.py`                            |
| **Tool Registry**                | Central registry for validation and invocation                                     | `app/tools/registry.py`, `app/tools/factory.py` |
| **Streaming Responses**          | Server-Sent Events (SSE) for chat, builder, workflow runs                          | `app/api/routes/conversations.py`               |
| **Multi-stage Workflow Builder** | Session-based stateful builder: clarify → plan → provision → build → verify → test | `app/services/workflow_creation_service.py`     |
| **Secret Management**            | User-scoped encrypted secrets for external API keys                                | `app/services/secrets_service.py`               |
| **Usage Tracking**               | Logs every tool invocation with duration and cost tracking                         | `app/services/usage_event_service.py`           |


