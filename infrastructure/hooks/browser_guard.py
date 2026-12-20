#!/usr/bin/env python3
"""Hermes `pre_tool_call` hook for the agent's browser tools (registered by the app, Tools > Accounts).

Reads the hook payload on stdin and prints a Hermes directive: nothing (allow), a block,
or {"action": "approve"} which shows the user an approval card in the chat.
Registered with fail_closed, so a crash here blocks the browser call instead of allowing it.
Policy: apps/backend/app/connectors/policy.py. Settings: data/connectors.json.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "apps" / "backend"))

from app.connectors.policy import decide, load_settings, open_tab_urls  # noqa: E402


def main() -> None:
    payload = json.loads(sys.stdin.buffer.read().decode("utf-8") or "{}")
    settings = load_settings(ROOT / "data" / "connectors.json")
    tool = str(payload.get("tool_name") or "")
    tool_input = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    directive = decide(tool, tool_input, open_tab_urls(settings.get("profile_dir")), settings)
    if directive:
        sys.stdout.write(json.dumps(directive))


if __name__ == "__main__":
    main()
