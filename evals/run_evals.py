#!/usr/bin/env python3
"""Baseline eval runner for the local Hermes agent (stdlib only).

Drives the Hermes gateway Runs API directly (same path the app uses), so results
include tool calls, latency and token usage.

  py -3.13 evals/run_evals.py                 # all tasks
  py -3.13 evals/run_evals.py -k files        # ids/categories containing "files"
  py -3.13 evals/run_evals.py --label q4      # tag a run (e.g. when comparing quants)

Approvals: tasks only touch a scratch workspace under data/evals/, so the runner
answers approval prompts with "once". Results go to data/evals/results/*.json.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "evals"
HERMES = os.environ.get("HERMES_API_URL", "http://127.0.0.1:8642")
TERMINAL = re.compile(r"^run\.(completed|failed|cancelled|interrupted)$")


def api_key() -> str:
    if k := os.environ.get("HERMES_API_SERVER_KEY"):
        return k
    env = Path(os.path.expandvars(r"%LOCALAPPDATA%\hermes\.env")).read_text(encoding="utf-8")
    m = re.search(r"^API_SERVER_KEY=['\"]?([^'\"\r\n]+)", env, re.M)
    if not m:
        sys.exit("API_SERVER_KEY not set in Hermes .env (see docs/DEVELOPMENT.md)")
    return m.group(1)


class Hermes:
    def __init__(self, key: str):
        self.h = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}

    def _open(self, method, path, body=None, timeout=60):
        data = json.dumps(body).encode() if body is not None else None
        return urllib.request.urlopen(urllib.request.Request(HERMES + path, data, self.h, method=method), timeout=timeout)

    def post(self, path, body):
        return json.load(self._open("POST", path, body))

    def turn(self, text: str, session_id: str | None, timeout: float) -> dict:
        run = self.post("/v1/runs", {"input": text, **({"session_id": session_id} if session_id else {})})
        rid, tools, approvals, t0 = run["run_id"], [], 0, time.time()
        final: dict = {}
        try:
            for raw in self._open("GET", f"/v1/runs/{rid}/events", timeout=timeout):
                line = raw.decode("utf-8", "replace").rstrip()
                if not line.startswith("data:"):
                    continue
                ev = json.loads(line[5:])
                name = ev.get("event", "")
                if name == "tool.started":
                    tools.append(ev.get("tool", "?"))
                elif name == "approval.request":
                    approvals += 1
                    body = {"choice": "once"}
                    if ev.get("prompt_id"):
                        body |= {"request_id": ev["prompt_id"], "execution_generation": ev.get("execution_generation")}
                    self.post(f"/v1/runs/{rid}/approval", body)
                elif TERMINAL.match(name):
                    final = ev
                    break
        except TimeoutError:
            self.post(f"/v1/runs/{rid}/stop", {})
            final = {"event": "run.timeout", "error": f"no result in {timeout}s"}
        return {"run_id": rid, "status": final.get("event", "run.unknown")[4:], "output": final.get("output") or "",
                "error": final.get("error"), "usage": final.get("usage") or {}, "tools": tools,
                "approvals": approvals, "seconds": round(time.time() - t0, 1)}


def check(task: dict, output: str, tools: list[str], ws: Path) -> list[str]:
    """Return a list of failure reasons (empty = pass)."""
    c, fails = task.get("checks", {}), []
    out = output.strip()
    if rx := c.get("output_regex"):
        if not re.search(rx, out, re.I | re.M):
            fails.append(f"output !~ /{rx}/")
    if c.get("output_json"):
        try:
            json.loads(out)
        except ValueError:
            fails.append("output is not pure JSON")
    if want := c.get("tools_any"):
        if not any(any(w in t for w in want) for t in tools):
            fails.append(f"no tool in {want} used (used: {tools or 'none'})")
    for rel, rx in (c.get("file_regex") or {}).items():
        p = ws / rel
        if not p.exists():
            fails.append(f"{rel} missing")
        elif not re.search(rx, p.read_text(encoding="utf-8").replace("\r\n", "\n")):
            fails.append(f"{rel} !~ /{rx}/")
    return fails


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("-k", default="", help="only tasks whose id or category contains this")
    ap.add_argument("--label", default="baseline")
    ap.add_argument("--timeout", type=float, default=240)
    args = ap.parse_args()

    tasks = [t for t in json.loads((ROOT / "evals" / "tasks.json").read_text(encoding="utf-8"))["tasks"]
             if args.k in t["id"] or args.k in t["category"]]
    hermes = Hermes(api_key())
    results = []
    for t in tasks:
        ws = DATA / "workspace" / t["id"]
        shutil.rmtree(ws, ignore_errors=True)
        ws.mkdir(parents=True)
        for rel, content in (t.get("setup") or {}).items():
            (ws / rel).parent.mkdir(parents=True, exist_ok=True)
            (ws / rel).write_text(content, encoding="utf-8", newline="\n")
        wsp = ws.as_posix()
        session, turns = None, []
        for text in t["turns"]:
            r = hermes.turn(text.replace("{WS}", wsp), session, args.timeout)
            session = session or r["run_id"]
            turns.append(r)
            if r["status"] != "completed":
                break
        last = turns[-1]
        fails = [] if last["status"] == "completed" else [f"run {last['status']}: {last['error']}"]
        fails += check(t, last["output"], [x for r in turns for x in r["tools"]], ws)
        res = {"id": t["id"], "category": t["category"], "pass": not fails, "fails": fails,
               "output": last["output"][:400], "tools": [x for r in turns for x in r["tools"]],
               "seconds": round(sum(r["seconds"] for r in turns), 1),
               "input_tokens": sum(r["usage"].get("input_tokens", 0) for r in turns),
               "output_tokens": sum(r["usage"].get("output_tokens", 0) for r in turns)}
        results.append(res)
        mark = "PASS" if res["pass"] else "FAIL"
        print(f"{mark}  {t['id']:<15} {res['seconds']:>6.1f}s  tools={','.join(res['tools']) or '-'}"
              + ("" if res["pass"] else f"\n      {'; '.join(fails)}\n      output: {res['output'][:160]!r}"), flush=True)

    passed = sum(r["pass"] for r in results)
    summary = {"label": args.label, "time": time.strftime("%Y-%m-%dT%H:%M:%S"), "passed": passed,
               "total": len(results), "seconds": round(sum(r["seconds"] for r in results), 1),
               "avg_input_tokens": round(sum(r["input_tokens"] for r in results) / max(1, len(results))),
               "results": results}
    out = DATA / "results" / f"{time.strftime('%Y%m%d-%H%M%S')}-{args.label}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"\n{passed}/{len(results)} passed in {summary['seconds']}s "
          f"(avg {summary['avg_input_tokens']} input tokens/task) -> {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
