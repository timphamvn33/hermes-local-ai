---
name: hermes-agent-eval
description: Use to verify that a harness change actually works end-to-end with the real local Hermes agent — smoke test, behavior check, regression check after changing harness code, skills or MCP tools.
---

# Verify harness changes against the real agent

Unit tests alone are not proof here: the agent is a small local model and behavior drifts. Run this after any change to harness, skills or tools.

1. `hermes_status` — Hermes up, llama.cpp endpoint `UP`. If DOWN, stop and tell the user (don't start/stop their model server).
2. **Smoke**: `hermes_ask` prompt `"Reply with exactly: PONG"`, `clean: true`. Expect `PONG`.
3. **Feature check**: ask a prompt that must exercise the changed piece (tool call, skill, backend route). Pass `toolsets`/`skills` explicitly so the test is scoped. Assert on concrete output, not vibes.
4. **Negative check**: one prompt that should NOT trigger the feature (guards against over-triggering).
5. On failure: `hermes_logs log=errors since=10m`, then `log=agent level=WARNING`. Quote the actual error to the user.
6. Report as a short table: check · prompt · expected · actual · pass/fail. Say plainly what was not tested.

Notes: local inference is slow (set `timeout` up to 300 for tool chains); run checks sequentially; for flaky output re-run once before calling it a regression.
