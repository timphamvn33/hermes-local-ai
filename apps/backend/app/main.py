#!/usr/bin/env python3
"""Backend entry point: `py -3.13 -m app.main` from apps/backend (or use the venv)."""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.manage import router as manage_router
from app.api.routes import router
from app.core.config import Settings, load_api_key
from app.harness.hermes_admin import HermesAdmin
from app.harness.hermes_client import HermesClient
from app.knowledge.store import FastEmbedder, KnowledgeStore, default_db_path
from app.services.warmup import Warmup

log = logging.getLogger("app")


def create_app(settings: Settings | None = None, hermes: HermesClient | None = None, *,
               admin: HermesAdmin | None = None, knowledge: KnowledgeStore | None = None,
               warmup: Warmup | None = None, bootstrap: bool = True) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.settings = settings
        app.state.hermes = hermes or HermesClient(settings.hermes_url, lambda: load_api_key(settings))
        app.state.admin = admin or HermesAdmin(settings.hermes_home, settings.repo_root, app.state.hermes)
        app.state.knowledge = knowledge or KnowledgeStore(default_db_path(), FastEmbedder())
        app.state.warmup = warmup or Warmup(app.state.hermes)
        task = asyncio.create_task(_bootstrap(app)) if bootstrap else None
        yield
        if task:
            task.cancel()
        await app.state.warmup.stop()
        await app.state.hermes.aclose()

    app = FastAPI(title="hermes-local-ai backend", lifespan=lifespan)
    # The agent runs tools on this machine: refuse DNS-rebinding hosts and foreign web origins.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(settings.allowed_hosts))

    @app.middleware("http")
    async def local_origin_only(request: Request, call_next):
        origin = request.headers.get("origin")
        if origin and origin not in settings.allowed_origins:
            return JSONResponse({"detail": "origin not allowed"}, status_code=403)
        return await call_next(request)

    app.include_router(router)
    app.include_router(manage_router)
    return app


async def _bootstrap(app: FastAPI) -> None:
    """Make Hermes see the app's skills dir + knowledge tool, then warm the model."""
    try:
        await app.state.warmup.wait_gateway()
        done = await app.state.admin.ensure_setup()
        if done:
            log.info("hermes setup applied: %s", ", ".join(done))
    except Exception as exc:  # noqa: BLE001 - the app still works without it
        log.warning("hermes setup skipped: %s", exc)
    app.state.warmup.trigger(delay=0)


def main() -> None:
    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    s = Settings()
    uvicorn.run(create_app(s), host=s.host, port=s.port)


if __name__ == "__main__":
    main()
