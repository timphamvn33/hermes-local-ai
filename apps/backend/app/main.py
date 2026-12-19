#!/usr/bin/env python3
"""Backend entry point: `py -3.13 -m app.main` from apps/backend (or use the venv)."""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.routes import router
from app.core.config import Settings, load_api_key
from app.harness.hermes_client import HermesClient


def create_app(settings: Settings | None = None, hermes: HermesClient | None = None) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.settings = settings
        app.state.hermes = hermes or HermesClient(settings.hermes_url, lambda: load_api_key(settings))
        yield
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
    return app


def main() -> None:
    import uvicorn

    s = Settings()
    uvicorn.run(create_app(s), host=s.host, port=s.port)


if __name__ == "__main__":
    main()
