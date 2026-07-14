from __future__ import annotations

from functools import lru_cache

from app.tools.builtin.agents_tools import AgentsCreateTool, AgentsListTool, AgentsUpdateTool
from app.tools.builtin.browser_tools import (
    BrowserCloseSessionTool,
    BrowserSessionInfoTool,
    BrowserTaskTool,
)
from app.tools.builtin.bucket_tools import (
    NoteCreateTool,
    NoteDeleteTool,
    NoteListTool,
    NoteUpdateTool,
    TodoCreateTool,
    TodoDeleteTool,
    TodoListTool,
    TodoUpdateTool,
)
from app.tools.builtin.chat_channels_tools import ChatChannelsListTool
from app.tools.builtin.clarification_tools import RequestClarificationTool
from app.tools.builtin.code_tools import CodeExecuteTool
from app.tools.builtin.connectors_tools import ConnectorsStatusTool
from app.tools.builtin.conversation_search_tools import ConversationSearchTool
from app.tools.builtin.cron_tools import CronCreateTool, CronDeleteTool, CronListTool
from app.tools.builtin.data_store_tools import DataStoreTool
from app.tools.builtin.email_tools import EmailSendTool
from app.tools.builtin.file_tools import FileReadTool, FileWriteTool
from app.tools.builtin.gcal_tools import (
    GCalCreateEventTool,
    GCalDeleteEventTool,
    GCalGetEventTool,
    GCalListEventsTool,
    GCalUpdateEventTool,
)
from app.tools.builtin.gmail_tools import (
    GmailGetEmailTool,
    GmailListEmailsTool,
    GmailSearchEmailsTool,
    GmailSendEmailTool,
    SendEmailFromAppTool,
)
from app.tools.builtin.http_tools import HttpRequestTool
from app.tools.builtin.image_tools import ImageDescribeTool
from app.tools.builtin.in_app_notification_tools import InAppNotificationTool
from app.tools.builtin.json_tools import JsonTransformTool
from app.tools.builtin.memory_tools import MemoryAddTool, MemoryDeleteTool, MemorySearchTool
from app.tools.builtin.notification_tools import NotificationSendTool
from app.tools.builtin.pages_tools import PageCreateTool, PageEditTool, PageUpsertTool
from app.tools.builtin.pdf_tools import PdfExtractTool
from app.tools.builtin.scraping_tools import (
    FirecrawlCrawlTool,
    FirecrawlScrapeTool,
    SerperSearchTool,
)
from app.tools.builtin.shell_tools import ShellExecTool
from app.tools.builtin.skills_tools import (
    SkillsEnableBundledTool,
    SkillsInvokeCommandTool,
    SkillsListTool,
    SkillsLoadTool,
    SkillsReadResourceTool,
)
from app.tools.builtin.telegram_tools import TelegramSendMessageTool
from app.tools.builtin.feeds_tools import RssFetchTool
from app.tools.builtin.local_util_tools import (
    CsvTool,
    DatetimeTool,
    HashEncodeTool,
    MathEvalTool,
    TextTransformTool,
)
from app.tools.builtin.web_data_tools import (
    ArxivTool,
    CountryInfoTool,
    CryptoPriceTool,
    FxRatesTool,
    GeocodeTool,
    GithubTool,
    HackerNewsTool,
    IpLookupTool,
    PublicHolidaysTool,
    WeatherTool,
    WikipediaTool,
)
from app.tools.builtin.webhook_notify_tools import (
    DiscordWebhookTool,
    NtfyPushTool,
    SlackWebhookTool,
)
from app.tools.builtin.user_db_tools import (
    DbAggregateTool,
    DbCollectionCreateTool,
    DbRecordDeleteTool,
    DbRecordInsertTool,
    DbRecordPatchTool,
    DbRecordUpdateTool,
    DbRecordUpsertTool,
    DbRecordsListTool,
    DbRecordsQueryTool,
)
from app.tools.builtin.web_tools import WebSearchTool
from app.tools.builtin.workflows_tools import (
    WorkflowBuildTool,
    WorkflowCreateTool,
    WorkflowListRunsTool,
    WorkflowListTool,
    WorkflowRunTool,
    WorkflowUpdateTool,
    WorkflowVerifyIntentTool,
)
from app.tools.registry import ToolRegistry


# Built-in tool instances are stateless — the per-request ToolContext is passed
# at invocation time, not construction time — so they can be built once and
# reused across every request instead of re-instantiating the entire tool set on
# every registry build (which happened ~10×/turn: supervisor + each sub-agent).
@lru_cache(maxsize=1)
def _builtin_tool_instances() -> list:
    base_registry = ToolRegistry(
        tools=[
            AgentsListTool(),
            AgentsCreateTool(),
            AgentsUpdateTool(),
            SkillsListTool(),
            SkillsLoadTool(),
            SkillsReadResourceTool(),
            SkillsEnableBundledTool(),
            MemoryAddTool(),
            MemorySearchTool(),
            MemoryDeleteTool(),
            ConversationSearchTool(),
            ShellExecTool(),
            WebSearchTool(),
            CronCreateTool(),
            CronListTool(),
            CronDeleteTool(),
            HttpRequestTool(),
            FileReadTool(),
            FileWriteTool(),
            JsonTransformTool(),
            EmailSendTool(),
            NotificationSendTool(),
            InAppNotificationTool(),
            ChatChannelsListTool(),
            TelegramSendMessageTool(),
            CodeExecuteTool(),
            PdfExtractTool(),
            ImageDescribeTool(),
            DataStoreTool(),
            GmailListEmailsTool(),
            GmailGetEmailTool(),
            GmailSendEmailTool(),
            GmailSearchEmailsTool(),
            SendEmailFromAppTool(),
            GCalListEventsTool(),
            GCalGetEventTool(),
            GCalCreateEventTool(),
            GCalUpdateEventTool(),
            GCalDeleteEventTool(),
            RequestClarificationTool(),
            WorkflowBuildTool(),
            WorkflowCreateTool(),
            WorkflowListRunsTool(),
            WorkflowListTool(),
            WorkflowRunTool(),
            WorkflowUpdateTool(),
            WorkflowVerifyIntentTool(),
            PageCreateTool(),
            PageEditTool(),
            PageUpsertTool(),
            ConnectorsStatusTool(),
            SerperSearchTool(),
            FirecrawlScrapeTool(),
            FirecrawlCrawlTool(),
            TodoCreateTool(),
            TodoListTool(),
            TodoUpdateTool(),
            TodoDeleteTool(),
            NoteCreateTool(),
            NoteListTool(),
            NoteUpdateTool(),
            NoteDeleteTool(),
            BrowserTaskTool(),
            BrowserSessionInfoTool(),
            BrowserCloseSessionTool(),
            DbCollectionCreateTool(),
            DbRecordInsertTool(),
            DbRecordsListTool(),
            DbRecordUpdateTool(),
            DbRecordDeleteTool(),
            DbRecordPatchTool(),
            DbRecordUpsertTool(),
            DbRecordsQueryTool(),
            DbAggregateTool(),
            # Free public-API data tools (no key, no connector)
            WeatherTool(),
            WikipediaTool(),
            HackerNewsTool(),
            GithubTool(),
            ArxivTool(),
            FxRatesTool(),
            CryptoPriceTool(),
            GeocodeTool(),
            PublicHolidaysTool(),
            CountryInfoTool(),
            IpLookupTool(),
            RssFetchTool(),
            # Free keyless notification sinks
            NtfyPushTool(),
            DiscordWebhookTool(),
            SlackWebhookTool(),
            # Pure-local utility tools (no network)
            DatetimeTool(),
            TextTransformTool(),
            CsvTool(),
            HashEncodeTool(),
            MathEvalTool(),
        ]
    )
    invoke = SkillsInvokeCommandTool(registry=base_registry)
    return [*base_registry.list_tools(), invoke]


def get_builtin_tool_names() -> set[str]:
    return {t.name for t in _builtin_tool_instances()}


def build_tool_registry(*, allowed_tool_names: set[str] | None = None) -> ToolRegistry:
    tools = _builtin_tool_instances()
    if allowed_tool_names is None:
        return ToolRegistry(tools=tools)
    return ToolRegistry(tools=[t for t in tools if t.name in allowed_tool_names])

