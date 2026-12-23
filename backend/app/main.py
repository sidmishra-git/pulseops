"""Entry point of the web API. Start it with:

    uvicorn app.main:app --reload

It also serves the built React app, so in production there is a single address
and the browser needs no cross-origin (CORS) setup.
"""

import logging
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from opentelemetry.instrumentation.celery import CeleryInstrumentor
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

from app.core.errors import AppError, NotFound
from app.core.logging import request_id_var, setup_logging
from app.core.telemetry import setup_telemetry
from app.modules.alerts.router import router as channels_router
from app.modules.analytics.router import router as analytics_router
from app.modules.auth.router import router as auth_router
from app.modules.incidents.router import router as incidents_router
from app.modules.monitors.router import router as monitors_router
from app.modules.organizations.router import router as organizations_router
from app.modules.system.router import router as system_router

logger = logging.getLogger("app.api")

FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend" / "dist"

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
}
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
    "frame-ancestors 'none'; base-uri 'self'"
)


def create_app() -> FastAPI:
    setup_logging("pulseops-api")
    setup_telemetry("pulseops-api")
    app = FastAPI(title="PulseOps API", version="1.0.0")

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request_id = uuid.uuid4().hex
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        try:
            response = await call_next(request)
            if request.url.path not in ("/health", "/ready"):
                logger.info(
                    "request",
                    extra={
                        "method": request.method,
                        "path": request.url.path,
                        "status": response.status_code,
                        "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                    },
                )
        finally:
            request_id_var.reset(token)
        response.headers["X-Request-ID"] = request_id
        response.headers.update(SECURITY_HEADERS)
        # The /docs page loads its scripts from a CDN, so it is left out.
        if not request.url.path.startswith(("/docs", "/redoc")):
            response.headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
        return response

    @app.exception_handler(AppError)
    async def app_error(_: Request, exc: AppError):
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)

    app.include_router(system_router)
    for router in (
        auth_router,
        organizations_router,
        monitors_router,
        incidents_router,
        analytics_router,
        channels_router,
    ):
        app.include_router(router, prefix="/api/v1")

    _serve_frontend(app)

    FastAPIInstrumentor.instrument_app(app, excluded_urls="health,ready,metrics")
    CeleryInstrumentor().instrument()  # keeps the trace id when a job is queued
    return app


def _serve_frontend(app: FastAPI) -> None:
    """Registered last, so it only catches what no API route matched."""
    index = FRONTEND_DIR / "index.html"
    if not index.is_file():
        return  # during frontend development Vite serves the pages instead

    @app.get("/{path:path}", include_in_schema=False)
    def frontend(path: str):
        if path.startswith("api/"):
            raise NotFound("No such API endpoint")
        file = (FRONTEND_DIR / path).resolve()
        # is_relative_to stops paths like ../../etc/passwd
        if path and file.is_file() and file.is_relative_to(FRONTEND_DIR):
            return FileResponse(file)
        return FileResponse(index)  # React decides what to show for /monitors etc.


app = create_app()
