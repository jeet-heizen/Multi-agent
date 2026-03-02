"""Prebuilt workflow template definitions. agentId on agent_call nodes is left empty for user to configure."""

from __future__ import annotations

from typing import Any


def _node(
    id: str,
    type: str,
    label: str,
    *,
    agent_id: str | None = None,
    tool_name: str | None = None,
    prompt: str | None = None,
    condition: str | None = None,
    args: dict[str, Any] | None = None,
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
    return {"id": id, "type": type, "position": {"x": 0, "y": 0}, "data": data}


def _edge(eid: str, source: str, target: str, source_handle: str | None = None) -> dict[str, Any]:
    e: dict[str, Any] = {"id": eid, "source": source, "target": target}
    if source_handle is not None:
        e["sourceHandle"] = source_handle
    return e


# 1. Web Research Pipeline
WEB_RESEARCH_PIPELINE: dict[str, Any] = {
    "nodes": [
        _node("start", "start", "Start"),
        _node("research", "agent_call", "Web Research", agent_id="", prompt="Search for the given topic. Summarize key findings."),
        _node("scrape", "tool_call", "Scrape", tool_name="web_scrape", args={"url": ""}),
        _node("summarize", "agent_call", "Summarize", agent_id="", prompt="Summarize the research findings from the previous step."),
        _node("mem", "tool_call", "Save to memory", tool_name="memory_add", args={"text": "{{summarize.output}}"}),
        _node("end", "end", "End"),
    ],
    "edges": [
        _edge("e1", "start", "research"),
        _edge("e2", "research", "scrape"),
        _edge("e3", "scrape", "summarize"),
        _edge("e4", "summarize", "mem"),
        _edge("e5", "mem", "end"),
    ],
}

# 2. Content Creation Pipeline
CONTENT_CREATION_PIPELINE: dict[str, Any] = {
    "nodes": [
        _node("start", "start", "Start"),
        _node("research", "agent_call", "Research", agent_id="", prompt="Research: {{topic}} for content."),
        _node("draft", "agent_call", "Draft", agent_id="", prompt="Draft article from research. Topic: {{topic}}."),
        _node("end", "end", "End"),
    ],
    "edges": [
        _edge("e1", "start", "research"),
        _edge("e2", "research", "draft"),
        _edge("e3", "draft", "end"),
    ],
}

# 3. Daily News Digest
DAILY_NEWS_DIGEST: dict[str, Any] = {
    "nodes": [
        _node("start", "start", "Start"),
        _node("search", "tool_call", "Search news", tool_name="web_search", args={"query": "{{topic}} latest news", "max_results": 5}),
        _node("digest", "agent_call", "Summarize digest", agent_id="", prompt="Summarize these search results into a short daily digest."),
        _node("email", "tool_call", "Send email", tool_name="email_send", args={"to": [], "subject": "Daily digest", "body": "{{digest.output}}"}),
        _node("end", "end", "End"),
    ],
    "edges": [
        _edge("e1", "start", "search"),
        _edge("e2", "search", "digest"),
        _edge("e3", "digest", "email"),
        _edge("e4", "email", "end"),
    ],
}

# 4. Code Review Pipeline
CODE_REVIEW_PIPELINE: dict[str, Any] = {
    "nodes": [
        _node("start", "start", "Start"),
        _node("read", "tool_call", "Read files", tool_name="file_read", args={"path": "src/"}),
        _node("security", "agent_call", "Security review", agent_id="", prompt="Review the code for security vulnerabilities."),
        _node("quality", "agent_call", "Quality review", agent_id="", prompt="Review code quality and potential bugs."),
        _node("report", "agent_call", "Compile report", agent_id="", prompt="Compile a single code review report from security and quality reviews."),
        _node("end", "end", "End"),
    ],
    "edges": [
        _edge("e1", "start", "read"),
        _edge("e2", "read", "security"),
        _edge("e3", "security", "quality"),
        _edge("e4", "quality", "report"),
        _edge("e5", "report", "end"),
    ],
}

# 5. Data ETL Pipeline
DATA_ETL_PIPELINE: dict[str, Any] = {
    "nodes": [
        _node("start", "start", "Start"),
        _node("fetch", "tool_call", "Fetch API", tool_name="http_request", args={"method": "GET", "url": "https://api.example.com/data"}),
        _node("transform", "tool_call", "Extract fields", tool_name="json_transform", args={"data": "{{fetch.output}}", "operation": "query", "expression": "$"}),
        _node("analyze", "agent_call", "Analyze", agent_id="", prompt="Analyze and validate the fetched data."),
        _node("store", "tool_call", "Save", tool_name="data_store", args={"operation": "set", "key": "etl_result", "value": "{{analyze.output}}"}),
        _node("notify", "tool_call", "Notify", tool_name="notification_send", args={"channel": "webhook", "message": "ETL completed."}),
        _node("end", "end", "End"),
    ],
    "edges": [
        _edge("e1", "start", "fetch"),
        _edge("e2", "fetch", "transform"),
        _edge("e3", "transform", "analyze"),
        _edge("e4", "analyze", "store"),
        _edge("e5", "store", "notify"),
        _edge("e6", "notify", "end"),
    ],
}

# 6. Customer Query Router
CUSTOMER_QUERY_ROUTER: dict[str, Any] = {
    "nodes": [
        _node("start", "start", "Start"),
        _node("classify", "agent_call", "Classify query", agent_id="", prompt="Classify this customer query: {{query}}. Reply with needs_escalation if it needs human escalation."),
        _node("cond", "condition", "Needs escalation?", condition="needs_escalation"),
        _node("escalate", "tool_call", "Escalate", tool_name="notification_send", args={"channel": "slack", "message": "Customer query needs escalation."}),
        _node("respond", "agent_call", "Draft response", agent_id="", prompt="Draft a support response for the customer query."),
        _node("log", "tool_call", "Log", tool_name="memory_add", args={"text": "{{respond.output}}"}),
        _node("end", "end", "End"),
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

# 7. Document Processing Pipeline
DOCUMENT_PROCESSING_PIPELINE: dict[str, Any] = {
    "nodes": [
        _node("start", "start", "Start"),
        _node("pdf", "tool_call", "Extract PDF", tool_name="pdf_extract", args={"url": "https://example.com/doc.pdf"}),
        _node("analyze", "agent_call", "Analyze content", agent_id="", prompt="Analyze the extracted document content and extract key findings."),
        _node("mem", "tool_call", "Store findings", tool_name="memory_add", args={"text": "{{analyze.output}}"}),
        _node("report", "agent_call", "Summary report", agent_id="", prompt="Generate a short summary report from the analysis."),
        _node("write", "tool_call", "Save report", tool_name="file_write", args={"path": "report.txt", "content": "{{report.output}}", "mode": "overwrite"}),
        _node("end", "end", "End"),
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

# 8. Health Check & Alerting
HEALTH_CHECK_ALERTING: dict[str, Any] = {
    "nodes": [
        _node("start", "start", "Start"),
        _node("check", "tool_call", "HTTP check", tool_name="http_request", args={"method": "GET", "url": "https://example.com/health"}),
        _node("cond", "condition", "Status OK?", condition="error"),
        _node("alert", "tool_call", "Alert", tool_name="notification_send", args={"channel": "slack", "message": "ALERT: endpoint down"}),
        _node("log", "tool_call", "Log healthy", tool_name="data_store", args={"operation": "set", "key": "last_healthy", "value": {}}),
        _node("end", "end", "End"),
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

# 9. Agent Onboarding
AGENT_ONBOARDING: dict[str, Any] = {
    "nodes": [
        _node("start", "start", "Start"),
        _node("create", "tool_call", "Create agent", tool_name="agents_create", args={}),
        _node("mem", "tool_call", "Store context", tool_name="memory_add", args={"text": "{{create.output}}"}),
        _node("skills", "agent_call", "Recommend skills", agent_id="", prompt="Recommend skills for the newly created agent."),
        _node("guide", "agent_call", "Usage guide", agent_id="", prompt="Create a short usage guide for the new agent."),
        _node("end", "end", "End"),
    ],
    "edges": [
        _edge("e1", "start", "create"),
        _edge("e2", "create", "mem"),
        _edge("e3", "mem", "skills"),
        _edge("e4", "skills", "guide"),
        _edge("e5", "guide", "end"),
    ],
}

# 10. Scheduled Report Generator
SCHEDULED_REPORT_GENERATOR: dict[str, Any] = {
    "nodes": [
        _node("start", "start", "Start"),
        _node("fetch", "tool_call", "Fetch metrics", tool_name="data_store", args={"operation": "get", "key": "metrics"}),
        _node("analyze", "agent_call", "Analyze trends", agent_id="", prompt="Analyze the metrics and generate insights."),
        _node("format", "agent_call", "Format report", agent_id="", prompt="Format the analysis into a clear report."),
        _node("send", "tool_call", "Deliver report", tool_name="email_send", args={"to": [], "subject": "Weekly report", "body": "{{format.output}}"}),
        _node("end", "end", "End"),
    ],
    "edges": [
        _edge("e1", "start", "fetch"),
        _edge("e2", "fetch", "analyze"),
        _edge("e3", "analyze", "format"),
        _edge("e4", "format", "send"),
        _edge("e5", "send", "end"),
    ],
}


STARTER_WORKFLOW_TEMPLATES: list[dict[str, Any]] = [
    {"name": "Web Research Pipeline", "description": "Deep-dive research on any topic with automatic memory storage.", "category": "Research", "graph": WEB_RESEARCH_PIPELINE},
    {"name": "Content Creation Pipeline", "description": "End-to-end content production from research to polished draft.", "category": "Content", "graph": CONTENT_CREATION_PIPELINE},
    {"name": "Daily News Digest", "description": "Automated daily briefing on topics of interest.", "category": "Automation", "graph": DAILY_NEWS_DIGEST},
    {"name": "Code Review Pipeline", "description": "Automated multi-perspective code review.", "category": "Development", "graph": CODE_REVIEW_PIPELINE},
    {"name": "Data ETL Pipeline", "description": "Extract, transform, and load data from external APIs.", "category": "Data", "graph": DATA_ETL_PIPELINE},
    {"name": "Customer Query Router", "description": "Automated customer support with intelligent routing.", "category": "Support", "graph": CUSTOMER_QUERY_ROUTER},
    {"name": "Document Processing Pipeline", "description": "Automated document ingestion and summarization.", "category": "Documents", "graph": DOCUMENT_PROCESSING_PIPELINE},
    {"name": "Health Check & Alerting", "description": "Simple uptime monitoring with alerts.", "category": "Monitoring", "graph": HEALTH_CHECK_ALERTING},
    {"name": "Agent Onboarding", "description": "Guided setup of new specialized agents.", "category": "Setup", "graph": AGENT_ONBOARDING},
    {"name": "Scheduled Report Generator", "description": "Automated periodic reporting with analysis.", "category": "Reporting", "graph": SCHEDULED_REPORT_GENERATOR},
]
