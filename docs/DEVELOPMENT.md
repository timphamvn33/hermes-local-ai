# DEVELOPMENT

## Stack (Phase 1)

```
React UI (apps/desktop, Vite :5173) --/api proxy--> FastAPI backend (apps/backend, :8765)
  --> Hermes gateway API server (:8642, Runs API) --> llama-server router (:18434, started on demand by Hermes)
```

The backend keeps the Hermes API key server-side, only accepts local hosts and
origins (the agent runs tools on this machine), and passes the Runs event stream
through unchanged.

## One-time setup

1. Hermes API server key (stored in Hermes's own `.env`, never in this repo):
   ```powershell
   $k = py -3.13 -c "import secrets;print(secrets.token_urlsafe(32))"
   & "$env:LOCALAPPDATA\hermes\bin\hermes" config set API_SERVER_KEY $k
   ```
2. `npm run dev` creates `.venv` and installs the UI's dependencies on first run.

## Daily loop

| Command | What it does |
|---|---|
| `npm run dev` | Starts the gateway (if needed), backend and UI, and opens the browser |
| `npm test` | Backend tests (fake Hermes, no model needed) |
| `npm run typecheck` | Frontend typecheck |
| `npm run eval` | Baseline evals against the live agent (`-- -k files` to filter, `-- --label x` to tag) |

Eval results are written to `data/evals/results/` (gitignored). Run evals before and
after any change to prompts, skills, tools or the model quant, and compare.

## Hermes facts this code relies on (v1.0.7, verified in source)

- `POST /v1/runs {input, session_id?}` returns `{run_id}`. A conversation continues when
  later runs pass the **first run's `run_id`** as `session_id`.
- `GET /v1/runs/{id}/events` is SSE with `id:` = `seq`, and resumes with `Last-Event-ID`.
  Events: `tool.started`, `tool.completed`, `message.delta`, `reasoning.available`,
  `approval.request`, `approval.settled`, `run.completed|failed|cancelled|interrupted`.
- To answer approvals, send **exactly**
  `{choice, request_id: <prompt_id>, execution_generation}` to `POST /v1/runs/{id}/approval`.
  Any extra key is refused (`invalid_params`). An approval left unanswered expires after
  about 300 s, and the tool is blocked.
- The model runtime is Hermes-managed (`%LOCALAPPDATA%\hermes\runtimes\llamacpp\presets.ini`:
  64k context, q8_0 KV cache, flash attention).
- llama.cpp's prompt cache makes warm runs fast (~1.8 s for "hello"). Any change to tools
  or skills changes the system prompt and invalidates it; the backend re-warms after toggles.

### Toggles and uploads (verified live; no gateway restart needed)

- Toolsets: `hermes tools enable|disable --platform api_server NAME`. `GET /v1/toolsets`
  reports the enabled state for `api_server`.
- Skills: one **global** list, `skills.disabled`, written with
  `hermes config set --force skills.disabled '<json list>'` (or `config unset` when empty).
  `GET /v1/skills` **omits** disabled skills, so the backend reads their info from `SKILL.md`
  on disk to keep showing them.
- Cost: about 25 prompt tokens per skill. Toolsets cost more (skills ≈1.2k, file ≈1.3k,
  terminal ≈650).
- `skills.external_dirs` includes this repo's `skills/`, so uploaded skills
  (`skills/uploaded/<name>/SKILL.md`) are visible right away.
- MCP: `hermes mcp add NAME --command X --args Y` asks "Enable all tools? [Y/n]", so pipe
  `Y` on stdin. `hermes mcp list --json`, `mcp enable|disable|remove`. The gateway picks up
  MCP changes about **30 s** later, and runs started before then don't see the tool. The agent
  finds MCP tools lazily via `tool_search` / `tool_describe`.
- New GGUFs in `%LOCALAPPDATA%\hermes\models` are registered only when the gateway starts.

### Knowledge store

- `data/knowledge/kb.sqlite` (override with `HARNESS_KB_PATH`), WAL mode, shared by the
  backend and `mcp-servers/knowledge/knowledge_mcp.py`.
- Embeddings: fastembed `BAAI/bge-small-en-v1.5` on CPU, cached in `data/models/embeddings`.
  The model name is stored in the DB; if you change the model, re-ingest (search refuses a mismatch).
- Search: FTS5 BM25 + cosine, top 30 of each, merged with RRF (k=60).

## Desktop shell (Tauri)

`apps/desktop/src-tauri` is configured (`devUrl` :5173, `frontendDist` ../dist), but it
needs Rust (`winget install Rustlang.Rustup`) and the Tauri CLI before `npm run tauri dev`
works. Until then the UI runs in the browser.
