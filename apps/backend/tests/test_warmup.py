import asyncio

import httpx

from app.harness.hermes_client import HermesClient
from app.services.warmup import PROMPT, Warmup

RUN = "run_" + "c" * 32


def client_for(final_event: str, seen: list):
    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        if req.url.path == "/v1/health":
            return httpx.Response(200, json={"status": "ok"})
        if req.url.path == "/v1/runs":
            return httpx.Response(202, json={"run_id": RUN})
        body = (f'data: {{"event": "message.delta", "delta": "ok"}}\n\n'
                f'data: {{"event": "{final_event}", "usage": {{"input_tokens": 7682}}, "error": "boom"}}\n\n').encode()

        async def chunks():
            yield body
        return httpx.Response(200, content=chunks())
    return HermesClient("http://h", lambda: "k", transport=httpx.MockTransport(handler))


async def _settle(w: Warmup):
    for _ in range(100):
        if w._task and w._task.done():
            return
        await asyncio.sleep(0.01)


async def test_warmup_ready_reports_prompt_tokens():
    seen = []
    w = Warmup(client_for("run.completed", seen), debounce_s=0)
    w.trigger(delay=0)
    await _settle(w)
    assert w.snapshot()["state"] == "ready"
    assert w.prompt_tokens == 7682
    assert PROMPT in seen[1].content.decode()


async def test_warmup_failure_is_reported_not_raised():
    w = Warmup(client_for("run.failed", []), debounce_s=0)
    w.trigger(delay=0)
    await _settle(w)
    assert w.state == "failed" and "run.failed" in w.error


async def test_triggers_coalesce():
    seen = []
    w = Warmup(client_for("run.completed", seen), debounce_s=0.05)
    for _ in range(5):
        w.trigger()
    await _settle(w)
    assert sum(1 for r in seen if r.url.path == "/v1/runs") == 1


async def test_longer_delay_wins_when_coalescing():
    import time
    seen = []
    w = Warmup(client_for("run.completed", seen), debounce_s=0.01)
    t0 = time.monotonic()
    w.trigger()            # short debounce
    w.trigger(delay=0.3)   # e.g. an MCP change: must wait for Hermes to reconcile
    await _settle_long(w)
    assert time.monotonic() - t0 >= 0.3
    assert sum(1 for r in seen if r.url.path == "/v1/runs") == 1


async def _settle_long(w: Warmup):
    for _ in range(300):
        if w._task and w._task.done():
            return
        await asyncio.sleep(0.01)
