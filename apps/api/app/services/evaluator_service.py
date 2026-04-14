import asyncio
import json
import logging
import os
from pathlib import Path
from urllib.parse import quote_plus
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from openai import AsyncOpenAI

from app.core.settings import settings
from app.db.client import prisma

OPENAI_MODEL = "gpt-4.1-mini"
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "your-api-key-here")

client = AsyncOpenAI(api_key=OPENAI_API_KEY)

API_BASE = "http://127.0.0.1:8000/execution-logs"
TOOLS_API = "http://127.0.0.1:8000/tools"
CAPABILITIES_FILE = Path(__file__).resolve().parents[4] / "SYSTEM_CAPABILITIES.md"

_http_client: httpx.AsyncClient | None = None
logger = logging.getLogger(__name__)


def _is_non_workflow_terminal_event(event_type: str) -> bool:
    return event_type == "ERROR" or event_type.endswith("_END")


def _looks_like_object_id(value: str) -> bool:
    if len(value) != 24:
        return False
    return all(ch in "0123456789abcdef" for ch in value.lower())


async def _is_workflow_run(run_id: str) -> bool:
    if not _looks_like_object_id(run_id):
        return False

    try:
        run = await prisma.workflowrun.find_unique(where={"id": run_id})
    except Exception:
        return False

    return run is not None


async def should_trigger_evaluation_for_event(run_id: str, event_type: str) -> bool:
    normalized_event = (event_type or "").strip().upper()
    if not run_id or not normalized_event:
        return False

    if not _is_non_workflow_terminal_event(normalized_event):
        return False

    if await _is_workflow_run(run_id):
        return normalized_event == "WORKFLOW_END"

    return True


async def trigger_evaluator_webhook_for_event(run_id: str, event_type: str) -> bool:
    if not await should_trigger_evaluation_for_event(run_id=run_id, event_type=event_type):
        return False

    encoded_run_id = quote_plus(run_id)
    url = f"{settings.API_BASE_URL}/evaluator-agent/run?run_id={encoded_run_id}"

    try:
        # Use a dedicated client for this internal webhook.
        # run_evaluator() closes the shared evaluator HTTP client at startup,
        # which can interrupt an in-flight request if we reuse that shared client.
        # Evaluator execution can take longer than a normal API request.
        async with httpx.AsyncClient(timeout=httpx.Timeout(300.0, connect=5.0)) as webhook_client:
            response = await webhook_client.post(url)
            response.raise_for_status()
        return True
    except Exception:
        logger.exception(
            "Failed to call evaluator webhook for run_id=%s event_type=%s url=%s",
            run_id,
            event_type,
            url,
        )
        return False


async def get_http_client() -> httpx.AsyncClient:
    global _http_client
    if _http_client is None:
        _http_client = httpx.AsyncClient(timeout=httpx.Timeout(300.0))
    return _http_client


async def close_http_client() -> None:
    global _http_client
    if _http_client is not None:
        await _http_client.aclose()
        _http_client = None


def load_capabilities_markdown() -> str:
    try:
        return CAPABILITIES_FILE.read_text(encoding="utf-8")
    except FileNotFoundError:
        return "No system capabilities documentation available."


def to_json_safe(data):
    try:
        return json.loads(json.dumps(data, default=str))
    except Exception:
        return str(data)


def filter_recent_runs(run_ids: list[dict], hours: int = 6) -> list[dict]:
    cutoff = datetime.now(UTC) - timedelta(hours=hours)

    def parse_ts(ts: str | None) -> datetime | None:
        try:
            return datetime.fromisoformat(ts.replace("Z", "+00:00")) if ts else None
        except Exception:
            return None

    return [r for r in run_ids if (ts := parse_ts(r.get("latestTimestamp"))) and ts >= cutoff]


def extract_key_info(logs: list[dict]) -> dict[str, list]:
    errors = []
    inputs = []
    outputs = []

    for log in logs:
        et = log.get("eventType")

        if et == "ERROR":
            errors.append(log)

        if et == "PROMPT_INPUT":
            inputs.append(log.get("content"))

        if et in ["LLM_OUTPUT", "AGENT_OUTPUT"]:
            outputs.append(log.get("content"))

    return {
        "errors": errors,
        "inputs": inputs,
        "outputs": outputs,
    }


async def evaluate_run(
    run_id: str, logs: list[dict], tools: list, capabilities_md: str
) -> tuple[dict, dict]:
    info = extract_key_info(logs)
    has_error = len(info["errors"]) > 0

    prompt = f"""
You are an expert LLM execution evaluator and debugging agent.

SYSTEM CAPABILITIES (Markdown):
{capabilities_md}

AVAILABLE TOOLS (with schemas):
{json.dumps(tools, indent=2)}

RUN ID: {run_id}

INPUTS:
{json.dumps(info["inputs"], indent=2)}

OUTPUTS:
{json.dumps(info["outputs"], indent=2)}

ERRORS:
{json.dumps(info["errors"], indent=2)}

TASK:

1. Infer INTENT
2. Define IDEAL execution (desiredBehavior)
3. Summarize OBSERVED execution

4. Detect:
- anomalies
- premature exits
- incorrect tool usage
- incorrect agent usage

   5. DIAGNOSE ROOT CAUSE:
 
   A. AGENT → wrong agent / bad prompt / incorrect tool usage
   B. CODE → unhandled exception in application logic / tool implementation bug / logic error
   C. EXTERNAL → infrastructure failure (missing Docker image, sandbox unavailable, container not found) / API failure / rate limits / network timeout / missing environment config / cost inefficiency
   D. FEATURE → missing feature or unimplemented integration (e.g., attempting to use Instagram, LinkedIn, or other unsupported services based on available capabilities)
   E. WORKFLOW_CONFIGURATION → incorrect or incomplete workflow setup, including invalid or placeholder values in inputs, missing required data, or improper sequencing of steps
   F. NONE

IMPORTANT: If the error originates from infrastructure setup (e.g. missing Docker images, sandbox containers not built, missing environment variables, connection refused to external services), classify as EXTERNAL — NOT CODE. CODE is reserved for bugs in the application logic itself, not missing deployment prerequisites.

6. Suggest FIX:
- must be actionable
- mention exact component to change

7. ASSIGN SCORE (0–1)

RETURN STRICT JSON:

{{
  "intent": "...",
  "desiredBehavior": "...",
  "observedBehavior": "...",

  "score": 0.0,
  "reason": "...",

    "diagnosis": {{
        "category": "AGENT | CODE | EXTERNAL | FEATURE | WORKFLOW_CONFIGURATION | NONE",
        "confidence": 0.0,
        "issue": "...",
        "rootCause": "...",
        "fix": "...",
        "severity": "low | medium | high | critical"
    }},

  "flags": {{
    "hasErrors": true,
    "anomalyDetected": false,
    "prematureExit": false
  }}
}}
"""

    response = await client.chat.completions.create(
        model=OPENAI_MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.1,
    )

    content = response.choices[0].message.content

    parsed: dict[str, Any] = {}
    if content:
        try:
            parsed = json.loads(content)
        except Exception:
            parsed = {
                "score": 0.0,
                "reason": "Parsing failure",
                "diagnosis": {
                    "category": "CODE",
                    "confidence": 0.5,
                    "issue": "Evaluator JSON parsing failure",
                    "rootCause": content[:300],
                    "fix": "Fix evaluator formatting",
                    "severity": "medium",
                },
                "flags": {
                    "hasErrors": has_error,
                    "anomalyDetected": True,
                    "prematureExit": False,
                },
                "intent": "",
                "desiredBehavior": "",
                "observedBehavior": "",
            }

    if has_error:
        parsed["flags"] = parsed.get("flags", {})
        parsed["flags"]["hasErrors"] = True

        error_summary = "; ".join(
            e.get("content", {}).get("error", str(e))[:100] for e in info["errors"]
        )
        parsed["reason"] = f"Execution failed with error: {error_summary}"

        category = parsed.get("diagnosis", {}).get("category", "NONE")
        error_text = json.dumps(info["errors"]).lower()

        if category == "NONE":
            if any(
                x in error_text
                for x in [
                    "invalid tool",
                    "schema",
                    "validation",
                    "missing required",
                    "unexpected argument",
                    "tool not found",
                ]
            ):
                category = "AGENT"
                parsed["diagnosis"]["category"] = "AGENT"
                parsed["diagnosis"]["issue"] = "Agent made invalid tool call"
                parsed["diagnosis"]["severity"] = "medium"

            elif any(
                x in error_text
                for x in [
                    "image not found",
                    "not found locally",
                    "build it with",
                    "docker",
                    "sandbox",
                    "container",
                    "connection refused",
                    "timed out",
                    "timeout",
                    "rate limit",
                    "rate_limit",
                    "api key",
                    "unauthorized",
                    "403",
                    "429",
                    "environment variable",
                    "no such file",
                    "permission denied",
                ]
            ):
                category = "EXTERNAL"
                parsed["diagnosis"]["category"] = "EXTERNAL"
                parsed["diagnosis"]["issue"] = "Infrastructure or external dependency failure"
                parsed["diagnosis"]["severity"] = "medium"
                parsed["diagnosis"]["rootCause"] = error_summary

            elif any(
                x in error_text
                for x in [
                    "unknown",
                    "placeholder",
                    "invalid id",
                    "missing required",
                    "validation failed",
                    "should be a valid",
                    "instead was",
                    "path failed validation",
                    "failed validation",
                    "invalid input",
                    "missing field",
                    "required field",
                    "not a valid",
                    "malformed",
                    "incorrect format",
                ]
            ):
                category = "WORKFLOW_CONFIGURATION"
                parsed["diagnosis"]["category"] = "WORKFLOW_CONFIGURATION"
                parsed["diagnosis"]["issue"] = "Invalid or incomplete workflow configuration"
                parsed["diagnosis"]["severity"] = "high"
                parsed["diagnosis"]["rootCause"] = error_summary

            else:
                category = "CODE"
                parsed["diagnosis"]["category"] = "CODE"
                parsed["diagnosis"]["issue"] = "Unhandled runtime error"
                parsed["diagnosis"]["severity"] = "high"
                parsed["diagnosis"]["rootCause"] = error_summary

        # Apply score penalty based on error category:
        # EXTERNAL errors are outside agent control — use a softer cap
        # FEATURE errors indicate missing capabilities — use a medium cap
        # WORKFLOW_CONFIGURATION errors indicate invalid setup — use a medium-high cap
        # AGENT/CODE errors indicate real failures — use a stricter cap
        if category == "EXTERNAL":
            parsed["score"] = min(parsed.get("score", 0.6), 0.6)
        elif category in ["FEATURE", "WORKFLOW_CONFIGURATION"]:
            parsed["score"] = min(parsed.get("score", 0.5), 0.5)
        else:
            parsed["score"] = min(parsed.get("score", 0.5), 0.3)

    return parsed, info


async def fetch_run_ids_from_db(hours: int = 6) -> list[dict]:
    """Fetch run_ids directly from the execution-logs collection."""
    from datetime import timedelta

    cutoff = datetime.now(UTC) - timedelta(hours=hours)

    logs = await prisma.executionlog.find_many(
        where={"timestamp": {"gte": cutoff}},
        distinct=["runId"],
        order={"timestamp": "desc"},
        take=50,
    )

    return [
        {"runId": log.runId, "latestTimestamp": log.timestamp}
        for log in logs
        if log.runId is not None
    ]


async def fetch_run_ids() -> list[dict]:
    http = await get_http_client()
    try:
        res = await http.get(f"{API_BASE}/run-ids")
        res.raise_for_status()
        return res.json().get("data", [])
    except httpx.HTTPStatusError:
        return await fetch_run_ids_from_db()


async def fetch_logs(run_id: str) -> list[dict]:
    http = await get_http_client()
    res = await http.get(f"{API_BASE}/search", params={"runId": run_id})
    res.raise_for_status()
    return res.json().get("data", [])


async def fetch_tools() -> list:
    http = await get_http_client()
    res = await http.get(TOOLS_API)
    res.raise_for_status()
    return res.json()


async def chat_with_evaluation_context(
    run_id: str,
    messages: list[dict[str, str]],
) -> str:
    capabilities_md = load_capabilities_markdown()
    evaluation = await prisma.evaluation.find_unique(where={"runId": run_id})

    logs: list[dict] = []
    try:
        logs = await fetch_logs(run_id)
    except Exception:
        logs = []

    info = extract_key_info(logs)

    summary_lines = [f"Run ID: {run_id}"]
    if evaluation is not None:
        summary_lines.extend(
            [
                f"Score: {evaluation.score}",
                f"Category: {evaluation.diagnosisCategory}",
                f"Severity: {evaluation.diagnosisSeverity}",
                f"Issue: {evaluation.diagnosisIssue or 'N/A'}",
                f"Root Cause: {evaluation.diagnosisRootCause or 'N/A'}",
                f"Fix: {evaluation.diagnosisFix or 'N/A'}",
                f"Intent: {evaluation.intent or 'N/A'}",
                f"Desired Behavior: {evaluation.desiredBehavior or 'N/A'}",
                f"Observed Behavior: {evaluation.observedBehavior or 'N/A'}",
            ]
        )
    else:
        summary_lines.append("No evaluation record exists yet for this run.")

    error_snippets = [
        str(item.get("content", {}).get("error", item.get("content", "")))[:300]
        for item in info.get("errors", [])
    ]
    if error_snippets:
        summary_lines.append("Errors:\n- " + "\n- ".join(error_snippets[:5]))

    system_prompt = (
        "You are an evaluation assistant. The user is inspecting one run. "
        "Use the run summary, run errors, and system capabilities reference. "
        "Ground your answer in what the platform actually supports. "
        "Be concrete and concise. "
        "When there is an issue, explain what happened and suggest next steps.\n\n"
        + "SYSTEM CAPABILITIES (Markdown):\n"
        + capabilities_md
        + "\n\n"
        + "\n".join(summary_lines)
    )

    sanitized_messages: list[dict[str, str]] = []
    for message in messages:
        role = message.get("role", "user")
        content = (message.get("content") or "").strip()
        if role not in {"user", "assistant"}:
            continue
        if not content:
            continue
        sanitized_messages.append({"role": role, "content": content})

    if not sanitized_messages:
        sanitized_messages = [{"role": "user", "content": "Summarize this run."}]

    response = await client.chat.completions.create(
        model=OPENAI_MODEL,
        messages=[{"role": "system", "content": system_prompt}, *sanitized_messages],
        temperature=0.2,
    )

    content = response.choices[0].message.content
    return content or "No response generated."


async def get_unevaluated_run_ids(hours: int = 6) -> list[str]:
    """Get run_ids from last N hours that don't have evaluations yet."""
    run_ids = await fetch_run_ids()
    recent_runs = filter_recent_runs(run_ids, hours)

    existing = await prisma.evaluation.find_many(
        where={"runId": {"in": [r["runId"] for r in recent_runs]}},
    )
    existing_ids = {e.runId for e in existing}

    return [r["runId"] for r in recent_runs if r["runId"] not in existing_ids]


async def create_github_issue(run_id, evaluation, info, logs):
    diagnosis = evaluation["diagnosis"]

    title = f"[AUTO][{diagnosis['severity'].upper()}] {diagnosis['issue'][:80]}"

    body = f"""## 🚨 Auto-Generated Issue

Run ID: `{run_id}`

### Intent
{evaluation.get("intent", "N/A")}

### Desired Behavior
{evaluation.get("desiredBehavior", "N/A")}

### Observed Behavior
{evaluation.get("observedBehavior", "N/A")}

### Issue
{diagnosis["issue"]}

### Root Cause
{diagnosis.get("rootCause", "N/A")}

### Fix
{diagnosis.get("fix", "N/A")}

<details>
<summary>Error Logs</summary>

```json
{json.dumps(info["errors"], indent=2)[:3000]}
```
</details>

<details>
<summary>Execution Logs (truncated)</summary>

```json
{json.dumps(logs, indent=2)[:5000]}
```
</details>
"""

    process = await asyncio.create_subprocess_exec(
        "gh",
        "issue",
        "create",
        "--title",
        title,
        "--body",
        body,
        "--label",
        "auto-generated",
        # "--label",
        # diagnosis["severity"],
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )

    stdout, stderr = await process.communicate()

    if process.returncode != 0:
        raise Exception(f"gh CLI failed: {stderr.decode()}")
    else:
        print(f"Issue created: {stdout.decode().strip()}")


async def run_evaluation(run_id: str) -> dict[str, Any] | None:
    """Run evaluation for a single run_id and store in DB."""
    tools = await fetch_tools()
    capabilities_md = load_capabilities_markdown()
    logs = await fetch_logs(run_id)

    if not logs:
        return None

    conversation_id = logs[0].get("conversationId", "")
    user_id = logs[0].get("userId", "")

    evaluation, info = await evaluate_run(run_id, logs, tools, capabilities_md)
    diagnosis = evaluation.get("diagnosis", {})
    await prisma.evaluation.upsert(
        where={"runId": run_id},
        data={
            "update": {
                "score": evaluation.get("score", 0.0),
                "reason": evaluation.get("reason"),
                "intent": evaluation.get("intent"),
                "desiredBehavior": evaluation.get("desiredBehavior"),
                "observedBehavior": evaluation.get("observedBehavior"),
                "diagnosisCategory": diagnosis.get("category", "NONE"),
                "diagnosisSeverity": diagnosis.get("severity", "medium"),
                "diagnosisIssue": diagnosis.get("issue"),
                "diagnosisRootCause": diagnosis.get("rootCause"),
                "diagnosisFix": diagnosis.get("fix"),
                "diagnosisConfidence": diagnosis.get("confidence"),
                "flagsHasErrors": evaluation.get("flags", {}).get("hasErrors"),
                "flagsAnomalyDetected": evaluation.get("flags", {}).get("anomalyDetected"),
                "flagsPrematureExit": evaluation.get("flags", {}).get("prematureExit"),
                "updatedAt": datetime.now(UTC),
            },
            "create": {
                "runId": run_id,
                "conversationId": conversation_id,
                "userId": user_id,
                "score": evaluation.get("score", 0.0),
                "reason": evaluation.get("reason"),
                "intent": evaluation.get("intent"),
                "desiredBehavior": evaluation.get("desiredBehavior"),
                "observedBehavior": evaluation.get("observedBehavior"),
                "diagnosisCategory": diagnosis.get("category", "NONE"),
                "diagnosisSeverity": diagnosis.get("severity", "medium"),
                "diagnosisIssue": diagnosis.get("issue"),
                "diagnosisRootCause": diagnosis.get("rootCause"),
                "diagnosisFix": diagnosis.get("fix"),
                "diagnosisConfidence": diagnosis.get("confidence"),
                "flagsHasErrors": evaluation.get("flags", {}).get("hasErrors"),
                "flagsAnomalyDetected": evaluation.get("flags", {}).get("anomalyDetected"),
                "flagsPrematureExit": evaluation.get("flags", {}).get("prematureExit"),
                "createdAt": datetime.now(UTC),
            },
        },
    )
    if evaluation["diagnosis"]["category"] in ["CODE", "FEATURE"]:
        try:
            await create_github_issue(run_id, evaluation, info, logs)
        except Exception as e:
            print(f"Issue creation failed for {run_id}: {e}")

    return {
        "runId": run_id,
        "score": evaluation.get("score"),
        "category": diagnosis.get("category"),
    }


async def run_evaluations_batch(run_ids: list[str], concurrency: int = 5) -> list[dict]:
    """Run evaluations for multiple run_ids with concurrency limit."""
    semaphore = asyncio.Semaphore(concurrency)

    async def evaluate_with_semaphore(rid: str) -> dict:
        async with semaphore:
            try:
                return await run_evaluation(rid)
            except Exception as e:
                return {"runId": rid, "error": str(e)}

    results = await asyncio.gather(*[evaluate_with_semaphore(rid) for rid in run_ids])
    return [r for r in results if r is not None]
