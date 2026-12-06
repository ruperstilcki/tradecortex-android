"""FastAPI app: API routes plus the agent loops in the same process (SPEC §4)."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from tradecortex.api import account, admin, agent_api, llm_api, portfolio_api
from tradecortex.api.common import ApiError
from tradecortex.config import Settings
from tradecortex.services import Services, build_services

VERSION = "0.1.0"


def create_app(services: Services | None = None, *, start_agent: bool | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        svc = app.state.services
        run = svc.settings.agent_enabled if start_agent is None else start_agent
        if run:
            svc.scheduler.start()
        yield
        await svc.close()

    app = FastAPI(title="TradeCortex", version=VERSION, lifespan=lifespan, docs_url=None, redoc_url=None)
    if services is None:
        settings = Settings.from_env()
        logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
        services = build_services(settings)
    app.state.services = services

    @app.exception_handler(ApiError)
    async def api_error(_: Request, e: ApiError):
        return JSONResponse({"error": e.code, "message": e.message}, status_code=e.status)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, e: RequestValidationError):
        first = e.errors()[0] if e.errors() else {}
        where = ".".join(str(p) for p in first.get("loc", ()) if p != "body")
        return JSONResponse({"error": "validation", "message": f"{where}: {first.get('msg', 'invalid')}"}, 422)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, e: StarletteHTTPException):
        code = "not_found" if e.status_code == 404 else "http_error"
        return JSONResponse({"error": code, "message": str(e.detail)}, status_code=e.status_code)

    @app.exception_handler(Exception)
    async def unexpected_error(_: Request, e: Exception):
        logging.getLogger("tradecortex.api").exception("unhandled error", exc_info=e)
        return JSONResponse({"error": "server_error", "message": "unexpected server error"}, status_code=500)

    @app.get("/health")
    async def health():
        return {"ok": True, "version": VERSION}

    for module in (account, agent_api, portfolio_api, llm_api, admin):
        app.include_router(module.router)
    return app


def app() -> FastAPI:
    """Entry point for uvicorn --factory."""
    return create_app()
