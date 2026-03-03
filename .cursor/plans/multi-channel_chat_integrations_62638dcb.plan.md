---
name: Multi-channel Chat Integrations
overview: Add user-configurable Telegram/Discord and other chat channels in Settings, wire them into the main agent so it can send and receive messages via those channels, and reuse existing email, search, and web capabilities to answer queries across channels.
todos:
  - id: schema-api-chat-channels
    content: Add DB models and Settings API for chat channels (Telegram/Discord/etc.)
    status: completed
  - id: telegram-discord-tools
    content: Implement outbound tools for Telegram (telegram_send_message) and reuse notification_send for Discord/webhooks
    status: completed
  - id: chat-router-service
    content: Create a chat_router service to route inbound Telegram messages into conversations and main agent
    status: completed
  - id: settings-ui-chat-channels
    content: Add Chat Channels section in Settings UI for managing Telegram/Discord channels
    status: completed
  - id: main-agent-prompt-chat
    content: Update Main Agent prompt to reason about and use chat channels appropriately
    status: completed
  - id: workflow-integration-chat
    content: Extend Workflow Manager + templates to support sending alerts via Telegram/Discord chat channels
    status: completed
isProject: false
---

# Multi-Channel Chat Integrations (Telegram, Discord, etc.)

## Goals

- Let users register their own external chat channels (Telegram, Discord, and similar) in **Settings**.
- Treat these as **first-class chat endpoints** for the main agent:
  - **Outbound**: main agent can send messages and notifications to those channels.
  - **Inbound**: users can message the agent from those channels; messages are routed into conversations.
- Reuse existing capabilities (email tools, web_search/http_request, memory, workflows) so answers from any channel are as rich as in the web UI.
- Keep initial integrations **webhook-style** (user pastes tokens/IDs, we call platform APIs directly).

---

## High-Level Architecture

```mermaid
flowchart LR
  userWeb["User (Web UI)"]
  userTelegram["User (Telegram)"]
  userDiscord["User (Discord)"]

  settingsPage["Settings - Chat Channels UI"]
  apiSettings["/settings/chat-channels API"]
  db["DB: ChatChannel + Credentials"]

  tgWebhook["Telegram Webhook Endpoint"]
  dcWebhook["Discord Interaction/Webhook Endpoint"]

  router["Main Agent Router"]
  convo["Conversations & Messages"]

  tools["Existing Tools: web_search, gmail_*, send_email_from_app, workflows, etc."]

  userWeb --> settingsPage --> apiSettings --> db

  userTelegram --> tgWebhook --> router
  userDiscord --> dcWebhook --> router

  router --> convo
  router --> tools
  convo --> userWeb
  convo --> tgWebhook
  convo --> dcWebhook
```



---

## Backend Data Model & Settings API

1. **New Prisma Models** (in `apps/api/prisma/schema.prisma`)
  - `ChatChannel`:
    - `id: String @id @default(cuid())`
    - `userId: String` → link to `User`
    - `kind: String` → e.g. `telegram`, `discord`
    - `displayName: String` → user-facing name, e.g. `"Personal Telegram"`
    - `isEnabled: Boolean @default(true)`
    - Timestamps
  - `ChatChannelSecret` (or reuse existing secrets infra):
    - `channelId: String` → FK to `ChatChannel`
    - Encrypted credentials/IDs, e.g. `botToken`, `chatId`, `webhookUrl`, etc.
2. **Settings API** (`apps/api/app/api/routes/...`)
  - Add `chat_channels.py` router with endpoints:
    - `GET /settings/chat-channels` → list channels for current user.
    - `POST /settings/chat-channels` → create new channel.
    - `PUT /settings/chat-channels/{id}` → update `displayName`, `isEnabled`, maybe credentials.
    - `DELETE /settings/chat-channels/{id}` → remove channel.
  - Pydantic schemas in `[apps/api/app/schemas/settings.py]` (or new `chat_channels.py`):
    - `ChatChannelPublic` (id, kind, displayName, isEnabled, createdAt).
    - `ChatChannelCreateRequest` (kind, displayName, credential fields).
  - On create/update: encrypt and store secrets in `ChatChannelSecret` (using same crypto utilities as Google OAuth).
3. **Credential Layout per Platform**
  - **Telegram**:
    - `botToken` (string)
    - `chatId` (string) – the channel/user to talk to.
  - **Discord**:
    - Either `webhookUrl` (simpler) or bot token + channel id; start with webhook URL.
  - Extensible design: `config: Json` column for per-kind config, plus secret fields in `ChatChannelSecret`.

---

## Inbound Message Handling (Telegram & Discord)

1. **Telegram Webhook Endpoint**
  - New FastAPI route: `POST /webhooks/telegram/{userToken}` or similar.
  - In Settings when the user adds a Telegram channel:
    - We generate a **secret path segment** (e.g. `telegramWebhookToken`) to verify the source.
    - User config instruction in UI: set their bot webhook URL to our endpoint.
  - Handler responsibilities:
    - Validate the `userToken` → resolve to `ChatChannel` + `userId`.
    - Parse Telegram update JSON, extract `chat_id`, `text`.
    - Ensure `chat_id` matches stored `chatId` (or store first time and bind).
    - Find or create a `Conversation` associated with `(userId, channelId)`
      - Maybe `Conversation.source = "telegram"` and `sourceChannelId = chatId`.
    - Create a `Message` with role `user` and the text.
    - Call existing `runTurn` / `runTurnStream` logic for the main agent, and capture assistant text.
    - Send response back via Telegram API (`sendMessage`) using the stored `botToken`.
2. **Discord Webhook / Interaction Endpoint**
  - Start with **incoming webhook URL** only (outbound notifications), then optionally add full interaction support.
  - Option A (simpler, outbound only for now):
    - For inbound chat we’d need a bot and gateway/interaction handling, which is significantly more work.
    - Given your answer (both directions) we design:
      - For v1, allow **outbound notifications** via webhook (e.g. for workflow alerts).
      - Defer full inbound chatting via Discord bot to a later phase (document that in plan).
3. **Message Routing to Main Agent**
  - Introduce a small service module, e.g. `[apps/api/app/services/chat_router.py]`:
    - `route_incoming_message(user_id, source, channel_id, text)`:
      - Finds/creates `Conversation` tagged with `{source, channel_id}`.
      - Appends a user `Message`.
      - Invokes main agent turn (existing `chat_run_service`) and returns the assistant reply.
    - This centralizes how external channels talk to the main agent.

---

## Outbound Notifications & Replies

1. **Use Existing Tools Where Possible**
  - `notification_send` already supports `webhook` with `webhookUrl` → good fit for Discord (and generic webhooks).
  - For Telegram, we’ll add a dedicated tool:
    - `telegram_send_message` in `[apps/api/app/tools/builtin/telegram_tools.py]`:
      - Input: `channel_id` (ChatChannel id or Telegram chat id), `text`.
      - Looks up channel config/secret, calls Telegram `sendMessage`.
2. **Main Agent Awareness of Chat Channels**
  - Add a small helper tool `chat_channels_list`:
    - Returns the user’s configured channels with kind & displayName.
  - Update Main Agent prompt to mention it can:
    - "List available chat channels".
    - "Send notifications via Discord/Twitter/Telegram using the appropriate tools".
3. **Workflow Integration**
  - Extend starter templates and Workflow Manager instructions to use chat channels:
    - For alerts: choose between email and chat channel (`telegram_send_message` / `notification_send`).
    - Use variables like `telegram_channel_id` or `discord_webhook_url` populated from Settings (or Start node variables) when building workflows.

---

## Settings UI Changes (Frontend)

1. **Add Chat Channels Section**
  - In `[apps/web/src/app/(app)/settings/page.tsx]` and `[apps/web/src/features/settings]`:
    - New panel: **Chat Channels** with list + add/edit/delete.
  - Channel list item:
    - Icon (Telegram, Discord, generic).
    - `displayName`, `kind`, enabled toggle.
    - Edit & delete buttons.
2. **Add Channel Dialog**
  - Fields based on selected kind:
    - **Common**: `displayName`, enabled
    - **Telegram**: `Bot token`, `Chat id`, generated webhook URL (read-only) + copy button.
    - **Discord**: `Webhook URL` (for outbound only in v1).
  - Use separate forms per kind with validation.
3. **Chat Channel API Client**
  - New module `[apps/web/src/features/settings/api/chat-channels-api.ts]`:
    - `listChatChannels()`, `createChatChannel()`, `updateChatChannel()`, `deleteChatChannel()`.
  - Types: `ChatChannelPublic` matching backend.
4. **UX Details**
  - Clear instructions on how to configure Telegram/Discord:
    - Telegram: steps to create bot, get token, set webhook.
    - Discord: how to create a channel webhook and paste URL.
  - Show warnings that tokens/URLs are sensitive.

---

## Main Agent Prompt Update

1. **Augment Main Agent Prompt** (already centralized in `ensure_main_agent`):
  - Add a section:
    - "AVAILABLE CHAT CHANNELS: You can send notifications or responses via web UI, email, Telegram, and Discord when configured. Use `chat_channels_list` and the Telegram/Discord tools to reach the user on their preferred channel."
  - Clarify behavior:
    - Prefer web UI for interactive back-and-forth.
    - Use Telegram/Discord for alerts, summaries, or when explicitly requested.
    - Ensure the query is appropriate before delegating to another agent.

---

## Security & Secrets

- Store chat tokens/IDs encrypted using existing AES utilities (`derive_aes256_key`, `encrypt_str`, `decrypt_str`).
- Never expose raw tokens or webhook URLs via public APIs – only show masked hints in UI.
- Validate inbound webhook tokens with per-channel secret, not just chat ids.

---

## Phased Implementation Plan

1. **Phase 1: Data & API**
  - Add `ChatChannel` & secret storage to Prisma and migrate DB.
  - Implement `/settings/chat-channels` CRUD API.
  - Implement `chat_channels_list` tool.
2. **Phase 2: Outbound Integrations**
  - Implement `telegram_send_message` tool.
  - Wire Discord outbound via existing `notification_send` (webhook channel) using stored webhook URL.
  - Update Workflow Manager + templates to optionally use these for alerts.
3. **Phase 3: Inbound Telegram Chat**
  - Add Telegram webhook endpoint + routing logic to main agent via `chat_router` service.
  - Create conversations & messages from Telegram, send replies back.
4. **Phase 4: Inbound Discord Chat (optional, more complex)**
  - If desired, add a Discord bot with interaction gateway and similar routing.
5. **Phase 5: Main Agent & UI Polish**
  - Update main agent prompt to mention chat channels and tools explicitly.
  - Refine Settings UI with good instructions and status indicators (connected/partial error).

---

## Files to Touch

- Backend:
  - `[apps/api/prisma/schema.prisma]` – add `ChatChannel` and secrets.
  - `[apps/api/app/schemas/settings.py]` (or new) – add chat channel schemas.
  - `[apps/api/app/api/routes/chat_channels.py]` – new router.
  - `[apps/api/app/tools/builtin/telegram_tools.py]` – `telegram_send_message` tool.
  - `[apps/api/app/tools/builtin/notification_tools.py]` – ensure generic webhook usage for Discord.
  - `[apps/api/app/tools/builtin/workflows_tools.py]` – may reuse for workflow-related notifications.
  - `[apps/api/app/services/chat_router.py]` – new service for external channel message routing.
  - `[apps/api/app/services/agent_service.py]` – tweak Main Agent prompt to mention chat channels.
  - `[apps/api/app/api/routes/webhooks_telegram.py]` – new inbound endpoint.
- Frontend:
  - `[apps/web/src/app/(app)/settings/page.tsx]` – new Chat Channels section.
  - `[apps/web/src/features/settings/api/chat-channels-api.ts]` – API client.
  - `[apps/web/src/features/settings/components/ChatChannelsPanel.tsx]` – UI component for managing channels.

This plan gives you a clear path to letting users add Telegram/Discord channels in Settings, have the main agent send and receive messages there, and still leverage all existing tools (email, web search, workflows) to answer across channels.