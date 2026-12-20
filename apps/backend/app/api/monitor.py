"""Monitor API (context window, speed, VRAM, auto-compact) and connected accounts."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.connectors.manager import ConnectorManager
from app.harness.hermes_admin import AdminError, HermesAdmin
from app.services.telemetry import Telemetry

router = APIRouter(prefix="/api")


class CompressionUpdate(BaseModel):
    enabled: bool | None = None
    threshold: float | None = Field(default=None, ge=0.3, le=0.95)


class AccountUpdate(BaseModel):
    enabled: bool | None = None
    mode: str | None = Field(default=None, pattern=r"^(ask|bypass)$")


def _telemetry(request: Request) -> Telemetry:
    return request.app.state.telemetry


def _admin(request: Request) -> HermesAdmin:
    return request.app.state.admin


def _accounts(request: Request) -> ConnectorManager:
    return request.app.state.accounts


# ---------- telemetry ----------
@router.get("/telemetry")
async def telemetry(request: Request, since: float | None = Query(default=None)) -> dict:
    snap = _telemetry(request).snapshot(since)
    comp = _admin(request).compression()
    n_ctx = snap["context"]["n_ctx"]
    snap["context"]["compression"] = {**comp, "at_tokens": int(comp["threshold"] * n_ctx) if n_ctx else None}
    return snap


@router.post("/telemetry/reset")
async def telemetry_reset(request: Request) -> dict:
    _telemetry(request).reset_speed()
    return {"reset": True}


@router.post("/compression")
async def set_compression(body: CompressionUpdate, request: Request) -> dict:
    try:
        return await _admin(request).set_compression(body.enabled, body.threshold)
    except AdminError as exc:
        raise HTTPException(400, str(exc)) from exc


# ---------- connected accounts (agent's browser) ----------
@router.get("/accounts")
async def accounts(request: Request) -> dict:
    return await asyncio.to_thread(_accounts(request).status)


@router.post("/accounts/setup")
async def accounts_setup(request: Request) -> dict:
    try:
        done = await _accounts(request).ensure_setup()
    except AdminError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"applied": done, **(await asyncio.to_thread(_accounts(request).status))}


@router.post("/accounts/{service}")
async def account_update(service: str, body: AccountUpdate, request: Request) -> dict:
    try:
        await _accounts(request).update(service, body.enabled, body.mode)
    except AdminError as exc:
        raise HTTPException(400, str(exc)) from exc
    return await asyncio.to_thread(_accounts(request).status)


@router.post("/accounts/{service}/login")
async def account_login(service: str, request: Request) -> dict:
    mgr = _accounts(request)
    try:
        await mgr.ensure_setup()
        await asyncio.to_thread(mgr.open_login, service)
    except AdminError as exc:
        raise HTTPException(409 if "open" in str(exc) else 400, str(exc)) from exc
    return {"opened": service}
