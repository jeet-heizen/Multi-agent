from __future__ import annotations

"""
Proof-of-concept: drive a Steel.dev browser session using the agent-browser CLI.

Prerequisites:
  - Python deps (already in this repo):
        pip install steel-sdk
  - agent-browser CLI installed globally (pick one):
        npm install -g agent-browser && agent-browser install
        # or
        brew install agent-browser && agent-browser install

Environment:
  - STEEL_API_KEY: your Steel.dev API key

Run:
  cd apps/api
  python agent_browser_steel_poc.py
"""

import os
import subprocess
from typing import Sequence

from steel import Steel


def run_agent_browser(args: Sequence[str]) -> subprocess.CompletedProcess[str]:
    """
    Helper to run `agent-browser` with the given arguments.
    Raises CalledProcessError on failure.
    """
    cmd = ["agent-browser", *args]
    print(f"$ {' '.join(cmd)}")
    result = subprocess.run(cmd, text=True, capture_output=True)
    if result.stdout:
        print(result.stdout)
    if result.stderr:
        print(result.stderr)
    result.check_returncode()
    return result


def main() -> None:
    steel_api_key = os.environ.get("STEEL_API_KEY")
    if not steel_api_key:
        raise RuntimeError("STEEL_API_KEY is not set in the environment.")

    client = Steel(steel_api_key=steel_api_key)

    # 1) Create a Steel browser session.
    session = client.sessions.create(
        use_proxy=False,
        solve_captcha=False,
        api_timeout=900_000,
        block_ads=True,
        dimensions={"width": 1280, "height": 720},
    )

    print("Steel session created:")
    print(f"  id: {session.id}")
    print(f"  viewer URL: {session.session_viewer_url}")

    # Steel exposes a websocket_url field we can use as the CDP endpoint.
    cdp_url = f"{session.websocket_url}&apiKey={steel_api_key}"
    print(f"CDP URL for agent-browser: {cdp_url}")

    try:
        # 2) Open pags.ai in the Steel browser via agent-browser CDP mode.
        run_agent_browser(
            [
                "--cdp",
                cdp_url,
                "open",
                "https://pags.ai",
            ]
        )

        # 3) Snapshot interactive elements (great for AI agents).
        run_agent_browser(
            [
                "--cdp",
                cdp_url,
                "snapshot",
                "-i",
                "--json",
            ]
        )

        # 4) Try to find and click a “Privacy” link by visible text.
        # Adjust text/locators as needed for other sites.
        run_agent_browser(
            [
                "--cdp",
                cdp_url,
                "find",
                "text",
                "Privacy",
                "click",
            ]
        )

        # 5) Print the current URL after the click (likely the Privacy Policy page).
        run_agent_browser(
            [
                "--cdp",
                cdp_url,
                "get",
                "url",
            ]
        )

    finally:
        # 6) Always release the Steel session.
        try:
            client.sessions.release(session.id)
            print(f"Released Steel session {session.id}")
        except Exception as exc:  # pragma: no cover - best-effort cleanup
            print(f"Failed to release Steel session: {exc!r}")


if __name__ == "__main__":
    main()

