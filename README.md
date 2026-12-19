# hermes-local-ai

Placeholder — scaffolded 2026-12-18. Project purpose and setup instructions
to come (see docs/ARCHITECTURE.md and docs/DEVELOPMENT.md).

## Structure

- apps/desktop — Tauri + web frontend (React/TS under src/, Rust under src-tauri/)
- apps/backend — Python backend (FastAPI-style app under app/)
- packages — shared-types, api-contracts, ui-components
- resources — models, inference, runtime
- data — database, chroma, documents, logs, cache (runtime-local data; not versioned)
- skills — software-engineering, research, productivity
- mcp-servers — custom-tools
- infrastructure — packaging, migrations, scripts
- docs — architecture and design docs

## Status

Scaffold only. Nothing is implemented yet.
