"""Browser-account guard: what is blocked, what asks, what runs; plus the hook script end to end."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from app.connectors.policy import classify, decide, service_for_url

ON_ASK = {"services": {s: {"enabled": True, "mode": "ask"} for s in ("github", "gmail", "youtube", "facebook")}}
REPO = Path(__file__).resolve().parents[3]


def settings(**over):
    s = json.loads(json.dumps(ON_ASK))
    for sid, v in over.items():
        s["services"][sid].update(v)
    return s


def exec_call(code):
    return "browser_exec", {"code": code}


@pytest.mark.parametrize("url,sid", [
    ("https://github.com/foo/bar", "github"), ("https://gist.github.com/x", "github"),
    ("https://mail.google.com/mail/u/0/", "gmail"), ("https://m.youtube.com/watch?v=1", "youtube"),
    ("https://www.facebook.com/", "facebook"), ("https://notgithub.com/", None), ("https://example.com", None),
])
def test_service_for_url(url, sid):
    assert service_for_url(url) == sid


def test_reading_is_allowed():
    code = "new_tab('https://github.com/notifications')\nwait_for_load()\nprint(js('document.title'))"
    assert decide(*exec_call(code), [], settings()) is None


def test_other_sites_are_untouched():
    code = "new_tab('https://example.com')\nclick_at_xy(10, 10)\nfill_input('#q', 'x')"
    assert decide(*exec_call(code), [], settings()) is None


def test_typing_on_gmail_asks():
    d = decide(*exec_call("fill_input('textarea', 'Hi Bob')"), ["https://mail.google.com/mail/u/0/#inbox"], settings())
    assert d["action"] == "approve" and "Gmail" in d["message"] and "type text" in d["message"]
    assert d["rule_key"] == "account-write-gmail"


def test_plain_click_asks_with_separate_rule():
    d = decide(*exec_call("click_at_xy(300, 420)"), ["https://github.com/a/b/issues"], settings())
    assert d["action"] == "approve" and d["rule_key"] == "account-interact-github"


def test_click_on_action_word_is_a_write():
    level, reasons = classify("browser_exec", "# press the Send button\nclick_at_xy(800, 600)")
    assert level == "write" and "'send'" in reasons[0]


def test_cookie_read_and_mutating_fetch_ask():
    for code in ["js('document.cookie')", "js(\"fetch('/x', {method: 'POST'})\")", "cdp('Network.getAllCookies')"]:
        d = decide(*exec_call(code), ["https://www.facebook.com/"], settings())
        assert d and d["action"] == "approve", code


def test_bypass_mode_allows_writes():
    d = decide(*exec_call("fill_input('#c', 'nice')"), ["https://www.youtube.com/watch?v=1"],
               settings(youtube={"mode": "bypass"}))
    assert d is None


def test_turned_off_service_is_blocked_even_for_reading():
    d = decide(*exec_call("new_tab('https://www.facebook.com/')"), [], settings(facebook={"enabled": False}))
    assert d["action"] == "block" and "Facebook" in d["message"]


def test_unconfigured_service_counts_as_off():
    d = decide(*exec_call("new_tab('https://github.com/')"), [], {})
    assert d["action"] == "block"


def test_open_tab_on_off_service_allows_navigating_away():
    s = settings(facebook={"enabled": False})
    tabs = ["https://www.facebook.com/"]
    assert decide(*exec_call("print(js('document.title'))"), tabs, s)["action"] == "block"
    assert decide(*exec_call("goto_url('https://example.com')"), tabs, s) is None


def test_dialog_and_cdp_tools_are_guarded():
    assert decide("browser_dialog", {"accept": True}, ["https://github.com/x"], settings())["action"] == "approve"
    d = decide("browser_cdp", {"method": "Input.dispatchMouseEvent"}, ["https://github.com/x"], settings())
    assert d["action"] == "approve"
    assert decide("terminal", {"command": "curl https://github.com"}, [], {}) is None


async def test_manager_setup_is_idempotent(tmp_path, monkeypatch):
    import yaml

    from app.connectors.manager import ConnectorManager
    from app.harness.hermes_admin import HermesAdmin

    home, repo = tmp_path / "home", tmp_path / "repo"
    home.mkdir()
    repo.mkdir()
    cfg_path = home / "config.yaml"
    cfg_path.write_text("browser:\n  inactivity_timeout: 120\nhooks:\n  pre_tool_call:\n"
                        "    - {command: other.sh, matcher: terminal}\n", encoding="utf-8")
    admin = HermesAdmin(home, repo, client=None)
    calls = []

    async def fake_cli(*args, stdin=None, timeout=90):  # emulates `hermes config set [--force] key value`
        calls.append(args)
        key, raw = [a for a in args[2:] if a != "--force"]
        try:
            val = json.loads(raw)
        except ValueError:
            val = raw
        cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
        node = cfg
        *parents, leaf = key.split(".")
        for p in parents:
            node = node.setdefault(p, {})
        node[leaf] = val
        cfg_path.write_text(yaml.safe_dump(cfg), encoding="utf-8")
        return "ok"

    monkeypatch.setattr(admin, "cli", fake_cli)
    mgr = ConnectorManager(admin, repo / "data")
    assert set(await mgr.ensure_setup()) == {"browser.user_data_dir", "hooks.pre_tool_call", "hook consent"}
    assert await mgr.ensure_setup() == [] and len(calls) == 2
    hooks = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))["hooks"]["pre_tool_call"]
    assert hooks[0]["command"] == "other.sh" and hooks[1]["fail_closed"] is True  # user's own hook kept
    assert mgr.setup_issues() == ["Hermes's Chromium was not found (run: hermes pm install chromium)."]

    await mgr.update("github", True, "bypass")
    st = mgr.status()
    gh = next(s for s in st["services"] if s["id"] == "github")
    assert (gh["enabled"], gh["mode"], gh["logged_in"]) == (True, "bypass", False)
    assert st["browser_open"] is False
    with pytest.raises(Exception, match="Unknown service"):
        await mgr.update("myspace", True, None)


def test_hook_script_end_to_end(tmp_path):
    """The real hook script, fed a Hermes payload on stdin (no settings file => GitHub is off)."""
    payload = {"hook_event_name": "pre_tool_call", "tool_name": "browser_exec",
               "tool_input": {"code": "new_tab('https://github.com')"}, "session_id": "s"}
    script = REPO / "infrastructure" / "hooks" / "browser_guard.py"
    p = subprocess.run([sys.executable, str(script)], input=json.dumps(payload), capture_output=True, text=True,
                       timeout=30)
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout) if p.stdout.strip() else None
    data = REPO / "data" / "connectors.json"
    if not data.exists():  # fresh checkout: nothing turned on yet
        assert out and out["action"] == "block"
    else:
        assert out is None or out["action"] in ("block", "approve")
