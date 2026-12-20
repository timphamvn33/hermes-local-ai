"""Knowledge + warm-up endpoints through the real FastAPI app (fake Hermes, fake embedder)."""
import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.harness.hermes_client import HermesClient
from app.knowledge.store import KnowledgeStore
from app.main import create_app
from conftest import FakeEmbedder


@pytest.fixture
def tc(tmp_path):
    client = HermesClient("http://h", lambda: "k",
                          transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"status": "ok"})))
    app = create_app(Settings(hermes_home=tmp_path, allowed_hosts=("testserver",)), client,
                     knowledge=KnowledgeStore(tmp_path / "kb.sqlite", FakeEmbedder()), bootstrap=False)
    with TestClient(app) as c:
        yield c


def test_knowledge_upload_search_delete(tc):
    r = tc.post("/api/knowledge/upload", files=[
        ("files", ("policy.md", b"Employees get 23 vacation days per year.", "text/markdown")),
        ("files", ("bad.exe", b"MZ", "application/octet-stream")),
    ])
    res = r.json()["results"]
    assert res[0]["ok"] and not res[1]["ok"] and "Unsupported" in res[1]["error"]

    listing = tc.get("/api/knowledge").json()
    assert listing["stats"]["documents"] == 1
    doc_id = listing["documents"][0]["id"]

    hits = tc.post("/api/knowledge/search", json={"query": "vacation days"}).json()["hits"]
    assert hits[0]["doc"] == "policy.md" and "23" in hits[0]["text"]

    assert tc.delete(f"/api/knowledge/{doc_id}").status_code == 200
    assert tc.delete(f"/api/knowledge/{doc_id}").status_code == 404


def test_warmup_state_in_health(tc):
    assert tc.get("/api/health").json()["warmup"]["state"] == "idle"
    assert tc.get("/api/warmup").json()["state"] == "idle"


def test_skill_upload_requires_markdown(tc):
    r = tc.post("/api/skills-upload", files={"file": ("tool.py", b"x", "text/plain")})
    assert r.status_code == 400
