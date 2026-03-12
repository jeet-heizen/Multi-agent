from __future__ import annotations

import shlex
import subprocess
import time
from typing import Any, Sequence

import logging
from steel import Steel
from app.core.settings import settings


# System-level guidance that higher-level agents can use when deciding how to
# construct CLI scripts for this runner.
logger = logging.getLogger(__name__)


AGENT_BROWSER_SYSTEM_PROMPT = """
You control a remote Chrome browser using the `agent-browser` CLI connected over CDP.

You are given a task and must respond with a concise script of agent-browser commands
that, when executed in order, will complete the task in the browser.

Rules:
- DO NOT include the `agent-browser` binary itself; each line should start with the SUBCOMMAND.
  For example: `open https://pags.ai`, NOT `agent-browser open https://pags.ai`.
- DO NOT include the `--cdp` flag or WebSocket URL; the runtime will inject those for you.
- Use one command per line.
- Prefer this workflow:
  1) `open <url>`
  2) `snapshot -i --json` to inspect the page
  3) `find ...` or selector-based commands (`click`, `fill`, `scroll`, etc.)
  4) `get url` or `get text <selector>` to verify results
- Keep scripts short and deterministic. Avoid unnecessary navigation.
- Do not print explanations in the script; only commands.
"""


def _run_agent_browser(cdp_url: str, args: Sequence[str]) -> subprocess.CompletedProcess[str]:
    """
    Run a single agent-browser command against the given CDP URL.
    """
    cmd = ["agent-browser", "--cdp", cdp_url, *args]
    logger.info("[agent-browser] running: %s", " ".join(cmd))
    result = subprocess.run(cmd, text=True, capture_output=True)
    if result.stdout:
        logger.info("[agent-browser stdout]\n%s", result.stdout.strip())
    if result.stderr:
        logger.warning("[agent-browser stderr]\n%s", result.stderr.strip())
    # For now we surface stderr in the returned text rather than raising,
    # so the caller can return a best-effort result to the user.
    return result


def _normalize_agent_browser_args(args: list[str]) -> list[str]:
    """
    Fix up a few common shorthand patterns the AI may emit into valid agent-browser syntax.

    - `wait` -> `wait 3000`  (3s sleep)
    - `wait --load` -> `wait --load networkidle`
    - `wait --url` -> `wait --url "**"` (any URL change)
    """
    if not args:
        return args
    if args[0] != "wait":
        return args

    if len(args) == 1:
        return ["wait", "3000"]

    if len(args) == 2 and args[1] == "--load":
        return ["wait", "--load", "networkidle"]

    if len(args) == 2 and args[1] == "--url":
        return ["wait", "--url", "**"]

    return args


def run_computer_use_task(
    task: str,
    max_steps: int = 25,
    timeout_seconds: float = 300.0,
) -> dict[str, Any]:
    """
    Execute a sequence of agent-browser CLI commands against a Steel.dev browser.

    The *task* argument is expected to be a newline-separated list of agent-browser
    subcommands (WITHOUT the `agent-browser` binary or `--cdp` flag). For example:

        open https://pags.ai
        snapshot -i --json
        find text \"Privacy\" click
        get url

    A higher-level AI agent should use AGENT_BROWSER_SYSTEM_PROMPT to construct
    this script from a natural-language goal.
    """
    start = time.time()
    steel_api_key = settings.STEEL_API_KEY
    if not steel_api_key:
        return {"result": "Task failed: STEEL_API_KEY is not configured for Steel SDK.", "duration_seconds": 0.0}

    client = Steel(steel_api_key=steel_api_key)

    # Create a dedicated Steel session for this execution.
    session = client.sessions.create(
        use_proxy=False,
        solve_captcha=False,
        api_timeout=900_000,
        block_ads=True,
        dimensions={"width": 1280, "height": 720},
    )

    cdp_url = f"{session.websocket_url}&apiKey={steel_api_key}"

    try:
        lines = [ln.strip() for ln in task.splitlines()]
        commands: list[list[str]] = []
        for ln in lines:
            if not ln or ln.startswith("#"):
                continue
            commands.append(shlex.split(ln))
            if len(commands) >= max_steps:
                break

        if not commands:
            return {"result": "No agent-browser commands provided in task.", "duration_seconds": 0.0}

        last_stdout = ""
        last_stderr = ""
        for args in commands:
            norm_args = _normalize_agent_browser_args(list(args))
            logger.info("[computer_use] executing step: %s", " ".join(norm_args))
            proc = _run_agent_browser(cdp_url, norm_args)
            last_stdout = (proc.stdout or "").strip()
            last_stderr = (proc.stderr or "").strip()
            if proc.returncode != 0:
                duration = time.time() - start
                combined = last_stdout + ("\n" + last_stderr if last_stderr else "")
                msg = combined or f"agent-browser exited with code {proc.returncode}"
                return {"result": f"Task failed: {msg}", "duration_seconds": duration}

        duration = time.time() - start
        if last_stdout:
            return {"result": last_stdout, "duration_seconds": duration}
        if last_stderr:
            return {"result": last_stderr, "duration_seconds": duration}
        return {"result": "Task completed.", "duration_seconds": duration}
    finally:
        try:
            client.sessions.release(session.id)
        except Exception:
            # Best-effort cleanup.
            pass


