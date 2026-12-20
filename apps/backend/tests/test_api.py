"""Backend API tests against a fake Hermes gateway (no real agent needed)."""
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, load_api_key
from app.harness.hermes_client import HermesClient
from app.knowledge.store import KnowledgeStore
from app.main import create_app
from conftest import FakeEmbedder

RUN_ID = "run_" + "a" * 32
SSE = (
    b": open\n\n"
    b'id: 0\ndata: {"event": "tool.started", "run_id": "' + RUN_ID.encode() + b'", "tool": "read_file", "seq": 0}\n\n'
    b'id: 1\ndata: {"event": "run.completed", "run_id": "' + RUN_ID.encode() + b'", "output": "hi", "seq": 1}\n\n'
)


def fake_hermes(seen: list):
    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        if req.headers.get("authorization") != "Bearer test-key":
            return httpx.Response(401, json={"error": "bad key"})
        if req.url.path == "/v1/health":
            return httpx.Response(200, json={"status": "ok", "version": "1.0.7"})
        if req.url.path == "/v1/runs" and req.method == "POST":
            return httpx.Response(202, json={"run_id": RUN_ID, "status": "started"})
        if req.url.path == f"/v1/runs/{RUN_ID}/events":
            async def chunks():  # stream in pieces, like the real gateway
                for i in range(0, len(SSE), 40):
                    yield SSE[i:i + 40]
            return httpx.Response(200, content=chunks(), headers={"content-type": "text/event-stream"})
        if req.url.path.endswith("/approval") or req.url.path.endswith("/stop"):
            return httpx.Response(200, json={"ok": True, "echo": json.loads(req.content or b"{}")})
        return httpx.Response(404, json={"error": "not found"})
    return handler


@pytest.fixture
def ctx(tmp_path):
    seen: list[httpx.Request] = []
    settings = Settings(hermes_home=tmp_path, allowed_hosts=("testserver", "127.0.0.1"))
    client = HermesClient("http://hermes", lambda: "test-key", transport=httpx.MockTransport(fake_hermes(seen)))
    with TestClient(create_app(settings, client, knowledge=KnowledgeStore(tmp_path / "kb.sqlite", FakeEmbedder()), bootstrap=False)) as tc:
        yield tc, seen


def test_health_reports_hermes(ctx):
    tc, _ = ctx
    body = tc.get("/api/health").json()
    assert body["hermes"]["ok"] and body["hermes"]["version"] == "1.0.7"
    assert body["model_server"]["running"] is False  # no config.yaml in tmp home


def test_first_run_starts_session_named_after_run(ctx):
    tc, seen = ctx
    r = tc.post("/api/runs", json={"input": "hello"})
    assert r.status_code == 200
    assert r.json()["session_id"] == RUN_ID
    assert json.loads(seen[-1].content) == {"input": "hello"}


def test_followup_run_passes_session(ctx):
    tc, seen = ctx
    sid = "run_" + "b" * 32
    r = tc.post("/api/runs", json={"input": "again", "session_id": sid})
    assert r.json()["session_id"] == sid
    assert json.loads(seen[-1].content)["session_id"] == sid


def test_events_stream_passthrough_and_resume_header(ctx):
    tc, seen = ctx
    with tc.stream("GET", f"/api/runs/{RUN_ID}/events", headers={"Last-Event-ID": "0"}) as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        body = b"".join(r.iter_raw())
    assert body == SSE
    assert seen[-1].headers["last-event-id"] == "0"


def test_approval_validates_choice(ctx):
    tc, _ = ctx
    assert tc.post(f"/api/runs/{RUN_ID}/approval", json={"choice": "yolo"}).status_code == 422
    r = tc.post(f"/api/runs/{RUN_ID}/approval",
                json={"choice": "once", "request_id": "x1", "execution_generation": 1})
    # Hermes's authority path refuses any extra keys, so forward exactly these three.
    assert r.json()["echo"] == {"choice": "once", "request_id": "x1", "execution_generation": 1}


def test_bad_run_id_rejected(ctx):
    tc, _ = ctx
    assert tc.post("/api/runs/../../v1/config/stop").status_code == 404
    assert tc.post("/api/runs/run_xyz/stop").status_code == 422


def test_foreign_origin_and_host_blocked(ctx):
    tc, _ = ctx
    assert tc.post("/api/runs", json={"input": "x"}, headers={"Origin": "https://evil.example"}).status_code == 403
    assert tc.get("/api/health", headers={"Host": "evil.example"}).status_code == 400
    assert tc.post("/api/runs", json={"input": "x"}, headers={"Origin": "http://localhost:5173"}).status_code == 200


def test_missing_key_is_503(tmp_path):
    settings = Settings(hermes_home=tmp_path, allowed_hosts=("testserver",))
    client = HermesClient("http://hermes", lambda: None, transport=httpx.MockTransport(fake_hermes([])))
    with TestClient(create_app(settings, client, knowledge=KnowledgeStore(tmp_path / "kb.sqlite", FakeEmbedder()), bootstrap=False)) as tc:
        assert tc.post("/api/runs", json={"input": "x"}).status_code == 503


def test_load_api_key_from_hermes_env(tmp_path, monkeypatch):
    monkeypatch.delenv("HERMES_API_SERVER_KEY", raising=False)
    (tmp_path / ".env").write_text("OTHER=1\nAPI_SERVER_KEY='abc123'\n", encoding="utf-8")
    assert load_api_key(Settings(hermes_home=tmp_path)) == "abc123"
    (tmp_path / ".env").write_text("OTHER=1\n", encoding="utf-8")
    assert load_api_key(Settings(hermes_home=tmp_path)) is None
