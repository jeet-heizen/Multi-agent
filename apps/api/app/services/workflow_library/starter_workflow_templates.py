"""Prebuilt workflow template definitions.

agentId on agent_call nodes is left empty for users to configure.
Variables referenced as {{variableName}} in prompts/args are declared in the
start node's `variables` dict so the UI can prompt the user for values at run time.
"""

from __future__ import annotations

from typing import Any


def _node(
    id: str,
    type: str,
    label: str,
    x: int = 400,
    y: int = 80,
    *,
    agent_id: str | None = None,
    tool_name: str | None = None,
    prompt: str | None = None,
    condition: str | None = None,
    args: dict[str, Any] | None = None,
    variables: dict[str, str] | None = None,
) -> dict[str, Any]:
    data: dict[str, Any] = {"label": label}
    if agent_id is not None:
        data["agentId"] = agent_id
    if tool_name is not None:
        data["toolName"] = tool_name
    if prompt is not None:
        data["prompt"] = prompt
    if condition is not None:
        data["condition"] = condition
    if args is not None:
        data["args"] = args
    if variables is not None:
        data["variables"] = variables
    return {"id": id, "type": type, "position": {"x": x, "y": y}, "data": data}


def _edge(eid: str, source: str, target: str, source_handle: str | None = None) -> dict[str, Any]:
    e: dict[str, Any] = {"id": eid, "source": source, "target": target}
    if source_handle is not None:
        e["sourceHandle"] = source_handle
    return e


# Vertical layout constants
_X = 400
_Y0 = 80
_DY = 130   # vertical spacing between nodes
_BX = 200   # branch left x
_BX2 = 600  # branch right x


def _ys(n: int) -> int:
    """Return the y-coordinate for the n-th node (0-indexed)."""
    return _Y0 + n * _DY


# ---------------------------------------------------------------------------
# 1. Web Research Pipeline
# ---------------------------------------------------------------------------
WEB_RESEARCH_PIPELINE: dict[str, Any] = {
    "nodes": [
        _node("start", "start", "Start", _X, _ys(0), variables={"topic": ""}),
        _node("research", "agent_call", "Web Research", _X, _ys(1),
              agent_id="",
              prompt="Search the web for information about: {{topic}}. Summarize the key findings."),
        _node("scrape", "tool_call", "Scrape URL", _X, _ys(2),
              tool_name="web_search",
              args={"query": "{{topic}}", "max_results": 5}),
        _node("summarize", "agent_call", "Summarize", _X, _ys(3),
              agent_id="",
              prompt="Summarize the research findings from the previous step. Keep it concise."),
        _node("mem", "tool_call", "Save to memory", _X, _ys(4),
              tool_name="memory_add",
              args={"text": "{{summarize.output}}"}),
        _node("end", "end", "End", _X, _ys(5)),
    ],
    "edges": [
        _edge("e1", "start", "research"),
        _edge("e2", "research", "scrape"),
        _edge("e3", "scrape", "summarize"),
        _edge("e4", "summarize", "mem"),
        _edge("e5", "mem", "end"),
    ],
}

# ---------------------------------------------------------------------------
# 2. Content Creation Pipeline
# ---------------------------------------------------------------------------
CONTENT_CREATION_PIPELINE: dict[str, Any] = {
    "nodes": [
        _node("start", "start", "Start", _X, _ys(0), variables={"topic": ""}),
        _node("research", "agent_call", "Research", _X, _ys(1),
              agent_id="",
              prompt="Research the topic '{{topic}}' thoroughly. Gather key facts, statistics, and perspectives."),
        _node("draft", "agent_call", "Draft Article", _X, _ys(2),
              agent_id="",
              prompt="Write a polished article about '{{topic}}' based on the research from the previous step."),
        _node("end", "end", "End", _X, _ys(3)),
    ],
    "edges": [
        _edge("e1", "start", "research"),
        _edge("e2", "research", "draft"),
        _edge("e3", "draft", "end"),
    ],
}

# ---------------------------------------------------------------------------
# 3. Daily News Digest
# ---------------------------------------------------------------------------
DAILY_NEWS_DIGEST: dict[str, Any] = {
    "nodes": [
        _node("start", "start", "Start", _X, _ys(0), variables={"topic": "technology", "recipient_email": "<your@email.com>"}),
        _node("search", "tool_call", "Search news", _X, _ys(1),
              tool_name="web_search",
              args={"query": "{{topic}} latest news today", "max_results": 5}),
        _node("digest", "agent_call", "Summarize digest", _X, _ys(2),
              agent_id="",
              prompt="Summarize these search results into a short, readable daily digest with 3-5 bullet points."),
        _node("email", "tool_call", "Send email", _X, _ys(3),
              tool_name="send_email_from_app",
              args={"to": ["{{recipient_email}}"], "subject": "Daily News Digest: {{topic}}", "body": "{{digest.output}}"}),
        _node("end", "end", "End", _X, _ys(4)),
    ],
    "edges": [
        _edge("e1", "start", "search"),
        _edge("e2", "search", "digest"),
        _edge("e3", "digest", "email"),
        _edge("e4", "email", "end"),
    ],
}

# ---------------------------------------------------------------------------
# 4. Code Review Pipeline
# ---------------------------------------------------------------------------
CODE_REVIEW_PIPELINE: dict[str, Any] = {
    "nodes": [
        _node("start", "start", "Start", _X, _ys(0), variables={"file_path": "src/main.py"}),
        _node("read", "tool_call", "Read file", _X, _ys(1),
              tool_name="file_read",
              args={"path": "{{file_path}}"}),
        _node("security", "agent_call", "Security review", _X, _ys(2),
              agent_id="",
              prompt="Review the following code for security vulnerabilities. Be specific about any issues found."),
        _node("quality", "agent_call", "Quality review", _X, _ys(3),
              agent_id="",
              prompt="Review the code quality, maintainability, and potential bugs. Reference the security review as well."),
        _node("report", "agent_call", "Compile report", _X, _ys(4),
              agent_id="",
              prompt="Compile a single comprehensive code review report from the security and quality analyses."),
        _node("end", "end", "End", _X, _ys(5)),
    ],
    "edges": [
        _edge("e1", "start", "read"),
        _edge("e2", "read", "security"),
        _edge("e3", "security", "quality"),
        _edge("e4", "quality", "report"),
        _edge("e5", "report", "end"),
    ],
}

# ---------------------------------------------------------------------------
# 5. Data ETL Pipeline
# ---------------------------------------------------------------------------
DATA_ETL_PIPELINE: dict[str, Any] = {
    "nodes": [
        _node("start", "start", "Start", _X, _ys(0), variables={"api_url": "https://api.example.com/data"}),
        _node("fetch", "tool_call", "Fetch API", _X, _ys(1),
              tool_name="http_request",
              args={"method": "GET", "url": "{{api_url}}"}),
        _node("transform", "tool_call", "Extract fields", _X, _ys(2),
              tool_name="json_transform",
              args={"data": "{{fetch.output}}", "operation": "query", "expression": "$"}),
        _node("analyze", "agent_call", "Analyze", _X, _ys(3),
              agent_id="",
              prompt="Analyze and validate the fetched data. Identify patterns, anomalies, or issues."),
        _node("store", "tool_call", "Save", _X, _ys(4),
              tool_name="data_store",
              args={"operation": "set", "key": "etl_result", "value": "{{analyze.output}}"}),
        _node("end", "end", "End", _X, _ys(5)),
    ],
    "edges": [
        _edge("e1", "start", "fetch"),
        _edge("e2", "fetch", "transform"),
        _edge("e3", "transform", "analyze"),
        _edge("e4", "analyze", "store"),
        _edge("e5", "store", "end"),
    ],
}

# ---------------------------------------------------------------------------
# 6. Customer Query Router
# ---------------------------------------------------------------------------
CUSTOMER_QUERY_ROUTER: dict[str, Any] = {
    "nodes": [
        _node("start", "start", "Start", _X, _ys(0), variables={"query": "I need help with my billing"}),
        _node("classify", "agent_call", "Classify query", _X, _ys(1),
              agent_id="",
              prompt="Classify this customer query: '{{query}}'. Reply with 'needs_escalation' if it requires a human agent, otherwise reply with 'auto_respond'."),
        _node("cond", "condition", "Needs escalation?", _X, _ys(2), condition="needs_escalation"),
        _node("escalate", "tool_call", "Escalate", _BX, _ys(3),
              tool_name="memory_add",
              args={"text": "Escalation required for query: {{query}}. Classification: {{classify.output}}"}),
        _node("respond", "agent_call", "Draft response", _BX2, _ys(3),
              agent_id="",
              prompt="Draft a helpful, professional support response for this customer query: '{{query}}'"),
        _node("log", "tool_call", "Log response", _BX2, _ys(4),
              tool_name="memory_add",
              args={"text": "Support response: {{respond.output}}"}),
        _node("end", "end", "End", _X, _ys(5)),
    ],
    "edges": [
        _edge("e1", "start", "classify"),
        _edge("e2", "classify", "cond"),
        _edge("e3", "cond", "escalate", "true"),
        _edge("e4", "cond", "respond", "false"),
        _edge("e5", "escalate", "end"),
        _edge("e6", "respond", "log"),
        _edge("e7", "log", "end"),
    ],
}

# ---------------------------------------------------------------------------
# 7. Document Processing Pipeline
# ---------------------------------------------------------------------------
DOCUMENT_PROCESSING_PIPELINE: dict[str, Any] = {
    "nodes": [
        _node("start", "start", "Start", _X, _ys(0), variables={"pdf_url": "https://example.com/document.pdf"}),
        _node("pdf", "tool_call", "Extract PDF", _X, _ys(1),
              tool_name="pdf_extract",
              args={"url": "{{pdf_url}}"}),
        _node("analyze", "agent_call", "Analyze content", _X, _ys(2),
              agent_id="",
              prompt="Analyze the extracted document content and extract key findings, entities, and important data points."),
        _node("mem", "tool_call", "Store findings", _X, _ys(3),
              tool_name="memory_add",
              args={"text": "{{analyze.output}}"}),
        _node("report", "agent_call", "Summary report", _X, _ys(4),
              agent_id="",
              prompt="Generate a concise executive summary report from the document analysis."),
        _node("write", "tool_call", "Save report", _X, _ys(5),
              tool_name="file_write",
              args={"path": "report.txt", "content": "{{report.output}}", "mode": "overwrite"}),
        _node("end", "end", "End", _X, _ys(6)),
    ],
    "edges": [
        _edge("e1", "start", "pdf"),
        _edge("e2", "pdf", "analyze"),
        _edge("e3", "analyze", "mem"),
        _edge("e4", "mem", "report"),
        _edge("e5", "report", "write"),
        _edge("e6", "write", "end"),
    ],
}

# ---------------------------------------------------------------------------
# 8. Health Check & Alerting
# ---------------------------------------------------------------------------
HEALTH_CHECK_ALERTING: dict[str, Any] = {
    "nodes": [
        _node("start", "start", "Start", _X, _ys(0), variables={"url": "https://example.com/health"}),
        _node("check", "tool_call", "HTTP check", _X, _ys(1),
              tool_name="http_request",
              args={"method": "GET", "url": "{{url}}"}),
        _node("cond", "condition", "Has error?", _X, _ys(2), condition="error"),
        _node("alert", "tool_call", "Log alert", _BX, _ys(3),
              tool_name="memory_add",
              args={"text": "ALERT: endpoint {{url}} returned an error. Response: {{check.output}}"}),
        _node("log", "tool_call", "Log healthy", _BX2, _ys(3),
              tool_name="data_store",
              args={"operation": "set", "key": "last_healthy_check", "value": "{{check.output}}"}),
        _node("end", "end", "End", _X, _ys(4)),
    ],
    "edges": [
        _edge("e1", "start", "check"),
        _edge("e2", "check", "cond"),
        _edge("e3", "cond", "alert", "true"),
        _edge("e4", "cond", "log", "false"),
        _edge("e5", "alert", "end"),
        _edge("e6", "log", "end"),
    ],
}

# ---------------------------------------------------------------------------
# 9. Agent Onboarding
# ---------------------------------------------------------------------------
AGENT_ONBOARDING: dict[str, Any] = {
    "nodes": [
        _node("start", "start", "Start", _X, _ys(0), variables={"agent_name": "My New Agent", "agent_role": "assistant"}),
        _node("create", "tool_call", "Create agent", _X, _ys(1),
              tool_name="agents_create",
              args={"name": "{{agent_name}}", "kind": "sub", "description": "{{agent_role}}"}),
        _node("mem", "tool_call", "Store context", _X, _ys(2),
              tool_name="memory_add",
              args={"text": "New agent created: {{agent_name}} with role: {{agent_role}}. Details: {{create.output}}"}),
        _node("skills", "agent_call", "Recommend skills", _X, _ys(3),
              agent_id="",
              prompt="Recommend 3-5 skills or capabilities for a new agent named '{{agent_name}}' with role '{{agent_role}}'."),
        _node("guide", "agent_call", "Usage guide", _X, _ys(4),
              agent_id="",
              prompt="Create a short usage guide for the new agent '{{agent_name}}'. Include example use cases and best practices."),
        _node("end", "end", "End", _X, _ys(5)),
    ],
    "edges": [
        _edge("e1", "start", "create"),
        _edge("e2", "create", "mem"),
        _edge("e3", "mem", "skills"),
        _edge("e4", "skills", "guide"),
        _edge("e5", "guide", "end"),
    ],
}

# ---------------------------------------------------------------------------
# 10. Scheduled Report Generator
# ---------------------------------------------------------------------------
SCHEDULED_REPORT_GENERATOR: dict[str, Any] = {
    "nodes": [
        _node("start", "start", "Start", _X, _ys(0), variables={"report_email": "<your@email.com>"}),
        _node("fetch", "tool_call", "Fetch metrics", _X, _ys(1),
              tool_name="data_store",
              args={"operation": "get", "key": "metrics"}),
        _node("analyze", "agent_call", "Analyze trends", _X, _ys(2),
              agent_id="",
              prompt="Analyze the metrics from the data store and generate actionable insights and trends."),
        _node("format", "agent_call", "Format report", _X, _ys(3),
              agent_id="",
              prompt="Format the analysis into a clear, executive-ready report with sections: Summary, Key Metrics, Trends, Recommendations."),
        _node("send", "tool_call", "Deliver report", _X, _ys(4),
              tool_name="send_email_from_app",
              args={"to": ["{{report_email}}"], "subject": "Scheduled Report", "body": "{{format.output}}"}),
        _node("end", "end", "End", _X, _ys(5)),
    ],
    "edges": [
        _edge("e1", "start", "fetch"),
        _edge("e2", "fetch", "analyze"),
        _edge("e3", "analyze", "format"),
        _edge("e4", "format", "send"),
        _edge("e5", "send", "end"),
    ],
}

# ---------------------------------------------------------------------------
# 11. Morning News Briefing
# ---------------------------------------------------------------------------
MORNING_NEWS_BRIEFING: dict[str, Any] = {
    "nodes": [
        _node("start", "start", "Start", _X, _ys(0), variables={"briefing_email": "<your@email.com>"}),
        _node("tech", "tool_call", "Tech news", _X, _ys(1),
              tool_name="web_search",
              args={"query": "top technology news today", "max_results": 5}),
        _node("business", "tool_call", "Business news", _X, _ys(2),
              tool_name="web_search",
              args={"query": "top business and finance news today", "max_results": 5}),
        _node("compile", "agent_call", "Compile briefing", _X, _ys(3),
              agent_id="",
              prompt="Compile a concise morning news briefing from the tech and business search results. Format with two sections: **Tech Headlines** and **Business Headlines**. Keep each item to 2-3 sentences."),
        _node("email", "tool_call", "Send briefing", _X, _ys(4),
              tool_name="send_email_from_app",
              args={"to": ["{{briefing_email}}"], "subject": "Your Morning News Briefing", "body": "{{compile.output}}"}),
        _node("end", "end", "End", _X, _ys(5)),
    ],
    "edges": [
        _edge("e1", "start", "tech"),
        _edge("e2", "tech", "business"),
        _edge("e3", "business", "compile"),
        _edge("e4", "compile", "email"),
        _edge("e5", "email", "end"),
    ],
}

# ---------------------------------------------------------------------------
# 12. Weekly Industry Trends Report
# ---------------------------------------------------------------------------
WEEKLY_INDUSTRY_TRENDS: dict[str, Any] = {
    "nodes": [
        _node("start", "start", "Start", _X, _ys(0), variables={"industry": "artificial intelligence", "report_email": "<your@email.com>"}),
        _node("search", "tool_call", "Search trends", _X, _ys(1),
              tool_name="web_search",
              args={"query": "{{industry}} industry trends this week", "max_results": 10}),
        _node("analyze", "agent_call", "Analyze trends", _X, _ys(2),
              agent_id="",
              prompt="Analyze the search results and identify the top 5 trends in {{industry}}. For each trend: explain what it is, why it matters, and potential impact."),
        _node("store", "tool_call", "Store trends", _X, _ys(3),
              tool_name="data_store",
              args={"operation": "set", "key": "weekly_trends", "value": "{{analyze.output}}"}),
        _node("format", "agent_call", "Format newsletter", _X, _ys(4),
              agent_id="",
              prompt="Format the trend analysis into a professional weekly newsletter. Include an intro, numbered trends, and a closing summary."),
        _node("send", "tool_call", "Send report", _X, _ys(5),
              tool_name="send_email_from_app",
              args={"to": ["{{report_email}}"], "subject": "Weekly {{industry}} Trends Report", "body": "{{format.output}}"}),
        _node("end", "end", "End", _X, _ys(6)),
    ],
    "edges": [
        _edge("e1", "start", "search"),
        _edge("e2", "search", "analyze"),
        _edge("e3", "analyze", "store"),
        _edge("e4", "store", "format"),
        _edge("e5", "format", "send"),
        _edge("e6", "send", "end"),
    ],
}

# ---------------------------------------------------------------------------
# 13. Competitor Watch
# ---------------------------------------------------------------------------
COMPETITOR_WATCH: dict[str, Any] = {
    "nodes": [
        _node("start", "start", "Start", _X, _ys(0), variables={"company": "OpenAI", "alert_email": "<your@email.com>"}),
        _node("search", "tool_call", "Search competitors", _X, _ys(1),
              tool_name="web_search",
              args={"query": "{{company}} competitor news announcements this week", "max_results": 8}),
        _node("analyze", "agent_call", "Analyze findings", _X, _ys(2),
              agent_id="",
              prompt="Analyze the competitor news about {{company}}. Highlight new product launches, funding rounds, partnerships, and strategic moves. If there is something urgent, include the word 'urgent' in your response."),
        _node("cond", "condition", "Urgent findings?", _X, _ys(3), condition="urgent"),
        _node("urgent_email", "tool_call", "Send urgent alert", _BX, _ys(4),
              tool_name="send_email_from_app",
              args={"to": ["{{alert_email}}"], "subject": "URGENT: {{company}} Competitor Activity Alert", "body": "{{analyze.output}}"}),
        _node("store", "tool_call", "Log findings", _BX2, _ys(4),
              tool_name="data_store",
              args={"operation": "set", "key": "competitor_watch", "value": "{{analyze.output}}"}),
        _node("end", "end", "End", _X, _ys(5)),
    ],
    "edges": [
        _edge("e1", "start", "search"),
        _edge("e2", "search", "analyze"),
        _edge("e3", "analyze", "cond"),
        _edge("e4", "cond", "urgent_email", "true"),
        _edge("e5", "cond", "store", "false"),
        _edge("e6", "urgent_email", "end"),
        _edge("e7", "store", "end"),
    ],
}

# ---------------------------------------------------------------------------
# 14. Lead Welcome Email Sequence
# ---------------------------------------------------------------------------
LEAD_WELCOME_SEQUENCE: dict[str, Any] = {
    "nodes": [
        _node("start", "start", "Start", _X, _ys(0), variables={"lead_name": "", "company_name": "", "lead_email": "<lead@example.com>"}),
        _node("research", "tool_call", "Research lead", _X, _ys(1),
              tool_name="web_search",
              args={"query": "{{company_name}} company overview products services", "max_results": 3}),
        _node("personalize", "agent_call", "Personalize email", _X, _ys(2),
              agent_id="",
              prompt="Based on the company research, write a personalized welcome email for a new lead named {{lead_name}} from {{company_name}}. Be warm, professional, and highlight relevant benefits."),
        _node("send", "tool_call", "Send welcome", _X, _ys(3),
              tool_name="send_email_from_app",
              args={"to": ["{{lead_email}}"], "subject": "Welcome, {{lead_name}}!", "body": "{{personalize.output}}"}),
        _node("log", "tool_call", "Log outreach", _X, _ys(4),
              tool_name="memory_add",
              args={"text": "Welcome email sent to {{lead_name}} at {{company_name}} ({{lead_email}})"}),
        _node("end", "end", "End", _X, _ys(5)),
    ],
    "edges": [
        _edge("e1", "start", "research"),
        _edge("e2", "research", "personalize"),
        _edge("e3", "personalize", "send"),
        _edge("e4", "send", "log"),
        _edge("e5", "log", "end"),
    ],
}

# ---------------------------------------------------------------------------
# 15. Website Uptime Monitor with Email Alert
# ---------------------------------------------------------------------------
UPTIME_MONITOR_EMAIL: dict[str, Any] = {
    "nodes": [
        _node("start", "start", "Start", _X, _ys(0), variables={"monitor_url": "https://example.com", "alert_email": "<your@email.com>"}),
        _node("check", "tool_call", "Check endpoint", _X, _ys(1),
              tool_name="http_request",
              args={"method": "GET", "url": "{{monitor_url}}"}),
        _node("cond", "condition", "Has error?", _X, _ys(2), condition="error"),
        _node("alert", "tool_call", "Send alert email", _BX, _ys(3),
              tool_name="send_email_from_app",
              args={"to": ["{{alert_email}}"], "subject": "ALERT: Website Down - {{monitor_url}}", "body": "The monitored endpoint {{monitor_url}} is not responding.\n\nCheck output: {{check.output}}"}),
        _node("log_ok", "tool_call", "Log healthy", _BX2, _ys(3),
              tool_name="data_store",
              args={"operation": "set", "key": "uptime_last_ok", "value": "{{check.output}}"}),
        _node("end", "end", "End", _X, _ys(4)),
    ],
    "edges": [
        _edge("e1", "start", "check"),
        _edge("e2", "check", "cond"),
        _edge("e3", "cond", "alert", "true"),
        _edge("e4", "cond", "log_ok", "false"),
        _edge("e5", "alert", "end"),
        _edge("e6", "log_ok", "end"),
    ],
}

# ---------------------------------------------------------------------------
# 15b. Website Uptime Monitor with Telegram Alert
# ---------------------------------------------------------------------------
UPTIME_MONITOR_TELEGRAM: dict[str, Any] = {
    "nodes": [
        _node(
            "start",
            "start",
            "Start",
            _X,
            _ys(0),
            variables={
                "monitor_url": "https://example.com",
                "telegram_channel_id": "<chat-channel-id>",
            },
        ),
        _node(
            "check",
            "tool_call",
            "Check endpoint",
            _X,
            _ys(1),
            tool_name="http_request",
            args={"method": "GET", "url": "{{monitor_url}}"},
        ),
        _node("cond", "condition", "Has error?", _X, _ys(2), condition="error"),
        _node(
            "alert_telegram",
            "tool_call",
            "Send Telegram alert",
            _BX,
            _ys(3),
            tool_name="telegram_send_message",
            args={
                "channel_id": "{{telegram_channel_id}}",
                "text": "ALERT: Website {{monitor_url}} appears down. Check output: {{check.output}}",
            },
        ),
        _node(
            "log_ok",
            "tool_call",
            "Log healthy",
            _BX2,
            _ys(3),
            tool_name="data_store",
            args={"operation": "set", "key": "uptime_last_ok", "value": "{{check.output}}"},
        ),
        _node("end", "end", "End", _X, _ys(4)),
    ],
    "edges": [
        _edge("e1", "start", "check"),
        _edge("e2", "check", "cond"),
        _edge("e3", "cond", "alert_telegram", "true"),
        _edge("e4", "cond", "log_ok", "false"),
        _edge("e5", "alert_telegram", "end"),
        _edge("e6", "log_ok", "end"),
    ],
}

# ---------------------------------------------------------------------------
# 16. Meeting Summary & Action Items
# ---------------------------------------------------------------------------
MEETING_SUMMARY: dict[str, Any] = {
    "nodes": [
        _node("start", "start", "Start", _X, _ys(0), variables={"notes": "", "summary_email": "<your@email.com>"}),
        _node("summarize", "agent_call", "Summarize notes", _X, _ys(1),
              agent_id="",
              prompt="Summarize the following meeting notes into: 1) Key Discussion Points, 2) Decisions Made, 3) Action Items with owners and deadlines.\n\nMeeting notes: {{notes}}"),
        _node("store", "tool_call", "Store summary", _X, _ys(2),
              tool_name="memory_add",
              args={"text": "Meeting summary: {{summarize.output}}"}),
        _node("email", "tool_call", "Send summary", _X, _ys(3),
              tool_name="send_email_from_app",
              args={"to": ["{{summary_email}}"], "subject": "Meeting Summary & Action Items", "body": "{{summarize.output}}"}),
        _node("end", "end", "End", _X, _ys(4)),
    ],
    "edges": [
        _edge("e1", "start", "summarize"),
        _edge("e2", "summarize", "store"),
        _edge("e3", "store", "email"),
        _edge("e4", "email", "end"),
    ],
}

# ---------------------------------------------------------------------------
# 17. Social Media Content Calendar
# ---------------------------------------------------------------------------
SOCIAL_MEDIA_CALENDAR: dict[str, Any] = {
    "nodes": [
        _node("start", "start", "Start", _X, _ys(0), variables={"industry": "technology", "calendar_email": "<your@email.com>"}),
        _node("trends", "tool_call", "Search trending", _X, _ys(1),
              tool_name="web_search",
              args={"query": "{{industry}} trending topics social media this week", "max_results": 5}),
        _node("generate", "agent_call", "Generate posts", _X, _ys(2),
              agent_id="",
              prompt="Based on these trending topics in {{industry}}, create a 5-day social media content calendar (Mon-Fri). For each day: platform (Twitter/LinkedIn/both), post text, hashtags, and best posting time."),
        _node("store", "tool_call", "Save calendar", _X, _ys(3),
              tool_name="data_store",
              args={"operation": "set", "key": "social_calendar_{{industry}}", "value": "{{generate.output}}"}),
        _node("email", "tool_call", "Email calendar", _X, _ys(4),
              tool_name="send_email_from_app",
              args={"to": ["{{calendar_email}}"], "subject": "Your Weekly Social Media Content Calendar", "body": "{{generate.output}}"}),
        _node("end", "end", "End", _X, _ys(5)),
    ],
    "edges": [
        _edge("e1", "start", "trends"),
        _edge("e2", "trends", "generate"),
        _edge("e3", "generate", "store"),
        _edge("e4", "store", "email"),
        _edge("e5", "email", "end"),
    ],
}

# ---------------------------------------------------------------------------
# 18. Bug Report Triage
# ---------------------------------------------------------------------------
BUG_REPORT_TRIAGE: dict[str, Any] = {
    "nodes": [
        _node("start", "start", "Start", _X, _ys(0), variables={"bug_report": "", "alert_email": "<your@email.com>"}),
        _node("classify", "agent_call", "Classify bug", _X, _ys(1),
              agent_id="",
              prompt="Classify this bug report by severity (critical/high/medium/low) and category (UI/backend/performance/security). If severity is critical, include the word 'critical' in your response.\n\nBug report: {{bug_report}}"),
        _node("cond", "condition", "Is critical?", _X, _ys(2), condition="critical"),
        _node("critical_alert", "tool_call", "Critical alert", _BX, _ys(3),
              tool_name="send_email_from_app",
              args={"to": ["{{alert_email}}"], "subject": "CRITICAL BUG: Immediate Action Required", "body": "A critical bug has been reported.\n\nClassification: {{classify.output}}\n\nOriginal report: {{bug_report}}"}),
        _node("log", "tool_call", "Log bug", _BX2, _ys(3),
              tool_name="memory_add",
              args={"text": "Bug triaged: {{classify.output}}"}),
        _node("end", "end", "End", _X, _ys(4)),
    ],
    "edges": [
        _edge("e1", "start", "classify"),
        _edge("e2", "classify", "cond"),
        _edge("e3", "cond", "critical_alert", "true"),
        _edge("e4", "cond", "log", "false"),
        _edge("e5", "critical_alert", "end"),
        _edge("e6", "log", "end"),
    ],
}

# ---------------------------------------------------------------------------
# 19. Simple Web Search Demo
# ---------------------------------------------------------------------------
SIMPLE_WEB_SEARCH: dict[str, Any] = {
    "nodes": [
        _node("start", "start", "Start", _X, _ys(0), variables={"search_query": "current weather in San Francisco"}),
        _node("search", "tool_call", "Web search", _X, _ys(1),
              tool_name="web_search",
              args={"query": "{{search_query}}", "max_results": 3}),
        _node("store", "tool_call", "Save results", _X, _ys(2),
              tool_name="memory_add",
              args={"text": "{{search.output}}"}),
        _node("end", "end", "End", _X, _ys(3)),
    ],
    "edges": [
        _edge("e1", "start", "search"),
        _edge("e2", "search", "store"),
        _edge("e3", "store", "end"),
    ],
}


STARTER_WORKFLOW_TEMPLATES: list[dict[str, Any]] = [
    {"name": "Web Research Pipeline", "description": "Deep-dive research on any topic with automatic memory storage.", "category": "Research", "graph": WEB_RESEARCH_PIPELINE},
    {"name": "Content Creation Pipeline", "description": "End-to-end content production from research to polished draft.", "category": "Content", "graph": CONTENT_CREATION_PIPELINE},
    {"name": "Daily News Digest", "description": "Automated daily briefing on topics of interest, emailed to your inbox.", "category": "Automation", "graph": DAILY_NEWS_DIGEST},
    {"name": "Code Review Pipeline", "description": "Automated multi-perspective code review for any file.", "category": "Development", "graph": CODE_REVIEW_PIPELINE},
    {"name": "Data ETL Pipeline", "description": "Extract, transform, and load data from external APIs.", "category": "Data", "graph": DATA_ETL_PIPELINE},
    {"name": "Customer Query Router", "description": "Automated customer support with intelligent escalation routing.", "category": "Support", "graph": CUSTOMER_QUERY_ROUTER},
    {"name": "Document Processing Pipeline", "description": "Automated PDF ingestion, analysis, and report generation.", "category": "Documents", "graph": DOCUMENT_PROCESSING_PIPELINE},
    {"name": "Health Check & Alerting", "description": "Simple uptime monitoring with conditional alerting.", "category": "Monitoring", "graph": HEALTH_CHECK_ALERTING},
    {"name": "Agent Onboarding", "description": "Guided setup of new specialized agents with skill recommendations.", "category": "Setup", "graph": AGENT_ONBOARDING},
    {"name": "Scheduled Report Generator", "description": "Automated periodic reporting with data analysis.", "category": "Reporting", "graph": SCHEDULED_REPORT_GENERATOR},
    {"name": "Morning News Briefing", "description": "Daily tech and business news briefing delivered to your inbox.", "category": "Automation", "graph": MORNING_NEWS_BRIEFING},
    {"name": "Weekly Industry Trends", "description": "Weekly newsletter analyzing top industry trends and their impact.", "category": "Reporting", "graph": WEEKLY_INDUSTRY_TRENDS},
    {"name": "Competitor Watch", "description": "Monitor competitor activity and get urgent alerts for major moves.", "category": "Research", "graph": COMPETITOR_WATCH},
    {"name": "Lead Welcome Sequence", "description": "Personalized welcome emails for new leads with company research.", "category": "Sales", "graph": LEAD_WELCOME_SEQUENCE},
    {"name": "Uptime Monitor with Email Alert", "description": "Monitor website endpoints and send email alerts when they go down.", "category": "Monitoring", "graph": UPTIME_MONITOR_EMAIL},
    {"name": "Uptime Monitor with Telegram Alert", "description": "Monitor website endpoints and send Telegram alerts via a configured chat channel.", "category": "Monitoring", "graph": UPTIME_MONITOR_TELEGRAM},
    {"name": "Meeting Summary & Action Items", "description": "Summarize meeting notes and email action items to attendees.", "category": "Productivity", "graph": MEETING_SUMMARY},
    {"name": "Social Media Content Calendar", "description": "Generate a weekly social media content calendar based on trending topics.", "category": "Content", "graph": SOCIAL_MEDIA_CALENDAR},
    {"name": "Bug Report Triage", "description": "Automatically classify bug reports and send critical alerts via email.", "category": "Development", "graph": BUG_REPORT_TRIAGE},
    {"name": "Simple Web Search Demo", "description": "A simple workflow that performs a web search and stores the results. Great for testing!", "category": "Demo", "graph": SIMPLE_WEB_SEARCH},
]
