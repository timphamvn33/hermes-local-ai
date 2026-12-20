"""Manage Hermes skills, toolsets and MCP servers for the app.

Reads come from the Hermes API (/v1/skills, /v1/toolsets) and config.yaml.
Writes go ONLY through the official `hermes` CLI, so Hermes keeps owning its config.
Verified on v1.0.7: toolset/skill/MCP changes apply to the running gateway's next
run without a restart.
"""
from __future__ import annotations

import asyncio
import json
import re
import subprocess
from pathlib import Path

import yaml

from app.harness.hermes_client import HermesClient

PLATFORM = "api_server"
ESSENTIAL_SKILLS = {"hermes-agent"}  # Hermes refuses to disable these
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


class AdminError(RuntimeError):
    pass


def parse_skill_md(text: str) -> tuple[str, str]:
    """(name, description) from SKILL.md YAML frontmatter, validated."""
    m = re.match(r"^\ufeff?---\s*\n(.*?)\n---\s*(\n|$)", text, re.S)
    if not m:
        raise AdminError("SKILL.md must start with YAML frontmatter (--- name: … description: … ---)")
    try:
        meta = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError as exc:
        raise AdminError(f"Invalid frontmatter: {exc}") from exc
    name, desc = str(meta.get("name") or "").strip(), str(meta.get("description") or "").strip()
    if not NAME_RE.match(name):
        raise AdminError("Frontmatter 'name' must be lowercase letters, digits, - or _ (max 64)")
    if not desc:
        raise AdminError("Frontmatter 'description' is required")
    return name, desc


class HermesAdmin:
    def __init__(self, hermes_home: Path, repo_root: Path, client: HermesClient):
        self.home = hermes_home
        self.exe = hermes_home / "bin" / "hermes.exe"
        self.repo = repo_root
        self.client = client
        self.skills_dir = repo_root / "skills"
        self.uploaded_skills = self.skills_dir / "uploaded"
        self.user_tools = repo_root / "mcp-servers" / "user"
        self.python = repo_root / ".venv" / "Scripts" / "python.exe"
        self._write = asyncio.Lock()
        self._cfg_cache: tuple[tuple[int, int], dict] | None = None

    # ---------- plumbing ----------
    def _run_sync(self, args: list[str], stdin: str | None, timeout: int) -> str:
        try:
            p = subprocess.run([str(self.exe), *args], input=stdin, capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=timeout,
                               stdin=None if stdin is not None else subprocess.DEVNULL)
        except FileNotFoundError as exc:
            raise AdminError(f"hermes CLI not found at {self.exe}") from exc
        except subprocess.TimeoutExpired as exc:
            raise AdminError(f"hermes {' '.join(args[:2])} timed out") from exc
        out = ANSI.sub("", (p.stdout or "") + (p.stderr or "")).strip()
        if p.returncode:
            raise AdminError(out[-600:] or f"hermes exited {p.returncode}")
        return out

    async def cli(self, *args: str, stdin: str | None = None, timeout: int = 90) -> str:
        return await asyncio.to_thread(self._run_sync, list(args), stdin, timeout)

    def config(self) -> dict:
        """Parsed config.yaml, cached until the file changes (the UI polls telemetry every second)."""
        path = self.home / "config.yaml"
        try:
            stamp = (path.stat().st_mtime_ns, path.stat().st_size)
            if self._cfg_cache and self._cfg_cache[0] == stamp:
                return self._cfg_cache[1]
            cfg = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError):
            return {}
        cfg = cfg if isinstance(cfg, dict) else {}
        self._cfg_cache = (stamp, cfg)
        return cfg

    def _skills_cfg(self) -> dict:
        s = self.config().get("skills")
        return s if isinstance(s, dict) else {}

    def disabled_skills(self) -> set[str]:
        v = self._skills_cfg().get("disabled")
        return {str(x) for x in v} if isinstance(v, list) else set()

    # ---------- setup ----------
    async def ensure_setup(self) -> list[str]:
        """Idempotent: repo skills/ is a Hermes skills dir; the knowledge MCP server is registered."""
        done = []
        self.uploaded_skills.mkdir(parents=True, exist_ok=True)
        self.user_tools.mkdir(parents=True, exist_ok=True)
        want = self.skills_dir.resolve().as_posix()
        dirs = self._skills_cfg().get("external_dirs")
        dirs = [str(d) for d in dirs] if isinstance(dirs, list) else []
        if want not in {Path(d).as_posix() for d in dirs}:
            async with self._write:
                await self.cli("config", "set", "--force", "skills.external_dirs", json.dumps(dirs + [want]))
            done.append("skills.external_dirs")
        if not any(s["name"] == "knowledge" for s in await self.mcp_servers()):
            await self._mcp_add("knowledge", self.repo / "mcp-servers" / "knowledge" / "knowledge_mcp.py")
            done.append("mcp:knowledge")
        return done

    # ---------- context compression (auto-compact) ----------
    def compression(self) -> dict:
        """Hermes's automatic context compression: on/off and the fill fraction that triggers it."""
        c = self.config().get("compression")
        c = c if isinstance(c, dict) else {}
        try:
            threshold = float(c.get("threshold", 0.5))
        except (TypeError, ValueError):
            threshold = 0.5
        return {"enabled": bool(c.get("enabled", True)), "threshold": threshold}

    async def set_compression(self, enabled: bool | None, threshold: float | None) -> dict:
        async with self._write:
            if enabled is not None:
                await self.cli("config", "set", "compression.enabled", "true" if enabled else "false")
            if threshold is not None:
                await self.cli("config", "set", "compression.threshold", f"{threshold:.2f}")
        return self.compression()

    # ---------- toolsets ----------
    async def toolsets(self) -> list[dict]:
        data = (await self.client.get_json("/v1/toolsets")).get("data", [])
        return [{"name": t["name"], "label": t.get("label") or t["name"], "description": t.get("description", ""),
                 "enabled": bool(t.get("enabled")), "configured": bool(t.get("configured", True)),
                 "tools": t.get("tools", [])} for t in data]

    async def set_toolset(self, name: str, enabled: bool) -> None:
        if name not in {t["name"] for t in await self.toolsets()}:
            raise AdminError(f"Unknown toolset {name}")
        async with self._write:
            await self.cli("tools", "enable" if enabled else "disable", "--platform", PLATFORM, name)

    # ---------- skills ----------
    def _uploaded_names(self) -> set[str]:
        if not self.uploaded_skills.is_dir():
            return set()
        return {p.parent.name for p in self.uploaded_skills.glob("*/SKILL.md")}

    def _skill_info_from_disk(self, name: str) -> dict:
        """Hermes omits disabled skills from /v1/skills; recover their description from SKILL.md."""
        for root in (self.home / "skills", self.skills_dir):
            for path in root.glob(f"**/{name}/SKILL.md") if root.is_dir() else []:
                try:
                    _, desc = parse_skill_md(path.read_text(encoding="utf-8"))
                except (OSError, AdminError):
                    desc = ""
                cat = path.parent.parent.name
                return {"description": desc, "category": None if cat in ("skills", name) else cat}
        return {"description": "", "category": None}

    async def skills(self) -> list[dict]:
        data = (await self.client.get_json("/v1/skills")).get("data", [])
        disabled, uploaded = self.disabled_skills(), self._uploaded_names()
        listed = {s["name"] for s in data}
        data = data + [{"name": n, **self._skill_info_from_disk(n)} for n in sorted(disabled - listed)]
        return [{"name": s["name"], "description": s.get("description") or "", "category": s.get("category"),
                 "enabled": s["name"] not in disabled, "essential": s["name"] in ESSENTIAL_SKILLS,
                 "source": "uploaded" if s["name"] in uploaded else "hermes"} for s in data]

    async def _update_disabled(self, names: set[str], enabled: bool) -> None:
        """One config write for any number of skills (global `skills.disabled` list)."""
        async with self._write:
            disabled = self.disabled_skills()
            new = disabled - names if enabled else disabled | names
            if new == disabled:
                return
            if new:
                await self.cli("config", "set", "--force", "skills.disabled", json.dumps(sorted(new)))
            else:
                await self.cli("config", "unset", "skills.disabled")

    async def set_skills(self, names: list[str], enabled: bool) -> None:
        known = {s["name"] for s in await self.skills()}
        unknown = [n for n in names if n not in known]
        if unknown:
            raise AdminError(f"Unknown skill(s): {', '.join(unknown[:5])}")
        if not enabled and (blocked := ESSENTIAL_SKILLS & set(names)):
            raise AdminError(f"{', '.join(blocked)} is essential and cannot be disabled")
        await self._update_disabled(set(names), enabled)

    async def add_skill(self, text: str) -> dict:
        name, desc = parse_skill_md(text)
        existing = {s["name"]: s for s in await self.skills()}
        if name in existing and existing[name]["source"] != "uploaded":
            raise AdminError(f"A built-in skill named '{name}' already exists; rename yours")
        await self.ensure_setup()
        target = self.uploaded_skills / name / "SKILL.md"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text.replace("\r\n", "\n"), encoding="utf-8")
        return {"name": name, "description": desc, "replaced": name in existing}

    async def delete_skill(self, name: str) -> None:
        if not NAME_RE.match(name) or name not in self._uploaded_names():
            raise AdminError("Only skills uploaded through the app can be deleted")
        folder = self.uploaded_skills / name
        for p in sorted(folder.rglob("*"), reverse=True):
            p.unlink() if p.is_file() else p.rmdir()
        folder.rmdir()
        await self._update_disabled({name}, True)  # drop it from the disabled list, if there

    # ---------- MCP servers (custom tools) ----------
    async def mcp_servers(self) -> list[dict]:
        out = await self.cli("mcp", "list", "--json")
        try:
            items = json.loads(out[out.index("["):])
        except ValueError:
            items = []
        user = {p.stem for p in self.user_tools.glob("*.py")} if self.user_tools.is_dir() else set()
        return [{"name": s["name"], "transport": s.get("transport"), "enabled": bool(s.get("enabled", True)),
                 "source": "uploaded" if s["name"] in user else ("app" if s["name"] == "knowledge" else "hermes")}
                for s in items]

    async def set_mcp(self, name: str, enabled: bool) -> None:
        if name not in {s["name"] for s in await self.mcp_servers()}:
            raise AdminError(f"Unknown MCP server {name}")
        async with self._write:
            await self.cli("mcp", "enable" if enabled else "disable", name)

    async def _mcp_add(self, name: str, script: Path) -> None:
        async with self._write:
            out = await self.cli("mcp", "add", name, "--command", self.python.as_posix(),
                                 "--args", script.resolve().as_posix(), stdin="Y\n", timeout=120)
        if "Saved" not in out:
            raise AdminError(f"Hermes could not start the tool server:\n{out[-800:]}")

    async def add_tool(self, filename: str, code: str) -> dict:
        name = re.sub(r"[^a-z0-9_-]", "_", Path(filename).stem.lower())[:64].strip("_-")
        if not filename.lower().endswith(".py") or not NAME_RE.match(name or ""):
            raise AdminError("Upload a single .py file implementing a stdio MCP server")
        if name == "knowledge" or any(s["name"] == name and s["source"] != "uploaded" for s in await self.mcp_servers()):
            raise AdminError(f"An MCP server named '{name}' already exists; rename the file")
        self.user_tools.mkdir(parents=True, exist_ok=True)
        path = self.user_tools / f"{name}.py"
        path.write_text(code.replace("\r\n", "\n"), encoding="utf-8")
        try:
            if any(s["name"] == name for s in await self.mcp_servers()):
                async with self._write:
                    await self.cli("mcp", "remove", name, stdin="y\n")
            await self._mcp_add(name, path)
        except AdminError:
            path.unlink(missing_ok=True)
            raise
        return {"name": name}

    async def delete_tool(self, name: str) -> None:
        if not NAME_RE.match(name) or not (self.user_tools / f"{name}.py").exists():
            raise AdminError("Only tools uploaded through the app can be deleted")
        async with self._write:
            await self.cli("mcp", "remove", name, stdin="y\n")
        (self.user_tools / f"{name}.py").unlink(missing_ok=True)
