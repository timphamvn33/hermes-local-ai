# Hermes Local AI

A local-first AI agent for your desktop. It wraps a locally installed
[Hermes Agent](https://hermes-agent.nousresearch.com/docs) and a local model
(Inkling 2 Mini, served by llama.cpp) with a chat UI, a thin backend, evals, and
local RAG (your own documents), MCP tools and skills you can switch on and off. Nothing leaves your machine.

> **Status:** Phase 0 (runtime + baseline) and Phase 1 (chat app) are done. Phase 2 has started:
> model warm-up, the Tools / Skills / Knowledge pages, uploads and local RAG all work.
> The app runs in the browser at `http://localhost:5173`. The native desktop window
> (Tauri) is configured but not built yet.

![Hermes Agents chat screen: sidebar with Chat, Tools, Skills and Knowledge pages, the start screen, and the status bar](docs/images/app-chat.png)

---

## Architecture

```
┌──────────────────────────── UI: React + TypeScript (Vite :5173) ────────────────────────────┐
│  Sidebar (chats) │ Chat (streaming markdown) │ Tool timeline │ Approval cards │ Status bar   │
│  Tools page (toolset + MCP switches) │ Skills page (switches, upload) │ Knowledge page (RAG) │
└───────────────┬─────────────────────────────────────────────────────────────────────────────┘
                │  /api/*  (Vite dev proxy · same origin)
┌───────────────▼──────────── Backend: FastAPI (Python 3.13, :8765) ──────────────────────────┐
│  • holds the Hermes API key (never sent to the UI)                                          │
│  • accepts only local hosts/origins (the agent runs tools on this PC)                        │
│  • proxies the Runs API and passes the SSE event stream through unchanged                   │
│  • warm-up: loads the model + prompt cache at start and after every toggle                  │
│  • admin: toggles toolsets/skills/MCP via the `hermes` CLI; saves uploaded skills and tools  │
│  • knowledge store: SQLite FTS5 (BM25) + fastembed vectors, merged with RRF                 │
└───────────────┬─────────────────────────────────────────────────────────────────────────────┘
                │  HTTP + SSE, Bearer API_SERVER_KEY
┌───────────────▼──────────── Hermes Agent gateway · API server (:8642) ──────────────────────┐
│  agent loop · tools · approvals · sessions · memory (MEMORY.md/USER.md) · skills + curator  │
└───────────────┬───────────────────────────────────────────────┬─────────────────────────────┘
                │  OpenAI-compatible chat API                    │  MCP (stdio)
┌───────────────▼────────────────────────────┐   ┌──────────────▼──────────────────────────────┐
│ llama-server router (:18434)               │   │ MCP: knowledge (knowledge_search, list)     │
│ Inkling-2-Mini-UD-IQ3_XXS · 64k ctx · q8 KV │   │      + your uploaded tools (mcp-servers/user)│
│ started on demand by Hermes · RTX 4060 Ti   │   └─────────────────────────────────────────────┘
└────────────────────────────────────────────┘
```

**One chat turn:**
1. The UI sends `POST /api/runs`, and the backend forwards it to Hermes `POST /v1/runs`, which returns a `run_id`.
2. The UI then reads `GET /api/runs/{id}/events` (SSE). The events are:
   - `tool.started` / `tool.completed`, shown as steps in the timeline
   - `message.delta`, the reply streaming in
   - `approval.request`, which shows an approval card; your answer goes to `POST /api/runs/{id}/approval`
   - `run.completed` (or failed/cancelled), the final answer plus token usage
3. Later turns pass the first `run_id` back as `session_id` to continue the conversation.

---

## Tech stack

| Layer | Technology | Where |
|---|---|---|
| UI | React 18, TypeScript 5, Vite 6, react-markdown + remark-gfm, plain CSS (light/dark) | `apps/desktop/src` |
| Desktop shell | Tauri 2 (configured, **needs Rust to build**) | `apps/desktop/src-tauri` |
| Backend | Python 3.13, FastAPI, Uvicorn, httpx (async + SSE streaming) | `apps/backend/app` |
| Backend tests | pytest, fake Hermes via `httpx.MockTransport` (no model needed) | `apps/backend/tests` |
| RAG | fastembed (ONNX, CPU, `BAAI/bge-small-en-v1.5`), SQLite FTS5 + numpy cosine, RRF fusion, pypdf | `apps/backend/app/knowledge`, `mcp-servers/knowledge` |
| Agent | Hermes Agent v1.0.7 (gateway API server, Runs API) | `%LOCALAPPDATA%\hermes` |
| Model runtime | llama.cpp `llama-server` (CUDA, router mode), managed by Hermes | `%LOCALAPPDATA%\hermes\runtimes\llamacpp` |
| Model | Inkling 2 Mini (26.4B MoE, ~3.4B active), GGUF `UD-IQ3_XXS` | `%LOCALAPPDATA%\hermes\models` |
| Evals | Python stdlib runner + JSON task set | `evals/` |
| Dev tooling for Claude Code | `hermes-harness` MCP server (stdlib), project skills | `mcp-servers/custom-tools`, `.claude/skills` |

---

## Run the project

### Prerequisites

- Windows 11, Python 3.13 (`py -3.13`), Node.js 22+, and Hermes Agent installed with the local model.
- **One-time:** give Hermes's API server a key. It's stored in Hermes's own `.env`, never in this repo:
  ```powershell
  $k = py -3.13 -c "import secrets;print(secrets.token_urlsafe(32))"
  & "$env:LOCALAPPDATA\hermes\bin\hermes" config set API_SERVER_KEY $k
  ```

### Everything at once

```powershell
npm run dev        # starts the Hermes gateway (if needed), backend and UI, then opens http://localhost:5173
```

On first run it creates `.venv` and installs the UI's dependencies.

### Each layer separately (3 terminals)

| Layer | Command | URL / check |
|---|---|---|
| 1. Hermes gateway | `& "$env:LOCALAPPDATA\hermes\bin\hermes" gateway run` | `curl http://127.0.0.1:8642/v1/health` |
| 2. Backend | `npm run backend` (= `cd apps/backend; ..\..\.venv\Scripts\python -m app.main`) | `curl http://127.0.0.1:8765/api/health` |
| 3. UI | `npm run ui` (= `npm --prefix apps/desktop run dev`) | open `http://localhost:5173` |

The model server (`:18434`) needs no command. Hermes starts it on the first message.

### Stop Hermes and free the GPU

The model runs inside the Hermes gateway (`hermes gateway run` → llama-server router → model
process), so stopping the gateway also stops the model.

**Option 1: stop everything (recommended).** Press **Ctrl+C** in the terminal running
`hermes gateway run`. If you can't find that window:

```powershell
Stop-Process -Id (Get-CimInstance Win32_Process | ? { $_.CommandLine -match 'hermes.exe" gateway run' }).ProcessId
Get-Process llama-server -ErrorAction SilentlyContinue | Stop-Process   # Windows leaves the model process behind after a force-kill
```

**Option 2: unload only the model and keep Hermes running.** This frees GPU memory, and the
model reloads automatically on the next message:

```powershell
$key = (Get-Content "$env:LOCALAPPDATA\hermes\runtimes\llamacpp\.api_key" -Raw).Trim()
Invoke-RestMethod -Method Post http://127.0.0.1:18434/models/unload `
  -Headers @{ Authorization = "Bearer $key" } -ContentType 'application/json' `
  -Body '{"model":"Inkling-2-Mini-UD-IQ3_XXS"}'   # use the name from model.default
```

**Check:** `nvidia-smi --query-gpu=memory.used --format=csv` should drop from about 12–14 GB to under 1 GB.

To stop the backend and UI, press Ctrl+C in their terminals, or close the minimized windows
that `npm run dev` opened.

### Tools, skills and knowledge (in the app)

| Page | What you can do |
|---|---|
| **Tools** (`#tools`) | Turn Hermes toolsets and MCP servers on/off. Upload a tool: a Python MCP server file (start from [mcp-servers/templates/example_tool.py](mcp-servers/templates/example_tool.py)). It is saved to `mcp-servers/user/` and registered with Hermes. |
| **Skills** (`#skills`) | Turn skills on/off (one at a time, per category, or all). Upload a `SKILL.md`. It is saved to `skills/uploaded/` and Hermes sees it right away. |
| **Knowledge** (`#knowledge`) | Drop PDF / txt / md / csv / json / code files. They are chunked, embedded and searchable; the agent uses the `knowledge_search` tool and cites file + page. Has a test search box. |
| **Tools → Accounts** | GitHub, Gmail, YouTube, Facebook. Press **Log in** and sign in yourself in a window of the agent's own Chromium profile (`data/browser-profile`); no password goes through the app. Per site: on/off, and **Ask first** (an approval card before the agent clicks, types, sends or posts) or **Bypass**. Enforced by a Hermes `pre_tool_call` hook ([infrastructure/hooks/browser_guard.py](infrastructure/hooks/browser_guard.py)). |
| **Monitor** (`#monitor`) | This chat's context-window fill, auto-compact on/off + threshold (Hermes `compression.*`), generation speed (current / highest / lowest / average tok/s), VRAM use with a near-ceiling warning. The same figures are in the status bar. |

Notes:
- Each switch makes the **next** message slower once, because the prompt cache is rebuilt. The backend warms it up again for you.
- MCP changes (tool on/off/upload) reach the agent about 30 s later, when Hermes reloads MCP servers.
- Skill switches are global in Hermes (they also apply to the Hermes CLI). The `hermes-agent` skill can't be turned off.
- The prompt meter shows how many tokens Hermes sends with every message. Fewer tools and skills = faster replies.

### Test, check, evaluate

| Command | What it does |
|---|---|
| `npm test` | Backend tests (28 tests, fake Hermes, fake embedder) |
| `npm run typecheck` | Frontend TypeScript check |
| `npm run build` | Production build of the UI to `apps/desktop/dist` |
| `npm run eval` | 12 baseline tasks against the **live** agent (results go to `data/evals/results/`) |
| `npm run eval -- -k files --label my-change` | Only the matching tasks, tagged for comparison |

---

## Project map

```
hermes-local-ai/
├─ apps/
│  ├─ backend/                      FastAPI backend (Python)
│  │  ├─ app/
│  │  │  ├─ main.py                 app factory, host/origin guards, uvicorn entry
│  │  │  ├─ api/routes.py           /api/health, /api/runs, events (SSE), stop, approval
│  │  │  ├─ api/manage.py           /api/warmup, toolsets, mcp, skills, knowledge (upload/search)
│  │  │  ├─ core/config.py          settings, reads Hermes API key + model URL
│  │  │  ├─ harness/hermes_client.py  async client for the Hermes Runs API
│  │  │  ├─ harness/hermes_admin.py   toggles + uploads through the `hermes` CLI
│  │  │  ├─ knowledge/store.py      ingest (PDF/text), chunking, embeddings, hybrid search
│  │  │  └─ services/warmup.py      model + prompt-cache warm-up
│  │  └─ tests/                     api, admin, knowledge, warmup, manage-api tests
│  └─ desktop/                      UI (React + Vite) and Tauri shell
│     ├─ src/
│     │  ├─ app/App.tsx             layout: sidebar + chat + status bar
│     │  ├─ components/chat/        ChatView (composer, empty state), AgentMessage
│     │  ├─ components/execution/   ToolTimeline, ApprovalCard
│     │  ├─ components/sidebar/     chat list
│     │  ├─ components/shared/      StatusBar, Switch, PromptMeter, DropZone
│     │  ├─ services/api.ts         REST calls + SSE reader with Last-Event-ID resume
│     │  ├─ stores/sessions.ts      chat state, Hermes event → UI reducer, local storage
│     │  ├─ hooks/useHealth.ts      health polling
│     │  ├─ types/                  shared TS types
│     │  ├─ features/               tools/, skills/, knowledge/ pages
│     │  ├─ config.ts               your name + the greeting text
│     │  └─ styles.css              theme tokens (light/dark) and layout
│     ├─ src-tauri/                 Tauri config (main.rs is still a stub)
│     └─ vite.config.ts             dev server :5173, /api proxy → :8765
├─ evals/
│  ├─ tasks.json                    12 tasks: chat, reasoning, JSON, tools, files, memory
│  └─ run_evals.py                  runner (Runs API, auto-approves inside a scratch workspace)
├─ mcp-servers/
│  ├─ custom-tools/hermes_harness_mcp.py  dev MCP server (for Claude Code): hermes_status / ask / logs
│  ├─ knowledge/knowledge_mcp.py    RAG MCP server for the agent: knowledge_search, knowledge_list
│  ├─ templates/example_tool.py     starting point for your own tool
│  └─ user/                         tools uploaded from the app
├─ infrastructure/scripts/dev.ps1   one-command dev launcher
├─ skills/                          skills for the product's Hermes agent (uploaded/ = from the app)
├─ packages/                        shared-types, api-contracts, ui-components (empty)
├─ resources/                       models, inference, runtime (empty)
├─ data/                            runtime data, gitignored (eval results, knowledge/kb.sqlite, embedding model)
├─ docs/                            DEVELOPMENT.md (filled in); other docs still placeholders
├─ .claude/skills/                  skills for Claude Code while developing this repo
├─ package.json                     root scripts (dev, test, eval, …)
└─ pyproject.toml                   Python deps + pytest config
```

---

## Progress

### Done

**Phase 0: runtime and baseline**
- [x] The model runtime is verified as Hermes-managed: llama-server router, 64k context, q8 KV cache, flash attention, started on demand.
- [x] Hermes gateway API server enabled (local only, bearer key in Hermes's `.env`).
- [x] Runs API checked against the Hermes source (routes, event names, session rule, approval body).
- [x] Baseline eval: **12/12 passed**, 66 s total, about 5.5 s and 13.6k input tokens per task (IQ3_XXS quant).

**Phase 1: chat app**
- [x] FastAPI backend: health, create run, SSE pass-through with resume, stop, approvals.
- [x] Security: API key stays server-side; local hosts and origins only; strict `run_id` validation.
- [x] React UI: streaming markdown replies, live tool timeline, approval cards, stop button, time and token counts, health bar, multiple chats (saved in local storage), light/dark theme.
- [x] Multi-turn conversations (Hermes session continuity).
- [x] One-command dev launcher, backend tests (9/9), typecheck and build passing.
- [x] Verified live: tool run → approval → command executed → final answer, through the UI's API path.
- [x] **Model quant comparison:** IQ3_XXS vs Q4_K_XL both score 12/12; IQ3 is about 3.9× faster, so IQ3 stays the default ([evals/README.md](evals/README.md)).

**Phase 2: speed, control, knowledge (in progress)**
- [x] Warm-up at backend start: first "hello" went from 14.9 s to about 1.8 s.
- [x] Greeting message from the agent and a prompt-size meter.
- [x] Tools page: toolset and MCP switches, tool upload, delete (switches apply without a restart).
- [x] Skills page: search, per-category and all on/off, `SKILL.md` upload, delete.
- [x] Knowledge page and RAG: PDF/text ingest, hybrid BM25 + vector search, `knowledge_search` MCP tool. Verified: the agent answered from an uploaded PDF and cited the page.
- [x] Evals after the changes: 12/12 in 61.9 s (no regression).
- [x] Monitor: context fill per chat (llama-server slots), auto-compact switch, tok/s stats (llama-server metrics), VRAM (nvidia-smi).
- [x] Accounts through the agent's logged-in browser, with a hook that blocks turned-off sites and asks before writes. Verified live: blocked when off, reading allowed, typing on GitHub raised an approval card and "deny" stopped it.

### Not done yet

- [ ] **Native desktop window:** Tauri needs Rust (`winget install Rustlang.Rustup`) and `src-tauri/main.rs` wiring.
- [ ] **Clarifying questions:** the agent's mid-task questions aren't shown in the UI yet.
- [ ] **Full chat tested by hand in the UI:** only the API path and the start screen have been checked.
- [ ] **Harder evals:** the current set is too easy to tell setups apart; add multi-step tasks.
- [ ] **Prompt overhead:** now in your hands on the Tools/Skills pages; no recommended "lean" preset yet.
- [ ] **RAG extras:** reranker, citations shown as chips in the chat, OCR for scanned PDFs, Word/Excel files, RAG evals.
- [ ] **Phase 3, trust:** memory and skills editors, model manager (start/stop, VRAM, quant swap), approval history.
- [ ] **Phase 4, smarts:** tuned toolsets, plan/act/verify skills, a larger eval suite.
- [ ] **Phase 5, reach:** optional cloud escalation (with consent), voice, image input, scheduled jobs.
- [ ] **Packaging:** installer, auto-start of the gateway, CI (`.github/workflows` is empty).

---

## More docs

- [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md): setup, daily loop, and the Hermes API facts this code relies on.
- [evals/README.md](evals/README.md): how to run the evals and compare quants, plus the quant research result.
- `docs/ARCHITECTURE.md`, `ROADMAP.md`, `API_CONTRACTS.md`, `DATABASE.md`, `SECURITY.md`: still placeholders.

## License

See [LICENSE](LICENSE).
