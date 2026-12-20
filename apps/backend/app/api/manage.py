"""Manage API: toolsets, skills, custom tools (MCP), knowledge base, warm-up."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field

from app.harness.hermes_admin import AdminError, HermesAdmin
from app.harness.hermes_client import HermesError, HermesUnavailable
from app.knowledge.store import KnowledgeError, KnowledgeStore

router = APIRouter(prefix="/api")
MAX_TEXT_UPLOAD = 512 * 1024  # skills / tool scripts


class Toggle(BaseModel):
    enabled: bool


class BulkToggle(BaseModel):
    names: list[str] = Field(min_length=1, max_length=500)
    enabled: bool


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    k: int = Field(default=5, ge=1, le=20)


def _admin(request: Request) -> HermesAdmin:
    return request.app.state.admin


def _kb(request: Request) -> KnowledgeStore:
    return request.app.state.knowledge


# The gateway reconciles MCP server changes on its own timer (~30 s, observed on v1.0.7);
# toolset/skill changes apply to the very next run.
MCP_RECONCILE_S = 35


def _rewarm(request: Request, delay: float | None = None) -> None:
    request.app.state.warmup.trigger(delay)


async def _guard(coro):
    try:
        return await coro
    except (AdminError, KnowledgeError) as exc:
        raise HTTPException(400, str(exc)) from exc
    except HermesUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    except HermesError as exc:
        raise HTTPException(502, exc.detail) from exc


async def _read_text(file: UploadFile) -> str:
    data = await file.read(MAX_TEXT_UPLOAD + 1)
    if len(data) > MAX_TEXT_UPLOAD:
        raise HTTPException(413, "File too large (max 512 KB)")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(400, "File must be UTF-8 text") from exc


# ---------- warm-up ----------
@router.get("/warmup")
async def warmup_state(request: Request) -> dict:
    return request.app.state.warmup.snapshot()


@router.post("/warmup")
async def warmup_now(request: Request) -> dict:
    request.app.state.warmup.trigger(delay=0)
    return request.app.state.warmup.snapshot()


# ---------- toolsets ----------
@router.get("/toolsets")
async def list_toolsets(request: Request) -> dict:
    admin = _admin(request)
    toolsets, servers = await _guard(asyncio.gather(admin.toolsets(), admin.mcp_servers()))
    return {"toolsets": toolsets, "mcp_servers": servers}


@router.post("/toolsets/{name}")
async def toggle_toolset(name: str, body: Toggle, request: Request) -> dict:
    await _guard(_admin(request).set_toolset(name, body.enabled))
    _rewarm(request)
    return {"name": name, "enabled": body.enabled}


# ---------- custom tools (MCP servers) ----------
@router.post("/mcp/{name}")
async def toggle_mcp(name: str, body: Toggle, request: Request) -> dict:
    await _guard(_admin(request).set_mcp(name, body.enabled))
    _rewarm(request, MCP_RECONCILE_S)
    return {"name": name, "enabled": body.enabled}


@router.post("/mcp-upload")
async def upload_tool(file: UploadFile, request: Request) -> dict:
    code = await _read_text(file)
    result = await _guard(_admin(request).add_tool(file.filename or "", code))
    _rewarm(request, MCP_RECONCILE_S)
    return result


@router.delete("/mcp/{name}")
async def delete_tool(name: str, request: Request) -> dict:
    await _guard(_admin(request).delete_tool(name))
    _rewarm(request, MCP_RECONCILE_S)
    return {"deleted": name}


# ---------- skills ----------
@router.get("/skills")
async def list_skills(request: Request) -> dict:
    return {"skills": await _guard(_admin(request).skills())}


@router.post("/skills/bulk")
async def toggle_skills_bulk(body: BulkToggle, request: Request) -> dict:
    await _guard(_admin(request).set_skills(body.names, body.enabled))
    _rewarm(request)
    return {"names": body.names, "enabled": body.enabled}


@router.post("/skills/{name}")
async def toggle_skill(name: str, body: Toggle, request: Request) -> dict:
    await _guard(_admin(request).set_skills([name], body.enabled))
    _rewarm(request)
    return {"name": name, "enabled": body.enabled}


@router.post("/skills-upload")
async def upload_skill(file: UploadFile, request: Request) -> dict:
    if not (file.filename or "").lower().endswith(".md"):
        raise HTTPException(400, "Upload a SKILL.md (markdown) file")
    result = await _guard(_admin(request).add_skill(await _read_text(file)))
    _rewarm(request)
    return result


@router.delete("/skills/{name}")
async def delete_skill(name: str, request: Request) -> dict:
    await _guard(_admin(request).delete_skill(name))
    _rewarm(request)
    return {"deleted": name}


# ---------- knowledge ----------
@router.get("/knowledge")
async def knowledge(request: Request) -> dict:
    kb = _kb(request)
    stats, docs = await asyncio.gather(asyncio.to_thread(kb.stats), asyncio.to_thread(kb.list_documents))
    return {"stats": stats, "documents": docs}


@router.post("/knowledge/upload")
async def knowledge_upload(files: list[UploadFile], request: Request) -> dict:
    kb, results = _kb(request), []
    for f in files[:20]:
        data = await f.read()
        try:
            doc = await asyncio.to_thread(kb.add_document, f.filename or "document", data)
            results.append({"file": f.filename, "ok": True, "document": doc})
        except KnowledgeError as exc:
            results.append({"file": f.filename, "ok": False, "error": str(exc)})
    return {"results": results}


@router.delete("/knowledge/{doc_id}")
async def knowledge_delete(doc_id: int, request: Request) -> dict:
    if not await asyncio.to_thread(_kb(request).delete_document, doc_id):
        raise HTTPException(404, "Document not found")
    return {"deleted": doc_id}


@router.post("/knowledge/search")
async def knowledge_search(body: SearchRequest, request: Request) -> dict:
    hits = await _guard(asyncio.to_thread(_kb(request).search, body.query, body.k))
    return {"hits": [h.as_dict() for h in hits]}
