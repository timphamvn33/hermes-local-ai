#!/usr/bin/env python3
"""Template for a custom Hermes tool: a single-file stdio MCP server (standard library only).

How to use:
  1. Copy this file and rename it (the file name becomes the tool server's name, e.g. dice.py -> "dice").
  2. Replace the example tool below with your own: a function + a description + an input schema.
  3. Upload it on the app's Tools page. Hermes starts it with the project's Python (.venv),
     so numpy/httpx/etc. from the venv are available too.

Keep descriptions short and schemas small: the local model reads them on every message.
"""
import json
import random
import sys


def roll_dice(args: dict) -> str:
    sides = int(args.get("sides", 6))
    count = max(1, min(int(args.get("count", 1)), 20))
    rolls = [random.randint(1, max(2, sides)) for _ in range(count)]
    return f"Rolled {rolls} (total {sum(rolls)})"


# name -> (function, description, JSON schema for the arguments)
TOOLS = {
    "roll_dice": (
        roll_dice,
        "Roll dice. Use when the user asks for a random dice roll.",
        {"type": "object", "properties": {
            "sides": {"type": "integer", "description": "sides per die (default 6)"},
            "count": {"type": "integer", "description": "number of dice (default 1)"}}},
    ),
}


# ---- MCP plumbing (no need to change below) ----
def _send(msg):
    sys.stdout.write(json.dumps(msg) + "\n")
    sys.stdout.flush()


def _handle(req):
    method = req.get("method")
    if method == "initialize":
        return {"protocolVersion": req["params"].get("protocolVersion", "2024-11-05"),
                "capabilities": {"tools": {}}, "serverInfo": {"name": "example-tool", "version": "0.1.0"}}
    if method == "tools/list":
        return {"tools": [{"name": n, "description": d, "inputSchema": s} for n, (_, d, s) in TOOLS.items()]}
    if method == "tools/call":
        name, args = req["params"]["name"], req["params"].get("arguments") or {}
        if name not in TOOLS:
            return {"content": [{"type": "text", "text": f"unknown tool {name}"}], "isError": True}
        try:
            return {"content": [{"type": "text", "text": str(TOOLS[name][0](args))}]}
        except Exception as e:  # report errors to the agent instead of crashing
            return {"content": [{"type": "text", "text": f"error: {e}"}], "isError": True}
    if method == "ping":
        return {}
    if req.get("id") is None:  # notifications need no reply
        return None
    raise KeyError(method)


def main():
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    for line in sys.stdin:
        if not line.strip():
            continue
        req = json.loads(line)
        try:
            res = _handle(req)
        except KeyError:
            _send({"jsonrpc": "2.0", "id": req.get("id"), "error": {"code": -32601, "message": "method not found"}})
            continue
        if req.get("id") is not None and res is not None:
            _send({"jsonrpc": "2.0", "id": req["id"], "result": res})


if __name__ == "__main__":
    main()
