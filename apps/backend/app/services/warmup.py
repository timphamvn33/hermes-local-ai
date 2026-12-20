"""Warm-up: load the model and prime llama.cpp's prompt cache before the user types.

One tiny run through Hermes makes the router load the model and process the
~7.7k-token system prompt + tool schemas. llama.cpp then reuses that cached
prefix for the user's first real message (measured: ~15 s cold -> ~2 s warm).
The run's input_tokens is also the current prompt overhead, shown in the UI.
Re-triggered (debounced) after skills/tools change, since that changes the prompt.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time

from app.harness.hermes_client import HermesClient, HermesError, HermesUnavailable

log = logging.getLogger(__name__)
PROMPT = "Reply with only: ok"
TERMINAL = ("run.completed", "run.failed", "run.cancelled", "run.interrupted")


class Warmup:
    def __init__(self, client: HermesClient, debounce_s: float = 1.5, wait_gateway_s: float = 180,
                 run_timeout_s: float = 240):
        self.client = client
        self.debounce_s = debounce_s
        self.wait_gateway_s = wait_gateway_s
        self.run_timeout_s = run_timeout_s
        self.state = "idle"  # idle | waiting | warming | ready | failed
        self.prompt_tokens: int | None = None
        self.seconds: float | None = None
        self.error: str | None = None
        self.updated_at: float | None = None
        self._dirty = False
        self._not_before = 0.0  # monotonic time before which the next pass must not start
        self._task: asyncio.Task | None = None

    def snapshot(self) -> dict:
        return {"state": self.state, "prompt_tokens": self.prompt_tokens, "seconds": self.seconds,
                "error": self.error, "updated_at": self.updated_at}

    def trigger(self, delay: float | None = None) -> None:
        """Request a warm-up in >= delay seconds; calls during a pending/running one coalesce
        into one more pass that honors the longest requested delay."""
        self._dirty = True
        self._not_before = max(self._not_before, time.monotonic() + (self.debounce_s if delay is None else delay))
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass

    async def _loop(self) -> None:
        while self._dirty:
            while (wait := self._not_before - time.monotonic()) > 0:
                await asyncio.sleep(wait)
            self._dirty = False
            await self._once()

    async def wait_gateway(self) -> None:
        self.state = "waiting"
        deadline = time.monotonic() + self.wait_gateway_s
        while True:
            try:
                await self.client.health()
                return
            except (HermesUnavailable, HermesError):
                if time.monotonic() > deadline:
                    raise
                await asyncio.sleep(2)

    async def _once(self) -> None:
        t0 = time.monotonic()
        try:
            await self.wait_gateway()
            self.state = "warming"
            run = await self.client.create_run(PROMPT)
            final = await asyncio.wait_for(self._follow(run["run_id"]), self.run_timeout_s)
            if final.get("event") != "run.completed":
                raise RuntimeError(f"warm-up {final.get('event')}: {final.get('error')}")
            self.prompt_tokens = (final.get("usage") or {}).get("input_tokens")
            self.state, self.error = "ready", None
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - surfaced in the UI, never crashes the app
            log.warning("warm-up failed: %s", exc)
            self.state, self.error = "failed", str(exc)[:300]
        finally:
            self.seconds = round(time.monotonic() - t0, 1)
            self.updated_at = time.time()

    async def _follow(self, run_id: str) -> dict:
        resp = await self.client.open_events(run_id)
        try:
            async for line in resp.aiter_lines():
                if line.startswith("data:"):
                    ev = json.loads(line[5:])
                    if ev.get("event") in TERMINAL:
                        return ev
        finally:
            await resp.aclose()
        return {"event": "run.unknown", "error": "event stream ended early"}
