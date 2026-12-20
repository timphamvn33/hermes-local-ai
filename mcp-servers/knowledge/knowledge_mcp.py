#!/usr/bin/env python3
"""knowledge: stdio MCP server that lets the Hermes agent search the user's documents.

Run by Hermes with the repo's .venv python (needs numpy + fastembed):
  hermes mcp add knowledge --command <repo>/.venv/Scripts/python.exe --args <repo>/mcp-servers/knowledge/knowledge_mcp.py
Documents are added through the desktop app (Knowledge page); this server only reads.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "apps" / "backend"))

from app.knowledge.store import FastEmbedder, KnowledgeStore, default_db_path  # noqa: E402

_store = None


def store() -> KnowledgeStore:
    global _store
    if _store is None:
        _store = KnowledgeStore(default_db_path(), FastEmbedder())
    return _store


def t_search(a):
    hits = store().search(a["query"], int(a.get("k", 5)))
    if not hits:
        return "No matching passages in the user's knowledge base."
    parts = []
    for i, h in enumerate(hits, 1):
        where = f"{h.doc_name}" + (f", page {h.page}" if h.page else "")
        parts.append(f"[{i}] ({where})\n{h.text}")
    return "\n\n".join(parts) + "\n\nCite sources as (document, page)."


def t_list(_a):
    docs = store().list_documents()
    if not docs:
        return "The knowledge base is empty."
    return "\n".join(f"- {d['name']} ({d['chunks']} chunks" + (f", {d['pages']} pages" if d["pages"] else "") + ")"
                     for d in docs)


TOOLS = {
    "knowledge_search": (
        t_search,
        "Search the user's uploaded documents (PDFs, notes). Use for questions about their files. Returns passages with sources.",
        {"type": "object", "required": ["query"], "properties": {
            "query": {"type": "string", "description": "what to look for"},
            "k": {"type": "integer", "description": "passages to return (default 5)"}}}),
    "knowledge_list": (
        t_list, "List documents in the user's knowledge base.", {"type": "object", "properties": {}}),
}


def send(msg):
    sys.stdout.write(json.dumps(msg) + "\n")
    sys.stdout.flush()


def handle(req):
    m, rid = req.get("method"), req.get("id")
    if m == "initialize":
        return {"protocolVersion": req["params"].get("protocolVersion", "2024-11-05"),
                "capabilities": {"tools": {}}, "serverInfo": {"name": "knowledge", "version": "0.1.0"}}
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
    if rid is None:
        return None
    raise KeyError(m)


def main():
    sys.stdin.reconfigure(encoding="utf-8")  # pyright: ignore[reportAttributeAccessIssue]
    sys.stdout.reconfigure(encoding="utf-8")  # pyright: ignore[reportAttributeAccessIssue]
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
