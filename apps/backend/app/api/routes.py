"""HTTP API used by the desktop UI. Mirrors the Hermes Runs API, minus the secret."""
from __future__ import annotations

import socket
from typing import Literal
from urllib.parse import urlparse

from fastapi import APIRouter, Header, HTTPException, Path, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from app.core.config import model_server_url
from app.harness.hermes_client import HermesClient, HermesError, HermesUnavailable

router = APIRouter(prefix="/api")
RunId = Path(pattern=r"^run_[0-9a-f]{32}$")


class RunRequest(BaseModel):
    input: str = Field(min_length=1, max_length=50_000)
    session_id: str | None = Field(default=None, pattern=r"^run_[0-9a-f]{32}$")


class ApprovalRequest(BaseModel):
    choice: Literal["once", "session", "always", "deny"]
    request_id: str | None = Field(default=None, max_length=256)  # the event's prompt_id
    execution_generation: int | None = None


def _client(request: Request) -> HermesClient:
    return request.app.state.hermes


def _raise(exc: Exception) -> None:
    if isinstance(exc, HermesUnavailable):
        raise HTTPException(503, str(exc)) from exc
    if isinstance(exc, HermesError):
        raise HTTPException(exc.status if exc.status < 500 else 502, exc.detail) from exc
    raise exc


def _port_open(url: str | None) -> bool:
    if not url:
        return False
    u = urlparse(url)
    try:
        with socket.create_connection((u.hostname, u.port or 80), timeout=1):
            return True
    except OSError:
        return False


@router.get("/health")
async def health(request: Request) -> dict:
    try:
        hermes = {"ok": True, **(await _client(request).health())}
    except (HermesUnavailable, HermesError) as exc:
        hermes = {"ok": False, "error": str(exc)}
    url = model_server_url(request.app.state.settings)
    # Hermes starts llama-server on demand, so "not running" is normal when idle.
    return {"backend": {"ok": True}, "hermes": hermes,
            "model_server": {"url": url, "running": _port_open(url)},
            "warmup": request.app.state.warmup.snapshot()}


@router.post("/runs")
async def create_run(body: RunRequest, request: Request) -> dict:
    try:
        run = await _client(request).create_run(body.input, body.session_id)
    except Exception as exc:  # noqa: BLE001 - mapped to HTTP errors
        _raise(exc)
    # Hermes keys a conversation by its first run's id.
    return {"run_id": run["run_id"], "session_id": body.session_id or run["run_id"],
            "status": run.get("status")}


@router.get("/runs/{run_id}/events")
async def run_events(request: Request, run_id: str = RunId,
                     last_event_id: str | None = Header(default=None)) -> StreamingResponse:
    try:
        upstream = await _client(request).open_events(run_id, last_event_id)
    except Exception as exc:  # noqa: BLE001
        _raise(exc)
    return StreamingResponse(
        upstream.aiter_raw(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        background=BackgroundTask(upstream.aclose),
    )


@router.post("/runs/{run_id}/stop")
async def stop_run(request: Request, run_id: str = RunId) -> dict:
    try:
        return await _client(request).stop_run(run_id)
    except Exception as exc:  # noqa: BLE001
        _raise(exc)


@router.post("/runs/{run_id}/approval")
async def approval(body: ApprovalRequest, request: Request, run_id: str = RunId) -> dict:
    try:
        return await _client(request).respond_approval(
            run_id, body.choice, body.request_id, body.execution_generation)
    except Exception as exc:  # noqa: BLE001
        _raise(exc)
