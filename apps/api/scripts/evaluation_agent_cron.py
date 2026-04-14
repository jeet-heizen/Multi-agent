import asyncio
import csv
import json
import os
from datetime import UTC, datetime, timedelta

import httpx
from openai import AsyncOpenAI

# -------------------------
# CONFIG
# -------------------------

API_BASE = "http://127.0.0.1:8001/execution-logs"
TOOLS_API = "http://127.0.0.1:8001/tools"
CAPABILITIES_FILE = "system_capabilities.md"

OPENAI_MODEL = "gpt-4.1-mini"
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "your-api-key-here")

OUTPUT_FILE = "execution_evaluations.csv"

client = AsyncOpenAI(api_key=OPENAI_API_KEY)

GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")
GITHUB_REPO = "jeet-heizen/Multi-agent"

_http_client: httpx.AsyncClient | None = None


async def get_http_client() -> httpx.AsyncClient:
    global _http_client
    if _http_client is None:
        _http_client = httpx.AsyncClient(timeout=httpx.Timeout(300.0))
    return _http_client


async def close_http_client():
    global _http_client
    if _http_client is not None:
        await _http_client.aclose()
        _http_client = None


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


# -------------------------
# FETCHERS
# -------------------------


async def fetch_run_ids():
    http = await get_http_client()
    res = await http.get(f"{API_BASE}/run-ids")
    res.raise_for_status()
    return res.json()["data"]


async def fetch_logs(run_id: str):
    http = await get_http_client()
    res = await http.get(f"{API_BASE}/search", params={"runId": run_id})
    res.raise_for_status()
    return res.json()["data"]


async def fetch_tools():
    http = await get_http_client()
    res = await http.get(TOOLS_API)
    res.raise_for_status()
    return res.json()


# -------------------------
# CAPABILITIES LOADER
# -------------------------


def load_capabilities_markdown():
    try:
        with open(CAPABILITIES_FILE) as f:
            return f.read()
    except FileNotFoundError:
        return "No system capabilities documentation available."


# -------------------------
# FILTER (last 6 hours)
# -------------------------


def filter_recent_runs(run_ids):
    cutoff = datetime.now(UTC) - timedelta(hours=6)

    def parse_ts(ts):
        try:
            return datetime.fromisoformat(ts.replace("Z", "+00:00"))
        except Exception:
            return None

    return [r for r in run_ids if (ts := parse_ts(r.get("latestTimestamp", ""))) and ts >= cutoff]


# -------------------------
# LOG PROCESSING
# -------------------------


def extract_key_info(logs):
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


# -------------------------
# LLM EVALUATION
# -------------------------


async def evaluate_run(run_id, logs, tools, capabilities_md):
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

A. AGENT → wrong agent / bad prompt  
B. CODE → exception / tool failure / logic bug (GitHub issue)  
C. EXTERNAL → API failure / rate limits / cost inefficiency  
D. NONE  

6. Suggest FIX:
- must be actionable
- mention exact component to change

7. Assign SCORE (0–1)

RETURN STRICT JSON:

{{
  "intent": "...",
  "desiredBehavior": "...",
  "observedBehavior": "...",

  "score": 0.0,
  "reason": "...",

  "diagnosis": {{
    "category": "AGENT | CODE | EXTERNAL | NONE",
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

    # Hard override
    if has_error:
        parsed["flags"]["hasErrors"] = True
        parsed["score"] = min(parsed.get("score", 0.5), 0.3)

        # Generate reason that includes error details
        error_summary = "; ".join(
            e.get("content", {}).get("error", str(e))[:100] for e in info["errors"]
        )
        parsed["reason"] = f"Execution failed with error: {error_summary}"

        category = parsed["diagnosis"].get("category", "NONE")

        if category == "NONE":
            # Heuristic classification
            error_text = json.dumps(info["errors"]).lower()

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
                parsed["diagnosis"]["category"] = "AGENT"
                parsed["diagnosis"]["issue"] = "Agent made invalid tool call"
                parsed["diagnosis"]["severity"] = "medium"

            else:
                parsed["diagnosis"]["category"] = "CODE"
                parsed["diagnosis"]["issue"] = "Unhandled runtime error"
                parsed["diagnosis"]["severity"] = "high"
                parsed["diagnosis"]["rootCause"] = error_summary

    return parsed, info


# -------------------------
# CSV WRITER
# -------------------------


def write_csv(rows):
    with open(OUTPUT_FILE, "w", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "runId",
                "evaluationScore",
                "reason",
                "diagnosisCategory",
                "diagnosisSeverity",
                "diagnosisIssue",
                "diagnosisFix",
                "intent",
                "desiredBehavior",
                "observedBehavior",
                "errorLogs",
                "runLog",
            ],
        )
        writer.writeheader()
        writer.writerows(rows)


async def evaluate_results_parallel(
    capabilities_md: str, tools, run_id: str, semaphore: asyncio.Semaphore
):
    async with semaphore:
        print(f"Evaluating {run_id}")

        logs = await fetch_logs(run_id)

        evaluation, info = await evaluate_run(run_id, logs, tools, capabilities_md)

        if evaluation["diagnosis"]["category"] == "CODE":
            try:
                await create_github_issue(run_id, evaluation, info, logs)
            except Exception as e:
                print(f"Issue creation failed for {run_id}: {e}")

        return {
            "runId": run_id,
            "evaluationScore": evaluation.get("score"),
            "reason": evaluation.get("reason"),
            "diagnosisCategory": evaluation["diagnosis"]["category"],
            "diagnosisSeverity": evaluation["diagnosis"]["severity"],
            "diagnosisIssue": evaluation["diagnosis"]["issue"],
            "diagnosisFix": evaluation["diagnosis"]["fix"],
            "intent": evaluation.get("intent"),
            "desiredBehavior": evaluation.get("desiredBehavior"),
            "observedBehavior": evaluation.get("observedBehavior"),
            "errorLogs": json.dumps(info["errors"])[:2000],
            "runLog": json.dumps(logs)[:5000],
        }


# -------------------------
# MAIN PIPELINE
# -------------------------


async def main():
    try:
        print("Fetching tools + capabilities...")
        tools = await fetch_tools()
        capabilities_md = load_capabilities_markdown()

        print("Fetching run IDs...")
        run_ids = await fetch_run_ids()
        run_ids = filter_recent_runs(run_ids)

        print(f"{len(run_ids)} runs found")

        if not run_ids:
            print("No recent runs to evaluate")
            return

        semaphore = asyncio.Semaphore(5)
        tasks = [
            evaluate_results_parallel(capabilities_md, tools, r["runId"], semaphore)
            for r in run_ids
        ]
        results = await asyncio.gather(*tasks)
        results = [r for r in results if r is not None]

        if results:
            write_csv(results)
            print(f"Saved → {OUTPUT_FILE}")
        else:
            print("No evaluations to save")
    finally:
        await close_http_client()


if __name__ == "__main__":
    asyncio.run(main())
