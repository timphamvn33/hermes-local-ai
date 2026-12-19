# ARCHITECTURE

Placeholder — describe the system layers, runtime boundaries, and data flow.

- apps/desktop: Tauri host + web frontend.
  - src/app, components, features, hooks, services, stores, types, routes
  - src-tauri: Rust shell (main.rs, commands/, process/, security/, tray/, capabilities/)
- apps/backend: Python backend (app/api, core, schemas, services, runtime,
  database, harness, knowledge, integrations, skills; tests/)
- packages: shared-types, api-contracts, ui-components
- resources: models, inference, runtime
- data: runtime data (database, chroma, documents, logs, cache)
- skills, mcp-servers, infrastructure: extensions, custom tools, packaging

To fill in: real component responsibilities, data flow, and runtime boundaries.
