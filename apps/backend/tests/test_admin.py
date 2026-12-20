"""HermesAdmin against a fake CLI + fake Hermes API (no real Hermes touched)."""
import json

import pytest
import yaml

from app.harness.hermes_admin import AdminError, HermesAdmin, parse_skill_md

SKILL = "---\nname: my-notes\ndescription: Summarize my notes.\n---\n\n# My notes\nDo things.\n"


class FakeClient:
    """Like Hermes v1.0.7: /v1/skills omits skills listed in skills.disabled."""

    def __init__(self, skills, home):
        self._skills, self._home = skills, home

    async def get_json(self, path):
        if path == "/v1/skills":
            cfg = yaml.safe_load((self._home / "config.yaml").read_text()) or {}
            off = set((cfg.get("skills") or {}).get("disabled") or [])
            return {"data": [{"name": n, "description": "", "category": None} for n in self._skills if n not in off]}
        return {"data": [{"name": "web", "enabled": False}, {"name": "file", "enabled": True}]}


@pytest.fixture
def admin(tmp_path, monkeypatch):
    home, repo = tmp_path / "hermes", tmp_path / "repo"
    home.mkdir()
    repo.mkdir()
    (home / "config.yaml").write_text("skills:\n  disabled: [p5js]\n", encoding="utf-8")
    skill_dir = home / "skills" / "creative" / "p5js"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text("---\nname: p5js\ndescription: p5.js sketches.\n---\n", encoding="utf-8")
    a = HermesAdmin(home, repo, FakeClient(["p5js", "hermes-agent", "arxiv"], home))
    calls = []

    async def fake_cli(*args, stdin=None, timeout=90):
        calls.append(list(args))
        if args[:2] == ("config", "set"):  # emulate Hermes writing config.yaml
            cfg = yaml.safe_load((home / "config.yaml").read_text()) or {}
            node = cfg
            *parents, leaf = args[3].split(".")
            for p in parents:
                node = node.setdefault(p, {})
            node[leaf] = json.loads(args[4])
            (home / "config.yaml").write_text(yaml.safe_dump(cfg), encoding="utf-8")
        if args[:2] == ("config", "unset"):
            cfg = yaml.safe_load((home / "config.yaml").read_text()) or {}
            cfg.get("skills", {}).pop(args[2].split(".")[-1], None)
            (home / "config.yaml").write_text(yaml.safe_dump(cfg), encoding="utf-8")
        if args[:3] == ("mcp", "list", "--json"):
            return "[]"
        if args[:2] == ("mcp", "add"):
            return "✓ Saved"
        return "ok"

    monkeypatch.setattr(a, "cli", fake_cli)
    a.calls = calls
    return a


def test_parse_skill_md():
    assert parse_skill_md(SKILL) == ("my-notes", "Summarize my notes.")
    with pytest.raises(AdminError, match="frontmatter"):
        parse_skill_md("# no frontmatter")
    with pytest.raises(AdminError, match="name"):
        parse_skill_md("---\nname: Bad Name!\ndescription: x\n---\n")
    with pytest.raises(AdminError, match="description"):
        parse_skill_md("---\nname: ok\n---\n")


async def test_skill_listing_and_toggles(admin):
    skills = {s["name"]: s for s in await admin.skills()}
    assert skills["p5js"]["enabled"] is False and skills["arxiv"]["enabled"] is True
    # disabled skills are missing from the Hermes API but still listed, with info from SKILL.md
    assert skills["p5js"]["description"] == "p5.js sketches." and skills["p5js"]["category"] == "creative"
    assert skills["hermes-agent"]["essential"] is True

    await admin.set_skills(["arxiv"], False)
    assert admin.disabled_skills() == {"p5js", "arxiv"}
    await admin.set_skills(["p5js", "arxiv"], True)
    assert admin.disabled_skills() == set()
    assert admin.calls[-1] == ["config", "unset", "skills.disabled"]


async def test_essential_and_unknown_skills_refused(admin):
    with pytest.raises(AdminError, match="essential"):
        await admin.set_skills(["hermes-agent"], False)
    with pytest.raises(AdminError, match="Unknown"):
        await admin.set_skills(["nope"], False)


async def test_upload_and_delete_skill(admin):
    res = await admin.add_skill(SKILL)
    assert res["name"] == "my-notes"
    assert (admin.uploaded_skills / "my-notes" / "SKILL.md").read_text() == SKILL
    # repo skills/ registered as a Hermes external dir
    assert yaml.safe_load((admin.home / "config.yaml").read_text())["skills"]["external_dirs"]
    await admin.delete_skill("my-notes")
    assert not (admin.uploaded_skills / "my-notes").exists()
    with pytest.raises(AdminError, match="Only skills uploaded"):
        await admin.delete_skill("p5js")


async def test_upload_skill_cannot_shadow_builtin(admin):
    with pytest.raises(AdminError, match="built-in"):
        await admin.add_skill(SKILL.replace("my-notes", "arxiv"))


async def test_upload_tool_registers_mcp_server(admin):
    res = await admin.add_tool("My Tool.py", "print('hi')\n")
    assert res == {"name": "my_tool"}
    assert (admin.user_tools / "my_tool.py").exists()
    add = next(c for c in admin.calls if c[:2] == ["mcp", "add"])
    assert add[2] == "my_tool" and add[-1].endswith("mcp-servers/user/my_tool.py")
    with pytest.raises(AdminError, match=".py"):
        await admin.add_tool("notes.txt", "x")
