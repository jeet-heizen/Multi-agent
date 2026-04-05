from fastapi import APIRouter

from app.api.routes.admin import router as admin_router
from app.api.routes.agent_library import router as agent_library_router
from app.api.routes.agents import router as agents_router
from app.api.routes.auth import router as auth_router
from app.api.routes.calendar import router as calendar_router
from app.api.routes.calendar_public import router as calendar_public_router
from app.api.routes.chat_channels import router as chat_channels_router
from app.api.routes.conversations import router as conversations_router
from app.api.routes.cron import router as cron_router
from app.api.routes.evaluator_agent import router as evaluator_agent_router
from app.api.routes.execution_logger import router as execution_log_router
from app.api.routes.gmail_agent import router as gmail_agent_router
from app.api.routes.google_auth import router as google_auth_router
from app.api.routes.health import router as health_router
from app.api.routes.me import router as me_router
from app.api.routes.memory import router as memory_router
from app.api.routes.mentions import router as mentions_router
from app.api.routes.notes import router as notes_router
from app.api.routes.notifications import router as notifications_router
from app.api.routes.notion_nango import router as notion_nango_router
from app.api.routes.slack_nango import router as slack_nango_router
from app.api.routes.onboarding import router as onboarding_router
from app.api.routes.pages import router as pages_router
from app.api.routes.phone import router as phone_router
from app.api.routes.skills import router as skills_router
from app.api.routes.social_build import router as social_build_router
from app.api.routes.todos import router as todos_router
from app.api.routes.tools import router as tools_router
from app.api.routes.uploads import router as uploads_router
from app.api.routes.usage import router as usage_router
from app.api.routes.user_db import router as user_db_router
from app.api.routes.user_tools import router as user_tools_router
from app.api.routes.webhooks_meeting_transcription import (
    router as webhooks_meeting_router,
)
from app.api.routes.webhooks_nango import router as webhooks_nango_router
from app.api.routes.webhooks_telegram import router as webhooks_telegram_router
from app.api.routes.workflow_builder import router as workflow_builder_router
from app.api.routes.workflow_library import router as workflow_library_router
from app.api.routes.workflow_sessions import router as workflow_sessions_router
from app.api.routes.workflows import router as workflows_router
from app.api.routes.workspace import router as workspace_router

api_router = APIRouter()

api_router.include_router(health_router, prefix="/health", tags=["health"])
api_router.include_router(auth_router, prefix="/auth", tags=["auth"])
api_router.include_router(google_auth_router, prefix="/auth/google", tags=["google-auth"])
api_router.include_router(me_router, prefix="/me", tags=["me"])
api_router.include_router(usage_router, prefix="/me/usage", tags=["usage"])
api_router.include_router(chat_channels_router, prefix="/settings/chat-channels", tags=["settings"])
api_router.include_router(webhooks_telegram_router, prefix="/webhooks/telegram", tags=["webhooks"])
api_router.include_router(webhooks_meeting_router, prefix="/webhooks/meeting", tags=["webhooks"])
api_router.include_router(webhooks_nango_router, prefix="/webhooks/nango", tags=["webhooks"])
api_router.include_router(agents_router, prefix="/agents", tags=["agents"])
api_router.include_router(conversations_router, prefix="/conversations", tags=["conversations"])
api_router.include_router(skills_router, prefix="/skills", tags=["skills"])
api_router.include_router(agent_library_router, prefix="/agent-library", tags=["agent-library"])
api_router.include_router(
    workflow_library_router, prefix="/workflow-library", tags=["workflow-library"]
)
api_router.include_router(tools_router, prefix="/tools", tags=["tools"])
api_router.include_router(user_tools_router, prefix="/user-tools", tags=["user-tools"])
api_router.include_router(admin_router, prefix="/admin", tags=["admin"])
api_router.include_router(cron_router, prefix="/cron", tags=["cron"])
api_router.include_router(workflows_router, prefix="/workflows", tags=["workflows"])
api_router.include_router(
    workflow_sessions_router, prefix="/workflow-sessions", tags=["workflow-sessions"]
)
api_router.include_router(
    workflow_builder_router, prefix="/workflow-builder", tags=["workflow-builder"]
)
api_router.include_router(notifications_router, prefix="/notifications", tags=["notifications"])
api_router.include_router(pages_router, prefix="/pages", tags=["pages"])
api_router.include_router(todos_router, prefix="/todos", tags=["todos"])
api_router.include_router(notes_router, prefix="/notes", tags=["notes"])
api_router.include_router(calendar_router, prefix="/calendar", tags=["calendar"])
api_router.include_router(calendar_public_router, prefix="/cal", tags=["calendar-public"])
api_router.include_router(uploads_router, prefix="/uploads", tags=["uploads"])
api_router.include_router(mentions_router, prefix="/mentions", tags=["mentions"])
api_router.include_router(social_build_router, prefix="/admin/social-build", tags=["admin"])
api_router.include_router(memory_router, prefix="/memory", tags=["memory"])
api_router.include_router(gmail_agent_router, prefix="/gmail-agent", tags=["gmail-agent"])
api_router.include_router(workspace_router, prefix="/workspace", tags=["workspace"])
api_router.include_router(phone_router, prefix="/phone", tags=["phone"])
api_router.include_router(notion_nango_router, prefix="/integrations/notion", tags=["integrations"])
api_router.include_router(slack_nango_router, prefix="/integrations/slack", tags=["integrations"])
api_router.include_router(onboarding_router, prefix="/onboarding", tags=["onboarding"])
api_router.include_router(execution_log_router, prefix="/execution-logs", tags=["execution-logs"])
api_router.include_router(
    evaluator_agent_router, prefix="/evaluator-agent", tags=["evaluator-agent"]
)
api_router.include_router(user_db_router, prefix="/user-db", tags=["user-db"])
