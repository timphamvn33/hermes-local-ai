"""Telemetry from a fake llama-server router and fake nvidia-smi."""
import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.harness.hermes_client import HermesClient
from app.main import create_app
from app.services.telemetry import Telemetry

M = "Inkling"


class FakeRouter:
    def __init__(self):
        self.loaded = True
        self.slots = [{"id": 0, "n_ctx": 65536, "is_processing": False, "id_task": 0, "n_prompt_tokens": 0,
                       "next_token": [{"n_decoded": 0}]}]
        self.tokens, self.seconds = 100.0, 2.0
        self.calls = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.calls.append((req.url.path, dict(req.url.params)))
        assert req.headers["authorization"] == "Bearer key"
        if req.url.path == "/models":
            status = {"value": "loaded" if self.loaded else "unloaded", "args": ["--ctx-size", "65536"]}
            return httpx.Response(200, json={"data": [{"id": M, "status": status}]})
        assert req.url.params["model"] == M, "per-model endpoints only while loaded"
        if req.url.path == "/slots":
            return httpx.Response(200, json=self.slots)
        if req.url.path == "/metrics":
            return httpx.Response(200, text=(f"# HELP x\nllamacpp:tokens_predicted_total {self.tokens}\n"
                                             f"llamacpp:tokens_predicted_seconds_total {self.seconds}\n"
                                             "llamacpp:prompt_tokens_seconds 1000.5\n"))
        return httpx.Response(404)


def make(router, gpu=None):
    return Telemetry("http://router/v1", lambda: "key", transport=httpx.MockTransport(router), gpu_interval_s=0,
                     gpu=gpu or (lambda: {"name": "RTX", "used_mb": 14900, "total_mb": 16380, "util": 3}))


async def test_speed_from_metric_deltas():
    r = FakeRouter()
    t = make(r)
    await t.sample(now=1)  # baseline: history before we started watching is not a sample
    assert t.snapshot()["speed"]["samples"] == 0
    r.tokens, r.seconds = 100 + 450, 2 + 10  # 45 t/s request
    await t.sample(now=2)
    r.tokens, r.seconds = 550 + 300, 12 + 5  # 60 t/s request
    await t.sample(now=3)
    r.tokens, r.seconds = 850 + 5, 17 + 1  # tiny completion: ignored
    await t.sample(now=4)
    s = t.snapshot()["speed"]
    assert (s["min"], s["max"], s["last"], s["samples"]) == (45.0, 60.0, 60.0, 2)
    assert s["avg"] == round(750 / 15, 1) and s["prompt"] == 1000.5
    r.tokens, r.seconds = 40, 1  # model reloaded: counters restart, first delta counts from zero
    await t.sample(now=5)
    assert t.snapshot()["speed"]["last"] == 40.0
    await t.stop()


async def test_context_live_speed_and_peak_since():
    r = FakeRouter()
    t = make(r)
    r.slots[0].update(is_processing=True, id_task=7, n_prompt_tokens=12000, next_token=[{"n_decoded": 0}])
    await t.sample(now=10)
    assert t.snapshot()["speed"]["phase"] == "prompt"
    r.slots[0]["next_token"] = [{"n_decoded": 4}]
    await t.sample(now=11)
    assert t.snapshot()["speed"]["live"] is None  # window spanned prompt reading: no rate yet
    r.slots[0]["next_token"] = [{"n_decoded": 50}]
    await t.sample(now=11.5)
    r.slots[0]["next_token"] = [{"n_decoded": 95}]
    await t.sample(now=12.5)
    snap = t.snapshot(since=11)
    assert snap["speed"]["phase"] == "generating" and snap["speed"]["current"] == 45.0
    assert snap["context"] == {"n_ctx": 65536, "used": 12095, "updated_at": 12.5, "peak": 12095}
    assert t.snapshot(since=99)["context"]["peak"] is None
    await t.stop()


async def test_unloaded_model_is_never_loaded_by_polling():
    r = FakeRouter()
    r.loaded = False
    t = make(r)
    await t.sample(now=1)
    assert {p for p, _ in r.calls} == {"/models"}
    snap = t.snapshot()
    assert snap["model"]["loaded"] is False and snap["context"]["n_ctx"] == 65536
    await t.stop()


@pytest.mark.parametrize("used,level", [(8000, "ok"), (14900, "high"), (16100, "critical")])
async def test_vram_levels(used, level):
    t = make(FakeRouter(), gpu=lambda: {"name": "RTX", "used_mb": used, "total_mb": 16380, "util": 1})
    await t.sample(now=1)
    g = t.snapshot()["gpu"]
    assert g["level"] == level and g["peak_mb"] == used
    await t.stop()


async def test_no_gpu():
    t = make(FakeRouter(), gpu=lambda: None)
    await t.sample(now=1)
    assert t.snapshot()["gpu"] == {"available": False}
    await t.stop()


def test_telemetry_endpoint_adds_compression(tmp_path):
    (tmp_path / "config.yaml").write_text("compression:\n  enabled: false\n  threshold: 0.8\n", encoding="utf-8")
    client = HermesClient("http://h", lambda: "k",
                          transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"status": "ok"})))
    tel = make(FakeRouter())
    tel.n_ctx = 65536
    app = create_app(Settings(hermes_home=tmp_path, allowed_hosts=("testserver",)), client, telemetry=tel,
                     bootstrap=False)
    with TestClient(app) as c:
        comp = c.get("/api/telemetry").json()["context"]["compression"]
        assert comp == {"enabled": False, "threshold": 0.8, "at_tokens": 52428}
        assert c.post("/api/compression", json={"threshold": 0.99}).status_code == 422
        assert c.post("/api/telemetry/reset").json() == {"reset": True}
