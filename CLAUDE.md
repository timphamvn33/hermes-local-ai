# hermes-local-ai

Building a harness (backend + desktop app + skills + MCP tools) around a locally installed Hermes Agent. See README for layout; docs/ are still placeholders.

- Use skill `hermes-harness-dev` for integration facts/dev loop and `hermes-agent-eval` to verify changes against the real agent.
- MCP server `hermes-harness` (mcp-servers/custom-tools/hermes_harness_mcp.py, registered in .mcp.json): `hermes_status`, `hermes_ask`, `hermes_logs`. Stdlib-only; add tools sparingly.
- Python: use `py -3.13` (bare `python` is the Store stub). Hermes itself lives in `%LOCALAPPDATA%\hermes`.
- `skills/` in this repo = skills for the *product's* Hermes agent; `.claude/skills/` = skills for Claude while developing.
