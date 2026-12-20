"""Live model telemetry: context-window fill, generation speed, GPU memory.

Sampled in the background from what's already on this machine:
  * llama-server router (Hermes starts it with --metrics --slots):
      /models            which model is loaded (never queried per-model while unloaded,
                         because a per-model request would make the router load it)
      /slots?model=M     n_ctx, and per slot the prompt size + tokens decoded so far
      /metrics?model=M   tokens_predicted_total / tokens_predicted_seconds_total (both
                         advance when a request finishes, so their delta is that
                         request's pure generation speed)
  * nvidia-smi           VRAM used/total
Hermes's own run usage can't give the context fill: it sums every model call of a turn.
"""
from __future__ import annotations

import asyncio
import logging
import re
import subprocess
import time
from collections import deque
from pathlib import Path
from typing import Callable

import httpx

log = logging.getLogger(__name__)
MIN_SPEED_TOKENS = 16  # ignore tiny completions (noisy rates)
VRAM_HIGH, VRAM_CRITICAL = 0.85, 0.95
_METRIC = re.compile(r"^llamacpp:([a-z_]+)\s+([0-9.eE+-]+)\s*$", re.M)


def query_gpu() -> dict | None:
    """First NVIDIA GPU's memory, via nvidia-smi; None if unavailable."""
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.used,memory.total,utilization.gpu",
             "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        name, used, total, util = [x.strip() for x in out.strip().splitlines()[0].split(",")]
        return {"name": name, "used_mb": int(float(used)), "total_mb": int(float(total)), "util": int(float(util))}
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


class Telemetry:
    def __init__(self, base_url: str | None, api_key: Callable[[], str | None], *,
                 interval_s: float = 1.0, idle_interval_s: float = 3.0, gpu_interval_s: float = 3.0,
                 gpu: Callable[[], dict | None] = query_gpu, transport: httpx.AsyncBaseTransport | None = None):
        self.base = (base_url or "").rstrip("/").removesuffix("/v1")
        self._key = api_key
        self.interval_s, self.idle_interval_s, self.gpu_interval_s = interval_s, idle_interval_s, gpu_interval_s
        self._gpu_fn = gpu
        self._http = httpx.AsyncClient(timeout=3, transport=transport)
        self._task: asyncio.Task | None = None
        self.model: str | None = None
        self.n_ctx: int | None = None
        self.context: deque[tuple[float, int]] = deque(maxlen=3600)  # (time, tokens in the busiest slot)
        self.phase = "idle"
        self.live: float | None = None
        self._prev_decode: tuple[int, int, int, float] | None = None  # (slot, task, n_decoded, t)
        self._prev_totals: tuple[float, float] | None = None
        self.reset_speed()
        self.prompt_speed: float | None = None
        self.gpu: dict | None = None
        self.gpu_peak_mb: int | None = None
        self._gpu_at = 0.0
        self.error: str | None = None

    def reset_speed(self) -> None:
        self.last_speed = self.min_speed = self.max_speed = None
        self._sum_tokens = self._sum_seconds = 0.0
        self.speed_samples = 0
        self.gpu_peak_mb = None

    # ---------- lifecycle ----------
    def start(self) -> None:
        if self.base and (self._task is None or self._task.done()):
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
        await self._http.aclose()

    async def _loop(self) -> None:
        while True:
            try:
                await self.sample()
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - telemetry must never take the app down
                self.error = str(exc)[:200]
                log.debug("telemetry sample failed: %s", exc)
            await asyncio.sleep(self.interval_s if self.model else self.idle_interval_s)

    # ---------- sampling ----------
    def _headers(self) -> dict:
        key = self._key()
        return {"Authorization": f"Bearer {key}"} if key else {}

    async def _get(self, path: str, **params) -> httpx.Response:
        r = await self._http.get(self.base + path, params=params or None, headers=self._headers())
        r.raise_for_status()
        return r

    async def sample(self, now: float | None = None) -> None:
        now = time.time() if now is None else now
        if now - self._gpu_at >= self.gpu_interval_s:
            self._gpu_at = now
            self.gpu = await asyncio.to_thread(self._gpu_fn)
            if self.gpu:
                self.gpu_peak_mb = max(self.gpu_peak_mb or 0, self.gpu["used_mb"])
        try:
            models = (await self._get("/models")).json().get("data", [])
        except (httpx.HTTPError, ValueError):
            self._unloaded()
            return
        loaded = next((m for m in models if (m.get("status") or {}).get("value") == "loaded"), None)
        if not loaded:
            self._unloaded()
            if models and self.n_ctx is None:
                self.n_ctx = self._ctx_from_args((models[0].get("status") or {}).get("args") or [])
            return
        self.model = loaded["id"]
        self.error = None
        slots = (await self._get("/slots", model=self.model)).json()
        metrics = (await self._get("/metrics", model=self.model)).text
        self._read_slots(slots, now)
        self._read_metrics(metrics)

    def _unloaded(self) -> None:
        self.model, self.phase, self.live = None, "idle", None
        self._prev_decode = self._prev_totals = None

    @staticmethod
    def _ctx_from_args(args: list) -> int | None:
        for flag, val in zip(args, args[1:]):
            if flag in ("--ctx-size", "-c"):
                try:
                    return int(val)
                except ValueError:
                    return None
        return None

    def _read_slots(self, slots: list, now: float) -> None:
        busy = [s for s in slots if isinstance(s, dict) and s.get("is_processing")]
        for s in slots:
            if isinstance(s, dict) and s.get("n_ctx"):
                self.n_ctx = int(s["n_ctx"])
                break
        if not busy:
            self.phase, self.live, self._prev_decode = "idle", None, None
            return

        def decoded(s: dict) -> int:
            nt = s.get("next_token")
            nt = nt[0] if isinstance(nt, list) and nt else nt if isinstance(nt, dict) else {}
            return int(nt.get("n_decoded") or 0)

        top = max(busy, key=lambda s: int(s.get("n_prompt_tokens") or 0) + decoded(s))
        n_dec = decoded(top)
        self.context.append((now, int(top.get("n_prompt_tokens") or 0) + n_dec))
        self.phase = "generating" if n_dec else "prompt"
        key = (int(top.get("id", 0)), int(top.get("id_task", -1)))
        prev = self._prev_decode
        # Both samples must be in the decode phase: a window that includes prompt reading understates speed.
        if prev and prev[:2] == key and prev[2] > 0 and n_dec > prev[2] and now > prev[3]:
            self.live = round((n_dec - prev[2]) / (now - prev[3]), 1)
        elif not n_dec:
            self.live = None
        self._prev_decode = (*key, n_dec, now)

    def _read_metrics(self, text: str) -> None:
        m = {k: float(v) for k, v in _METRIC.findall(text)}
        tokens, seconds = m.get("tokens_predicted_total"), m.get("tokens_predicted_seconds_total")
        if m.get("prompt_tokens_seconds"):
            self.prompt_speed = round(m["prompt_tokens_seconds"], 1)
        if tokens is None or seconds is None:
            return
        prev = self._prev_totals
        self._prev_totals = (tokens, seconds)
        if prev is None:
            return  # first look: totals include history from before we started watching
        if tokens < prev[0]:
            prev = (0.0, 0.0)  # model reloaded: counters restarted
        d_tok, d_s = tokens - prev[0], seconds - prev[1]
        if d_tok < MIN_SPEED_TOKENS or d_s <= 0:
            return
        rate = round(d_tok / d_s, 1)
        self.last_speed = rate
        self.min_speed = rate if self.min_speed is None else min(self.min_speed, rate)
        self.max_speed = rate if self.max_speed is None else max(self.max_speed, rate)
        self._sum_tokens += d_tok
        self._sum_seconds += d_s
        self.speed_samples += 1

    # ---------- output ----------
    def snapshot(self, since: float | None = None) -> dict:
        used = self.context[-1] if self.context else None
        peak = max((n for t, n in self.context if since is None or t >= since), default=None)
        g = self.gpu
        gpu = {"available": False}
        if g:
            pct = g["used_mb"] / g["total_mb"] if g["total_mb"] else 0
            gpu = {"available": True, **g, "pct": round(pct, 3), "peak_mb": self.gpu_peak_mb,
                   "level": "critical" if pct >= VRAM_CRITICAL else "high" if pct >= VRAM_HIGH else "ok"}
        avg = round(self._sum_tokens / self._sum_seconds, 1) if self._sum_seconds else None
        return {
            "model": {"loaded": self.model is not None, "name": self.model, "error": self.error},
            "context": {"n_ctx": self.n_ctx, "used": used[1] if used else None,
                        "updated_at": used[0] if used else None, "peak": peak},
            "speed": {"phase": self.phase, "current": self.live if self.phase == "generating" else self.last_speed,
                      "live": self.live, "last": self.last_speed, "min": self.min_speed, "max": self.max_speed,
                      "avg": avg, "samples": self.speed_samples, "prompt": self.prompt_speed},
            "gpu": gpu,
        }


def model_api_key(hermes_home: Path) -> Callable[[], str | None]:
    """The llama-server router key Hermes generated (read fresh each time; it can rotate)."""
    def read() -> str | None:
        try:
            return (hermes_home / "runtimes" / "llamacpp" / ".api_key").read_text(encoding="utf-8").strip() or None
        except OSError:
            return None
    return read
