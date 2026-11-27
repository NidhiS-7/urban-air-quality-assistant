"""FastAPI application factory, lifecycle management, and static frontend serving."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
import ssl

import certifi
import httpx
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes import router as api_router
from app.config import Settings, get_settings
from app.services.air_quality_engine import AirQualityEngine
from app.services.gemini_assistant import GeminiAirQualityService
from app.services.security import (
    PayloadLimitMiddleware,
    SecurityHeadersMiddleware,
    SlidingWindowRateLimiter,
    scrub_secrets,
)

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"


def create_app(settings_override: Settings | None = None) -> FastAPI:
    """Construct and configure the AeroShield FastAPI application."""
    settings = settings_override or get_settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        limits = httpx.Limits(max_connections=40, max_keepalive_connections=15)
        ssl_context = ssl.create_default_context(cafile=certifi.where())
        async with httpx.AsyncClient(
            limits=limits,
            follow_redirects=False,
            trust_env=False,
            verify=ssl_context,
        ) as http_client:
            application.state.http_client = http_client
            application.state.aq_engine = AirQualityEngine(settings, http_client)
            application.state.gemini_service = GeminiAirQualityService(settings, http_client)
            application.state.rate_limiter = SlidingWindowRateLimiter(
                max_requests=settings.rate_limit_per_minute,
                window_seconds=60,
            )
            yield

    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="GenAI-powered Urban Air Quality & Winter Smog Assistant for families and communities.",
        docs_url="/api/docs" if settings.app_env != "production" else None,
        redoc_url=None,
        lifespan=lifespan,
    )

    application.add_middleware(SecurityHeadersMiddleware)
    application.add_middleware(PayloadLimitMiddleware, max_body_bytes=settings.max_request_body_bytes)

    @application.exception_handler(Exception)
    async def safe_unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        # Never expose raw tracebacks or environment secrets to API consumers.
        _ = scrub_secrets(str(exc), settings.gemini_api_key)
        return JSONResponse(
            status_code=500,
            content={"detail": "An unexpected server error occurred. Please try again."},
        )

    application.include_router(api_router)
    application.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @application.get("/", include_in_schema=False)
    async def serve_index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    return application


app = create_app()
