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

API_BASE = "http://127.0.0.1:8000/execution-logs"
TOOLS_API = "http://127.0.0.1:8000/tools"
CAPABILITIES_FILE = "system_capabilities.md"

OPENAI_MODEL = "gpt-4.1-mini"
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "your-api-key-here")

OUTPUT_FILE = "execution_evaluations.csv"

client = AsyncOpenAI(api_key=OPENAI_API_KEY)


# -------------------------
# FETCHERS
# -------------------------


async def fetch_run_ids():
    async with httpx.AsyncClient(timeout=httpx.Timeout(30.0)) as http:
        res = await http.get(f"{API_BASE}/run-ids")
        res.raise_for_status()
        return res.json()["data"]


async def fetch_logs(run_id: str):
    async with httpx.AsyncClient(timeout=httpx.Timeout(30.0)) as http:
        res = await http.get(f"{API_BASE}/search", params={"runId": run_id})
        res.raise_for_status()
        return res.json()["data"]


async def fetch_tools():
    async with httpx.AsyncClient(timeout=httpx.Timeout(30.0)) as http:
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

        if parsed["diagnosis"]["category"] == "NONE":
            parsed["diagnosis"]["category"] = "CODE"
            parsed["diagnosis"]["issue"] = "Unhandled ERROR event"
            parsed["diagnosis"]["severity"] = "high"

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


# -------------------------
# MAIN PIPELINE
# -------------------------

MAX_CONCURRENT_EVALUATIONS = 10


async def evaluate_run_task(run_id, tools, capabilities_md, semaphore):
    async with semaphore:
        print(f"Evaluating {run_id}")
        logs = await fetch_logs(run_id)
        evaluation, info = await evaluate_run(run_id, logs, tools, capabilities_md)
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


async def main():
    print("Fetching tools + capabilities...")
    tools = await fetch_tools()
    capabilities_md = load_capabilities_markdown()

    print("Fetching run IDs...")
    run_ids = await fetch_run_ids()
    run_ids = filter_recent_runs(run_ids)

    print(f"{len(run_ids)} runs found")

    semaphore = asyncio.Semaphore(MAX_CONCURRENT_EVALUATIONS)
    tasks = [evaluate_run_task(r["runId"], tools, capabilities_md, semaphore) for r in run_ids]
    results = await asyncio.gather(*tasks)

    write_csv(results)
    print(f"Saved → {OUTPUT_FILE}")


if __name__ == "__main__":
    asyncio.run(main())
