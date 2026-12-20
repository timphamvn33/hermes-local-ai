"""Thin async client for the Hermes gateway Runs API (gateway/platforms/api_server_runs.py).

Verified against Hermes v1.0.7:
  POST /v1/runs {"input", "session_id"?}  -> {"run_id", "status"}
  GET  /v1/runs/{id}/events (SSE)         -> data: {"event", "run_id", "seq", ...}
       events: tool.started, tool.completed, message.delta, reasoning.available,
               approval.request, approval.responded, run.completed|failed|cancelled|interrupted
       approval.request carries prompt_id + execution_generation; approval.settled closes it
       (also on Hermes's ~300s approval timeout, after which the tool is blocked).
  POST /v1/runs/{id}/approval {"choice", "request_id": prompt_id, "execution_generation"}
  POST /v1/runs/{id}/stop
A conversation continues when later runs pass the FIRST run's run_id as session_id.
"""
from __future__ import annotations

from typing import Any, Callable

import httpx


class HermesUnavailable(RuntimeError):
    """Gateway not reachable or not configured."""


class HermesError(RuntimeError):
    def __init__(self, status: int, detail: Any):
        super().__init__(f"Hermes returned {status}: {detail}")
        self.status = status
        self.detail = detail


class HermesClient:
    def __init__(self, base_url: str, key_provider: Callable[[], str | None],
                 transport: httpx.AsyncBaseTransport | None = None):
        self._key_provider = key_provider
        self._http = httpx.AsyncClient(
            base_url=base_url, transport=transport,
            timeout=httpx.Timeout(30.0, connect=3.0),
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    def _headers(self) -> dict[str, str]:
        key = self._key_provider()
        if not key:
            raise HermesUnavailable("API_SERVER_KEY is not set in Hermes's .env")
        return {"Authorization": f"Bearer {key}"}

    async def _request(self, method: str, path: str, json: dict | None = None) -> dict:
        try:
            r = await self._http.request(method, path, json=json, headers=self._headers())
        except httpx.TransportError as exc:
            raise HermesUnavailable(f"Hermes gateway unreachable: {exc.__class__.__name__}") from exc
        if r.status_code >= 400:
            try:
                detail = r.json()
            except ValueError:
                detail = r.text[:500]
            raise HermesError(r.status_code, detail)
        return r.json()

    async def health(self) -> dict:
        return await self._request("GET", "/v1/health")

    async def get_json(self, path: str) -> dict:
        return await self._request("GET", path)

    async def create_run(self, text: str, session_id: str | None = None) -> dict:
        body: dict[str, Any] = {"input": text}
        if session_id:
            body["session_id"] = session_id
        return await self._request("POST", "/v1/runs", body)

    async def stop_run(self, run_id: str) -> dict:
        return await self._request("POST", f"/v1/runs/{run_id}/stop", {})

    async def respond_approval(self, run_id: str, choice: str, request_id: str | None = None,
                               execution_generation: int | None = None) -> dict:
        """Session-authority runs (the default in v1.0.7) require EXACTLY
        {request_id: <event prompt_id>, execution_generation, choice}; extra keys are refused."""
        body: dict[str, Any] = {"choice": choice}
        if request_id:
            body["request_id"] = request_id
        if execution_generation is not None:
            body["execution_generation"] = execution_generation
        return await self._request("POST", f"/v1/runs/{run_id}/approval", body)

    async def open_events(self, run_id: str, last_event_id: str | None = None) -> httpx.Response:
        """Open the SSE stream. Caller must ``await response.aclose()``."""
        headers = self._headers()
        if last_event_id:
            headers["Last-Event-ID"] = last_event_id
        req = self._http.build_request(
            "GET", f"/v1/runs/{run_id}/events", headers=headers,
            timeout=httpx.Timeout(10.0, read=None),
        )
        try:
            r = await self._http.send(req, stream=True)
        except httpx.TransportError as exc:
            raise HermesUnavailable(f"Hermes gateway unreachable: {exc.__class__.__name__}") from exc
        if r.status_code >= 400:
            body = (await r.aread()).decode("utf-8", "replace")[:500]
            await r.aclose()
            raise HermesError(r.status_code, body)
        return r
