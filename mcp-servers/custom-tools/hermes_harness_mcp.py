#!/usr/bin/env python3
"""hermes-harness: minimal stdio MCP server for developing a harness around Hermes Agent.

Zero dependencies (stdlib only). Three tools, deliberately small:
  hermes_status  - health of Hermes, its gateway and the local llama.cpp endpoint
  hermes_ask     - send ONE prompt to Hermes (`hermes -z`) and return the final text
  hermes_logs    - filtered tail of Hermes logs (agent/errors/gateway/...)

Everything else (config, skills, sessions) is reachable with plain shell + the
`hermes` CLI, so it is intentionally NOT wrapped here.
"""
import json
import os
import re
import shutil
import socket
import subprocess
import sys
from urllib.parse import urlparse

MAX_OUT = 8000
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
HERMES = shutil.which("hermes") or os.path.expandvars(r"%LOCALAPPDATA%\hermes\bin\hermes.exe")
HERMES_HOME = os.path.expandvars(r"%LOCALAPPDATA%\hermes")


def run(args, timeout=60, cwd=None):
    try:
        p = subprocess.run(
            [HERMES, *args], capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=timeout, cwd=cwd, stdin=subprocess.DEVNULL,
        )
        out = (p.stdout or "") + (("\n[stderr]\n" + p.stderr) if p.stderr.strip() else "")
        out = ANSI.sub("", out).strip()
        if p.returncode:
            out = f"[exit {p.returncode}]\n{out}"
    except subprocess.TimeoutExpired:
        out = f"[timeout after {timeout}s]"
    except FileNotFoundError:
        out = f"[hermes not found at {HERMES}]"
    return out if len(out) <= MAX_OUT else out[:MAX_OUT] + f"\n...[truncated, {len(out)} chars]"


def llama_base_url():
    try:
        txt = open(os.path.join(HERMES_HOME, "config.yaml"), encoding="utf-8").read()
        m = re.search(r'^\s*base_url:\s*"?([^"\s#]+)', txt, re.M)
        return m.group(1) if m else None
    except OSError:
        return None


def port_open(url):
    u = urlparse(url)
    try:
        with socket.create_connection((u.hostname, u.port or 80), timeout=2):
            return True
    except OSError:
        return False


def t_status(_a):
    base = llama_base_url()
    lines = [run(["status"], 30)]
    if base:
        lines.append(f"\nllama.cpp endpoint {base}: {'UP' if port_open(base) else 'DOWN'}")
    return "\n".join(lines)


def t_ask(a):
    prompt = a["prompt"]
    args = ["-z", prompt]
    if a.get("toolsets"):
        args += ["-t", a["toolsets"]]
    if a.get("skills"):
        args += ["--skills", a["skills"]]
    # --ignore-user-config/--ignore-rules give a reproducible, clean run for evals
    if a.get("clean"):
        args += ["--ignore-user-config", "--ignore-rules"]
    return run(args, int(a.get("timeout", 180)), a.get("cwd"))


def t_logs(a):
    args = ["logs", a.get("log", "agent"), "-n", str(a.get("lines", 50))]
    if a.get("level"):
        args += ["--level", a["level"]]
    if a.get("since"):
        args += ["--since", a["since"]]
    if a.get("session"):
        args += ["--session", a["session"]]
    return run(args, 30)


TOOLS = {
    "hermes_status": (t_status, "Health check: Hermes status, gateway, and whether the local llama.cpp model endpoint is reachable. Call first when something seems broken.",
                      {"type": "object", "properties": {}}),
    "hermes_ask": (t_ask, "Send a single prompt to the local Hermes agent (hermes -z) and return only its final answer. Use to test harness behavior end-to-end. Slow on a local model; keep prompts small.",
                   {"type": "object", "required": ["prompt"], "properties": {
                       "prompt": {"type": "string"},
                       "toolsets": {"type": "string", "description": "comma list, e.g. 'file,terminal'"},
                       "skills": {"type": "string", "description": "comma list of Hermes skills to preload"},
                       "clean": {"type": "boolean", "description": "ignore user config/rules for reproducible evals"},
                       "cwd": {"type": "string"},
                       "timeout": {"type": "integer", "description": "seconds, default 180"}}}),
    "hermes_logs": (t_logs, "Tail Hermes logs. log: agent|errors|gateway|gui|desktop. Filter by level (WARNING/ERROR), since (e.g. 30m), or session id.",
                    {"type": "object", "properties": {
                        "log": {"type": "string"}, "lines": {"type": "integer"}, "level": {"type": "string"},
                        "since": {"type": "string"}, "session": {"type": "string"}}}),
}


def send(msg):
    sys.stdout.write(json.dumps(msg) + "\n")
    sys.stdout.flush()


def handle(req):
    m, rid = req.get("method"), req.get("id")
    if m == "initialize":
        return {"protocolVersion": req["params"].get("protocolVersion", "2024-11-05"),
                "capabilities": {"tools": {}}, "serverInfo": {"name": "hermes-harness", "version": "0.1.0"}}
    if m == "tools/list":
        return {"tools": [{"name": n, "description": d, "inputSchema": s} for n, (_, d, s) in TOOLS.items()]}
    if m == "tools/call":
        name, args = req["params"]["name"], req["params"].get("arguments") or {}
        if name not in TOOLS:
            return {"content": [{"type": "text", "text": f"unknown tool {name}"}], "isError": True}
        try:
            return {"content": [{"type": "text", "text": TOOLS[name][0](args)}]}
        except Exception as e:  # report, never crash the server
            return {"content": [{"type": "text", "text": f"error: {e}"}], "isError": True}
    if m == "ping":
        return {}
    if rid is None:  # notification
        return None
    raise KeyError(m)


def main():
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        req = json.loads(line)
        try:
            res = handle(req)
        except KeyError:
            send({"jsonrpc": "2.0", "id": req.get("id"), "error": {"code": -32601, "message": "method not found"}})
            continue
        if req.get("id") is not None and res is not None:
            send({"jsonrpc": "2.0", "id": req["id"], "result": res})


if __name__ == "__main__":
    main()
