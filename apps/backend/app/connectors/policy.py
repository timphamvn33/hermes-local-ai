"""Which browser actions on the user's accounts need a human OK.

Stdlib only: this module also runs inside the Hermes `pre_tool_call` hook
(infrastructure/hooks/browser_guard.py) on every browser tool call, so it must
import fast and never touch the network beyond the local DevTools port.

The agent drives a Hermes-managed Chromium whose persistent profile the user
logged into (GitHub, Gmail, YouTube, Facebook). For a call that touches one of
those sites:
  * service turned off in the app      -> block
  * only navigates / reads the page     -> allow
  * clicks, types, sends, reads cookies -> ask (Hermes approval card) unless the
                                           service is set to "bypass"
"""
from __future__ import annotations

import json
import re
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

SERVICES: dict[str, dict] = {
    "github": {
        "label": "GitHub",
        "domains": ("github.com",),
        "login_url": "https://github.com/login",
        "home_url": "https://github.com/",
        "cookies": (("github.com", "user_session"), ("github.com", "dotcom_user")),
    },
    "gmail": {
        "label": "Gmail",
        "domains": ("mail.google.com", "accounts.google.com"),
        "login_url": "https://accounts.google.com/ServiceLogin?continue=https://mail.google.com/mail/",
        "home_url": "https://mail.google.com/mail/u/0/#inbox",
        "cookies": ((".google.com", "SID"), (".google.com", "__Secure-1PSID")),
    },
    "youtube": {
        "label": "YouTube",
        "domains": ("youtube.com", "youtu.be"),
        "login_url": "https://accounts.google.com/ServiceLogin?service=youtube&continue=https://www.youtube.com/",
        "home_url": "https://www.youtube.com/",
        "cookies": ((".youtube.com", "LOGIN_INFO"),),
    },
    "facebook": {
        "label": "Facebook",
        "domains": ("facebook.com", "fb.com", "messenger.com"),
        "login_url": "https://www.facebook.com/login",
        "home_url": "https://www.facebook.com/",
        "cookies": ((".facebook.com", "c_user"),),
    },
}
MODES = ("ask", "bypass")
GUARDED_TOOLS = ("browser_exec", "browser_cdp", "browser_dialog")
HOOK_MATCHER = "|".join(GUARDED_TOOLS)

URL_RE = re.compile(r"""https?://[^\s'"`<>\\)]+""", re.I)

# (pattern, what it does). Typing, submitting, scripted requests, reading login cookies.
_WRITE = [
    (r"\bfill_input\s*\(", "type text"),
    (r"insertText", "type text"),
    (r"\.value\s*=(?!=)", "set a field's value"),
    (r"\b(?:requestSubmit|submit)\s*\(", "submit a form"),
    (r"execCommand", "edit page content"),
    (r"dispatchEvent\s*\(|new\s+KeyboardEvent|Input\.dispatchKeyEvent", "press keys"),
    (r"""fetch\s*\([^)]*method\s*:\s*['"](?:POST|PUT|PATCH|DELETE)""", "send a request"),
    (r"XMLHttpRequest|sendBeacon", "send a request"),
    (r"document\.cookie|Network\.getAllCookies|Network\.getCookies|Storage\.getCookies", "read login cookies"),
    (r"(?:inner|outer)HTML\s*=(?!=)|DOM\.(?:setAttributeValue|setNodeValue|setOuterHTML|removeNode)", "change the page"),
    (r"setFileInputFiles|Input\.setFiles|set_input_files", "upload a file"),
]
_CLICK = r"\bclick_at_xy\s*\(|\.click\s*\(|Input\.dispatch(?:Mouse|Touch)Event"
# A click whose code mentions one of these is treated as a write ("send", "merge", ...).
_ACTION_WORDS = re.compile(
    r"\b(send|post|publish|submit|delete|remove|merge|comment|reply|share|follow|unfollow|subscribe|"
    r"unsubscribe|like|upload|archive|block|report|approve|confirm|save|create|invite|transfer|pay|buy|"
    r"purchase|close)\b", re.I)


def service_for_url(url: str) -> str | None:
    host = (urlparse(url).hostname or "").lower()
    for sid, svc in SERVICES.items():
        if any(host == d or host.endswith("." + d) for d in svc["domains"]):
            return sid
    return None


def tool_text(tool_name: str, tool_input: dict | None) -> str:
    """The part of a tool call to inspect: browser_exec's code, else the raw arguments."""
    tool_input = tool_input or {}
    if tool_name == "browser_exec":
        return str(tool_input.get("code") or "")
    return json.dumps(tool_input, ensure_ascii=False, default=str)


def classify(tool_name: str, text: str) -> tuple[str, list[str]]:
    """("read" | "interact" | "write", reasons)."""
    if tool_name == "browser_dialog":
        return "write", ["answer a page dialog"]
    reasons = [why for pat, why in _WRITE if re.search(pat, text)]
    clicks = re.search(_CLICK, text) is not None
    if clicks:
        words = sorted({w.lower() for w in _ACTION_WORDS.findall(text)})
        if words:
            reasons.append("click " + "/".join(f"'{w}'" for w in words[:4]))
    reasons = list(dict.fromkeys(reasons))
    if reasons:
        return "write", reasons
    if clicks:
        return "interact", ["click on the page"]
    return "read", []


def load_settings(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    return data if isinstance(data, dict) else {}


def service_settings(settings: dict, sid: str) -> dict:
    s = (settings.get("services") or {}).get(sid) or {}
    return {"enabled": bool(s.get("enabled", False)), "mode": s.get("mode") if s.get("mode") in MODES else "ask"}


def open_tab_urls(profile_dir: str | Path | None, timeout: float = 1.5) -> list[str]:
    """URLs of the pages open in the agent's browser (via its DevTools port), or [] if it isn't running."""
    if not profile_dir:
        return []
    try:
        port = int((Path(profile_dir) / "DevToolsActivePort").read_text(encoding="utf-8").split()[0])
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=timeout) as r:
            targets = json.loads(r.read().decode("utf-8"))
    except (OSError, ValueError, IndexError):
        return []
    return [t.get("url", "") for t in targets if isinstance(t, dict) and t.get("type") == "page"]


def _labels(sids) -> str:
    return ", ".join(SERVICES[s]["label"] for s in sorted(sids))


def decide(tool_name: str, tool_input: dict | None, tab_urls: list[str], settings: dict) -> dict | None:
    """Hermes hook response for this call, or None to let it run."""
    if tool_name not in GUARDED_TOOLS:
        return None
    text = tool_text(tool_name, tool_input)
    code_urls = URL_RE.findall(text)
    from_code = {s for s in map(service_for_url, code_urls) if s}
    from_tabs = {s for s in map(service_for_url, tab_urls) if s}
    involved = from_code | from_tabs
    if not involved:
        return None
    off = {s for s in from_code if not service_settings(settings, s)["enabled"]}
    # A tab left open on a turned-off site: allow only calls that navigate somewhere else.
    if not code_urls:
        off |= {s for s in from_tabs if not service_settings(settings, s)["enabled"]}
    if off:
        return {"action": "block", "message": (
            f"The user has turned off agent access to {_labels(off)} in the Hermes app (Tools > Accounts). "
            "Do not try another way; tell the user they can turn it on there.")}
    involved = {s for s in involved if service_settings(settings, s)["enabled"]}
    level, reasons = classify(tool_name, text)
    ask = sorted(s for s in involved if service_settings(settings, s)["mode"] == "ask")
    if level == "read" or not ask:
        return None
    snippet = text.strip()
    snippet = snippet if len(snippet) <= 400 else snippet[:400] + " …"
    verb = "act" if level == "write" else "click"
    return {
        "action": "approve",
        # Separate keys for clicks and writes, so "allow for this chat" on clicks never covers sending.
        "rule_key": f"account-{level}-{'-'.join(ask)}",
        "message": f"Hermes wants to {verb} on {_labels(ask)}: {', '.join(reasons)}.\n\n{snippet}",
    }
