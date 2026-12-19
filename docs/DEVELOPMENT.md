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

## Desktop shell (Tauri)

`apps/desktop/src-tauri` is configured (`devUrl` :5173, `frontendDist` ../dist), but it
needs Rust (`winget install Rustlang.Rustup`) and the Tauri CLI before `npm run tauri dev`
works. Until then the UI runs in the browser.
