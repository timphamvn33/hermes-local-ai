"""Backend settings and Hermes discovery (no secrets are ever stored in the repo)."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path


def default_hermes_home() -> Path:
    return Path(os.environ.get("HERMES_HOME") or os.path.expandvars(r"%LOCALAPPDATA%\hermes"))


@dataclass(frozen=True)
class Settings:
    hermes_url: str = os.environ.get("HERMES_API_URL", "http://127.0.0.1:8642")
    hermes_home: Path = field(default_factory=default_hermes_home)
    repo_root: Path = field(default_factory=lambda: Path(__file__).resolve().parents[4])
    host: str = "127.0.0.1"
    port: int = int(os.environ.get("HARNESS_PORT", "8765"))
    # Requests may only come from the local UI (Vite dev server or the Tauri webview).
    allowed_hosts: tuple[str, ...] = ("127.0.0.1", "localhost")
    allowed_origins: tuple[str, ...] = (
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "tauri://localhost",
        "http://tauri.localhost",
    )


_ENV_LINE = re.compile(r"^\s*API_SERVER_KEY\s*=\s*['\"]?([^'\"\r\n]*)['\"]?\s*$", re.M)
_BASE_URL = re.compile(r"^\s*base_url:\s*['\"]?([^'\"\s#]+)", re.M)


def load_api_key(settings: Settings) -> str | None:
    """Hermes API server key: env var override, else Hermes's own .env file."""
    if key := os.environ.get("HERMES_API_SERVER_KEY"):
        return key
    try:
        text = (settings.hermes_home / ".env").read_text(encoding="utf-8")
    except OSError:
        return None
    m = _ENV_LINE.search(text)
    return m.group(1) or None if m else None


def model_server_url(settings: Settings) -> str | None:
    """The llama.cpp endpoint Hermes is configured to use (first base_url in config.yaml)."""
    try:
        text = (settings.hermes_home / "config.yaml").read_text(encoding="utf-8")
    except OSError:
        return None
    m = _BASE_URL.search(text)
    return m.group(1) if m else None
