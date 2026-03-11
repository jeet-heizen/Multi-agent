import json
import logging

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from prisma.models import User

from app.api.deps import get_current_user
from app.schemas.conversations import (
    ConversationCreateRequest,
    ConversationPublic,
    ConversationUpdateRequest,
)
from app.schemas.messages import (
    MentionItem,
    MessageCreateRequest,
    MessagePublic,
    coerce_message_role,
    parse_metadata,
)
from app.db.client import prisma
from app.llm.langgraph.supervisor import stream_events_from_app
from app.services.chat_run_service import ChatRunError, build_conversation_turn_app
from app.services.conversation_service import (
    ConversationError,
    create_conversation,
    delete_conversation,
    get_conversation,
    list_conversations,
    rename_conversation,
)
from app.services.message_service import MessageError, add_user_message, list_messages
from app.services.credit_service import check_and_reset_monthly, deduct_credit
from app.core.settings import settings
from app.services.reviewer_service import review_response
from app.services.title_service import generate_title
from app.services.browser_session_service import get_or_create_session
from app.llm.langgraph.usage_tracker import RunUsageTracker
from app.services.usage_service import log_usage

router = APIRouter()

logger = logging.getLogger(__name__)

_ARTIFACT_TOOLS: dict[str, str] = {
    "gcal_create_event": "calendar_event_created",
    "gcal_update_event": "calendar_event_updated",
    "gcal_delete_event": "calendar_event_deleted",
    "gmail_send_email": "email_sent",
    "send_email_from_app": "email_sent",
    "page_create": "page_created",
    "page_edit": "page_edited",
    "create_workflow": "workflow_created",
    "workflow_build": "workflow_created",
    "workflow_run": "workflow_run",
    "workflow_update": "workflow_updated",
    "cron_create": "cron_created",
    "todo_create": "todo_created",
    "note_create": "note_created",
    "telegram_send_message": "message_sent",
}


def _build_artifact(tool_name: str, result: dict, args: dict) -> dict | None:
    """Build an artifact card payload from a tool result, or None if not applicable."""
    card_type = _ARTIFACT_TOOLS.get(tool_name)
    if not card_type or not isinstance(result, dict) or result.get("error"):
        return None
    return {"type": card_type, "tool": tool_name, "data": result, "args": args}


_TITLE_PREFIX_TO_CHANNEL = {
    "[telegram]": "telegram",
    "[discord]": "discord",
    "[cron]": "cron",
    "[workflow]": "workflow",
}


def _resolve_channel(conversation) -> str:
    """Return the channel for a conversation, inferring from title prefix for legacy records."""
    channel = getattr(conversation, "channel", "web") or "web"
    if channel != "web":
        return channel
    # Infer from title prefix for old records that pre-date the channel field
    title = (conversation.title or "").lower()
    for prefix, ch in _TITLE_PREFIX_TO_CHANNEL.items():
        if title.startswith(prefix):
            return ch
    return "web"


async def _build_mention_context(mentions: list[MentionItem], user_id: str) -> str | None:
    """Fetch content for @mentioned entities and format as AI context."""
    if not mentions:
        return None
    parts: list[str] = ["The user is referencing the following items via @mentions. Use these when fulfilling the request:\n"]
    for mention in mentions:
        if mention.type == "page":
            page = await prisma.page.find_unique(where={"id": mention.id})
            if page and page.userId == user_id:
                html_preview = (page.htmlContent or "")[:3000]
                parts.append(
                    f'--- PAGE: "{mention.name}" (id: {mention.id}) ---\n'
                    f"Current HTML content (truncated to 3000 chars):\n{html_preview}\n"
                    f'To edit this page use the `page_edit` tool with page_id="{mention.id}".\n'
                )
        elif mention.type == "workflow":
            wf = await prisma.workflow.find_unique(where={"id": mention.id})
            if wf and wf.userId == user_id:
                parts.append(
                    f'--- WORKFLOW: "{mention.name}" (id: {mention.id}) ---\n'
                    f"Trigger: {wf.triggerType}, Enabled: {wf.enabled}\n"
                    f'To run this workflow use the `workflow_run` tool with workflow_id="{mention.id}".\n'
                    f'To update this workflow use the `workflow_update` tool with workflow_id="{mention.id}".\n'
                )
    return "\n".join(parts) if len(parts) > 1 else None


@router.get("", response_model=list[ConversationPublic])
async def get_conversations(current_user: User = Depends(get_current_user)) -> list[ConversationPublic]:
    conversations = await list_conversations(user_id=current_user.id)
    return [
        ConversationPublic(
            id=c.id,
            agentId=c.agentId,
            title=c.title,
            channel=_resolve_channel(c),
            createdAt=c.createdAt,
            updatedAt=c.updatedAt,
        )
        for c in conversations
    ]


@router.post("", response_model=ConversationPublic, status_code=status.HTTP_201_CREATED)
async def post_conversation(
    payload: ConversationCreateRequest,
    current_user: User = Depends(get_current_user),
) -> ConversationPublic:
    try:
        conversation = await create_conversation(
            user_id=current_user.id,
            agent_id=payload.agentId,
            title=payload.title,
            channel=payload.channel,
        )
    except ConversationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    return ConversationPublic(
        id=conversation.id,
        agentId=conversation.agentId,
        title=conversation.title,
        channel=_resolve_channel(conversation),
        createdAt=conversation.createdAt,
        updatedAt=conversation.updatedAt,
    )


@router.get("/{conversation_id}", response_model=ConversationPublic)
async def get_conversation_by_id(conversation_id: str, current_user: User = Depends(get_current_user)) -> ConversationPublic:
    conversation = await get_conversation(user_id=current_user.id, conversation_id=conversation_id)
    if conversation is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")
    return ConversationPublic(
        id=conversation.id,
        agentId=conversation.agentId,
        title=conversation.title,
        channel=_resolve_channel(conversation),
        createdAt=conversation.createdAt,
        updatedAt=conversation.updatedAt,
    )


@router.get("/{conversation_id}/messages", response_model=list[MessagePublic])
async def get_conversation_messages(
    conversation_id: str,
    current_user: User = Depends(get_current_user),
) -> list[MessagePublic]:
    try:
        messages = await list_messages(user_id=current_user.id, conversation_id=conversation_id)
    except MessageError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    return [
        MessagePublic(
            id=m.id,
            role=coerce_message_role(m.role),
            content=m.content,
            metadata=parse_metadata(m.metadata),
            createdAt=m.createdAt,
        )
        for m in messages
    ]


@router.patch("/{conversation_id}", response_model=ConversationPublic)
async def patch_conversation(
    conversation_id: str,
    payload: ConversationUpdateRequest,
    current_user: User = Depends(get_current_user),
) -> ConversationPublic:
    try:
        conversation = await rename_conversation(user_id=current_user.id, conversation_id=conversation_id, title=payload.title)
    except ConversationError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    return ConversationPublic(
        id=conversation.id,
        agentId=conversation.agentId,
        title=conversation.title,
        channel=_resolve_channel(conversation),
        createdAt=conversation.createdAt,
        updatedAt=conversation.updatedAt,
    )


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation_route(
    conversation_id: str,
    current_user: User = Depends(get_current_user),
) -> None:
    try:
        await delete_conversation(user_id=current_user.id, conversation_id=conversation_id)
    except ConversationError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))


@router.post("/{conversation_id}/messages", response_model=MessagePublic, status_code=status.HTTP_201_CREATED)
async def post_user_message(
    conversation_id: str,
    payload: MessageCreateRequest,
    current_user: User = Depends(get_current_user),
) -> MessagePublic:
    try:
        message = await add_user_message(
            user_id=current_user.id,
            conversation_id=conversation_id,
            content=payload.content,
        )
    except MessageError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    return MessagePublic(
        id=message.id,
        role=coerce_message_role(message.role),
        content=message.content,
        metadata=parse_metadata(message.metadata),
        createdAt=message.createdAt,
    )


@router.post("/{conversation_id}/run")
async def run_chat_turn(
    conversation_id: str,
    payload: MessageCreateRequest,
    current_user: User = Depends(get_current_user),
) -> StreamingResponse:
    # Check and reset monthly credits if needed, then enforce credit limit
    user = await check_and_reset_monthly(current_user)
    if user.credits <= 0:
        raise HTTPException(status_code=status.HTTP_402_PAYMENT_REQUIRED, detail="No credits remaining. Please upgrade your plan.")

    try:
        await add_user_message(
            user_id=current_user.id,
            conversation_id=conversation_id,
            content=payload.content,
        )
    except MessageError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))

    mention_context = await _build_mention_context(payload.mentions, user_id=current_user.id)

    chat_usage = RunUsageTracker()

    try:
        app, input_state = await build_conversation_turn_app(
            user_id=current_user.id,
            conversation_id=conversation_id,
            extra_context=mention_context,
            usage_tracker=chat_usage,
        )
    except ChatRunError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    conversation = await get_conversation(user_id=current_user.id, conversation_id=conversation_id)
    needs_title = conversation is not None and not conversation.title
    agent_id = getattr(conversation, "agentId", None) if conversation is not None else None

    async def stream():
        acc: list[str] = []
        activities: list[dict[str, object]] = []
        artifacts: list[dict[str, object]] = []
        tool_args_cache: dict[str, dict] = {}
        mcq_override: str | None = None  # Set if a delegate returns MCQ questions
        reviewer_usage = RunUsageTracker()
        title_usage = RunUsageTracker()
        async for ev in stream_events_from_app(app, input_state):
            ev_type = ev.get("type")
            if ev_type == "token":
                acc.append(ev["value"])
                yield f"data: {ev['value']}\n\n"
            elif ev_type in ("tool_start", "tool_end", "delegate_start", "delegate_end"):
                # Capture MCQ content from delegate results
                if ev_type == "delegate_end" and "mcq_content" in ev:
                    mcq_override = ev["mcq_content"]
                # Cache tool args for artifact building, and open browser panel
                # as early as possible for long-running browser tasks.
                if ev_type == "tool_start":
                    tool_name = ev.get("tool", "")
                    tool_args_cache[tool_name] = ev.get("args", {})
                    # For browser_task, eagerly ensure a Steel session exists and
                    # emit a browser panel event so the user sees live execution.
                    # get_or_create_session is now safe for warm-up because
                    # session liveness accepts non-terminal startup statuses.
                    if tool_name == "browser_task":
                        try:
                            _, _, viewer_url = await get_or_create_session(current_user.id)
                        except Exception:
                            viewer_url = ""
                        if viewer_url:
                            panel_ev = {"viewer_url": viewer_url}
                            yield f"data: [BROWSER_PANEL]{json.dumps(panel_ev)}\n\n"
                # Build artifact on tool_end
                if ev_type == "tool_end" and "result" in ev:
                    cached_args = tool_args_cache.pop(ev.get("tool", ""), {})
                    artifact = _build_artifact(ev["tool"], ev["result"], cached_args)
                    if artifact:
                        artifacts.append(artifact)
                        yield f"data: [ARTIFACT]{json.dumps(artifact)}\n\n"
                    # Emit browser panel events when browser tools run
                    result = ev.get("result") or {}
                    if isinstance(result, dict):
                        if result.get("_close_browser_panel"):
                            yield f"data: [BROWSER_PANEL_CLOSE]\n\n"
                        elif result.get("_viewer_url"):
                            panel_ev = {"viewer_url": result["_viewer_url"]}
                            yield f"data: [BROWSER_PANEL]{json.dumps(panel_ev)}\n\n"
                # Strip internal fields from EVENT payload
                clean_ev = {k: v for k, v in ev.items() if k not in ("mcq_content", "result")}
                activities.append(clean_ev)
                yield f"data: [EVENT]{json.dumps(clean_ev)}\n\n"
        assistant_text = "".join(acc).strip()
        # If a delegate returned MCQ questions, force-replace whatever the
        # supervisor generated with ONLY the clean MCQ text.
        if mcq_override:
            assistant_text = mcq_override
            yield f"data: [REPLACE]{mcq_override}\n\n"
        elif assistant_text and settings.REVIEWER_ENABLED:
            reviewed_text = await review_response(
                user_query=payload.content,
                assistant_response=assistant_text,
                usage_tracker=reviewer_usage,
            )
            if reviewed_text != assistant_text:
                assistant_text = reviewed_text
                yield f"data: [REPLACE]{reviewed_text}\n\n"
        if assistant_text:
            metadata: dict[str, object] = {}
            if activities:
                metadata["activities"] = activities
            if artifacts:
                metadata["artifacts"] = artifacts
            await prisma.message.create(
                data={
                    "conversationId": conversation_id,
                    "role": "assistant",
                    "content": assistant_text,
                    "metadata": json.dumps(metadata) if metadata else None,
                }
            )
            await deduct_credit(user_id=current_user.id, amount=1, conversation_id=conversation_id)

            try:
                for totals in chat_usage.grouped().values():
                    await log_usage(
                        user_id=current_user.id,
                        provider=totals.provider,
                        model=totals.model,
                        input_tokens=totals.input_tokens,
                        output_tokens=totals.output_tokens,
                        conversation_id=conversation_id,
                        agent_id=agent_id,
                        reason="chat",
                    )
                for totals in reviewer_usage.grouped().values():
                    await log_usage(
                        user_id=current_user.id,
                        provider=totals.provider,
                        model=totals.model,
                        input_tokens=totals.input_tokens,
                        output_tokens=totals.output_tokens,
                        conversation_id=conversation_id,
                        agent_id=agent_id,
                        reason="reviewer",
                    )
            except Exception:
                logger.exception("Failed to log token usage for chat")
        if needs_title:
            title = await generate_title(
                conversation_id=conversation_id,
                user_message=payload.content,
                usage_tracker=title_usage,
            )
            if title:
                yield f"data: [TITLE]{title}\n\n"

            try:
                for totals in title_usage.grouped().values():
                    await log_usage(
                        user_id=current_user.id,
                        provider=totals.provider,
                        model=totals.model,
                        input_tokens=totals.input_tokens,
                        output_tokens=totals.output_tokens,
                        conversation_id=conversation_id,
                        agent_id=agent_id,
                        reason="title",
                    )
            except Exception:
                logger.exception("Failed to log token usage for title")
        yield "data: [DONE]\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream")
