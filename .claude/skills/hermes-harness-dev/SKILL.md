---
name: hermes-harness-dev
description: Use when building or changing the harness around the local Hermes agent in this repo (apps/backend/app/harness, runtime, skills, mcp-servers). Gives the Hermes integration facts, the surfaces to integrate through, and the dev loop.
---

# Hermes harness development

## Facts about this machine's Hermes (verify with `hermes_status` before relying on them)
- Hermes Agent v1.0.7, CLI at `%LOCALAPPDATA%\hermes\bin\hermes`; home/config: `%LOCALAPPDATA%\hermes\config.yaml`; source: `...\hermes\hermes-agent`.
- Model: local llama.cpp, OpenAI-compatible `chat_completions` at `http://127.0.0.1:18434/v1` (needs API key; 401 without).
- Hermes skills dir: `%LOCALAPPDATA%\hermes\skills` (SKILL.md with YAML frontmatter: name, description, metadata.hermes.tags). External read-only skill dirs can be set in `config.yaml` under `skills:` — point it at this repo's `skills/` rather than copying.
- Hermes consumes MCP servers: `hermes mcp add <name> -- <cmd...>`, then `hermes mcp test <name>`.

## Integration surfaces (pick the lightest that works)
1. **Oneshot** `hermes -z "<prompt>"` — final text only. Best for tests/evals and simple backend calls (`hermes_ask`).
2. **API server platform** — OpenAI-compatible HTTP (`hermes-agent/gateway/platforms/api_server*.py`). Preferred for the FastAPI backend to call the agent. Read those files before designing the client; do not guess routes. **In use**: `apps/backend/app/harness/hermes_client.py` wraps the Runs API; verified wire facts (session = first run_id, exact approval body, approval timeout) are in `docs/DEVELOPMENT.md`. Gateway: `hermes gateway run` (needs `API_SERVER_KEY` in Hermes `.env`).
3. **`hermes serve`** — JSON-RPC/WebSocket on 127.0.0.1:9119 (what the Hermes desktop app uses). Only if streaming/session control is needed.
4. **ACP** (`hermes acp`) — if embedding in an editor-style client.

## Dev loop
1. Read the relevant Hermes source/`--help` first; this version is newer than most docs.
2. Change code under `apps/backend/app/harness/` (or `skills/`, `mcp-servers/`).
3. `hermes_status` → `hermes_ask` with a tiny prompt (use `clean: true` for reproducibility) → `hermes_logs level=WARNING since=10m` if anything is off.
4. Run backend tests with `py -3.13 -m pytest` (config in pyproject.toml).

## Rules
- Local 3B-class/quantized model is slow and weak at long tool chains: keep prompts, tool schemas and skill text short; one tool per concern.
- Never put secrets (API keys, config.yaml contents) in the repo, logs, or tool output; `data/` is gitignored runtime data.
- Don't edit `%LOCALAPPDATA%\hermes\config.yaml` by hand when `hermes config set` / `hermes mcp add` exists.
