"""Accounts the agent may use through its browser (GitHub, Gmail, YouTube, Facebook).

No credentials pass through the app: the user logs in once, themselves, in a window of
the agent's own Chromium profile, and the agent's headless browser reuses that profile.
Setup (idempotent, through the `hermes` CLI):
  * browser.user_data_dir -> data/browser-profile (unless the user already set one)
  * hooks.pre_tool_call   -> infrastructure/hooks/browser_guard.py (blocks / asks per service)
  * the hook's first-use consent in Hermes's shell-hooks allowlist
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

from app.connectors.policy import HOOK_MATCHER, MODES, SERVICES, load_settings, service_settings
from app.harness.hermes_admin import AdminError, HermesAdmin

HOOK_NAME = "browser_guard.py"
_CHROME_EPOCH_OFFSET_S = 11644473600


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=UTC).isoformat().replace("+00:00", "Z")


class ConnectorManager:
    def __init__(self, admin: HermesAdmin, data_dir: Path):
        self.admin = admin
        self.path = data_dir / "connectors.json"
        self.default_profile = data_dir / "browser-profile"
        self.hook_script = admin.repo / "infrastructure" / "hooks" / HOOK_NAME
        self._lock = asyncio.Lock()

    # ---------- state ----------
    def state(self) -> dict:
        return load_settings(self.path)

    def _save(self, state: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    @property
    def hook_command(self) -> str:
        return f"{self.admin.python.as_posix()} {self.hook_script.as_posix()}"

    def _hook_entry(self) -> dict:
        return {"command": self.hook_command, "matcher": HOOK_MATCHER, "timeout": 15, "fail_closed": True}

    def profile_dir(self) -> Path:
        browser = self.admin.config().get("browser") or {}
        configured = str(browser.get("user_data_dir") or "") if isinstance(browser, dict) else ""
        return Path(configured) if configured else self.default_profile

    def executable(self) -> Path | None:
        """The Chromium the agent uses: browser.executable_path, else Hermes's packaged build."""
        browser = self.admin.config().get("browser") or {}
        exe = str(browser.get("executable_path") or "") if isinstance(browser, dict) else ""
        if exe and Path(exe).is_file():
            return Path(exe)
        found = sorted((self.admin.home / "tools").glob("chromium-*/chrome-win64/chrome.exe"))
        return found[-1] if found else None

    # ---------- Hermes setup ----------
    def setup_issues(self) -> list[str]:
        cfg = self.admin.config()
        issues = []
        browser = cfg.get("browser") if isinstance(cfg.get("browser"), dict) else {}
        if not browser.get("user_data_dir"):
            issues.append("The agent's browser has no persistent profile yet.")
        hooks = cfg.get("hooks") if isinstance(cfg.get("hooks"), dict) else {}
        if self._hook_entry() not in (hooks.get("pre_tool_call") or []):
            issues.append("The approval guard for browser actions is not registered.")
        if not self._allowlisted():
            issues.append("Hermes has not been told to trust the approval guard.")
        if self.executable() is None:
            issues.append("Hermes's Chromium was not found (run: hermes pm install chromium).")
        return issues

    async def ensure_setup(self) -> list[str]:
        done: list[str] = []
        async with self._lock:
            cfg = self.admin.config()
            browser = cfg.get("browser") if isinstance(cfg.get("browser"), dict) else {}
            if not browser.get("user_data_dir"):
                self.default_profile.mkdir(parents=True, exist_ok=True)
                async with self.admin._write:
                    await self.admin.cli("config", "set", "browser.user_data_dir", self.default_profile.resolve().as_posix())
                done.append("browser.user_data_dir")
            hooks = cfg.get("hooks") if isinstance(cfg.get("hooks"), dict) else {}
            pre = [h for h in (hooks.get("pre_tool_call") or []) if isinstance(h, dict)]
            ours = self._hook_entry()
            if ours not in pre:
                others = [h for h in pre if HOOK_NAME not in str(h.get("command", ""))]
                async with self.admin._write:
                    await self.admin.cli("config", "set", "--force", "hooks.pre_tool_call", json.dumps(others + [ours]))
                done.append("hooks.pre_tool_call")
            if not self._allowlisted():
                self._allowlist()
                done.append("hook consent")
            state = self.state()
            state["profile_dir"] = self.profile_dir().resolve().as_posix()
            state.setdefault("services", {})
            self._save(state)
        return done

    def _allowlist_path(self) -> Path:
        return self.admin.home / "shell-hooks-allowlist.json"

    def _allowlisted(self) -> bool:
        try:
            data = json.loads(self._allowlist_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        approvals = data.get("approvals") if isinstance(data, dict) else None
        return any(isinstance(e, dict) and e.get("event") == "pre_tool_call" and e.get("command") == self.hook_command
                   for e in approvals or [])

    def _allowlist(self) -> None:
        """Record first-use consent the way `hermes` does at its own prompt (same file, same entry shape)."""
        p = self._allowlist_path()
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        if not isinstance(data, dict) or not isinstance(data.get("approvals"), list):
            data = {"approvals": []}
        cmd = self.hook_command
        data["approvals"] = [e for e in data["approvals"]
                             if not (isinstance(e, dict) and e.get("event") == "pre_tool_call" and e.get("command") == cmd)]
        mtime = self.hook_script.stat().st_mtime if self.hook_script.exists() else None
        data["approvals"].append({"event": "pre_tool_call", "command": cmd, "approved_at": _iso(time.time()),
                                  "script_mtime_at_approval": _iso(mtime) if mtime else None})
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(tmp, p)

    # ---------- browser profile ----------
    def profile_in_use(self) -> bool:
        """Chromium holds <profile>/lockfile open while any window of that profile runs (Windows)."""
        lock = self.profile_dir() / "lockfile"
        if not lock.exists():
            return False
        try:
            fd = os.open(lock, os.O_RDWR)
        except PermissionError:
            return True
        except OSError:
            return False
        os.close(fd)
        return False

    def detect_logins(self) -> dict[str, bool] | None:
        """Login cookies present per service, or None while the browser has the cookie DB locked."""
        db = self.profile_dir() / "Default" / "Network" / "Cookies"
        if not db.exists():
            return {sid: False for sid in SERVICES}
        with tempfile.TemporaryDirectory() as tmp:
            try:
                copy = Path(shutil.copy2(db, Path(tmp) / "Cookies"))
                for suffix in ("-journal", "-wal"):
                    if (side := db.with_name("Cookies" + suffix)).exists():
                        shutil.copy2(side, Path(tmp) / ("Cookies" + suffix))
            except OSError:
                return None
            now_chrome = int((time.time() + _CHROME_EPOCH_OFFSET_S) * 1_000_000)
            con = sqlite3.connect(copy)
            try:
                rows = con.execute("SELECT host_key, name, expires_utc, has_expires FROM cookies").fetchall()
            except sqlite3.Error:
                return None
            finally:
                con.close()
        live = {(h, n) for h, n, exp, has_exp in rows if not has_exp or exp > now_chrome}
        return {sid: any(c in live for c in svc["cookies"]) for sid, svc in SERVICES.items()}

    def open_login(self, sid: str) -> None:
        if sid not in SERVICES:
            raise AdminError(f"Unknown service {sid}")
        if self.profile_in_use():
            raise AdminError("The agent's browser is open (the agent is using it, or a login window is still open). "
                             "Close the login window, or wait about 2 minutes after the agent's last browser step.")
        exe = self.executable()
        if exe is None:
            raise AdminError("Hermes's Chromium was not found (run: hermes pm install chromium).")
        profile = self.profile_dir()
        profile.mkdir(parents=True, exist_ok=True)
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        subprocess.Popen([str(exe), f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check",
                          "--new-window", SERVICES[sid]["login_url"]],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=flags, close_fds=True)

    # ---------- API ----------
    def status(self) -> dict:
        state = self.state()
        in_use = self.profile_in_use()
        logins = None if in_use else self.detect_logins()
        known = state.setdefault("logins", {})
        if logins is not None and logins != known:
            state["logins"] = known = logins
            self._save(state)
        services = [{"id": sid, "label": svc["label"], "home_url": svc["home_url"],
                     **service_settings(state, sid),
                     "logged_in": known.get(sid), "login_checked": logins is not None}
                    for sid, svc in SERVICES.items()]
        issues = self.setup_issues()
        return {"ready": not issues, "issues": issues,
                "profile_dir": self.profile_dir().as_posix(), "browser_open": in_use, "services": services}

    async def update(self, sid: str, enabled: bool | None, mode: str | None) -> None:
        if sid not in SERVICES:
            raise AdminError(f"Unknown service {sid}")
        if mode is not None and mode not in MODES:
            raise AdminError(f"mode must be one of {', '.join(MODES)}")
        await self.ensure_setup()
        async with self._lock:
            state = self.state()
            svc = state.setdefault("services", {}).setdefault(sid, {})
            if enabled is not None:
                svc["enabled"] = enabled
            if mode is not None:
                svc["mode"] = mode
            self._save(state)
