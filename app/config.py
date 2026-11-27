"""Application configuration loaded securely from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache

from dotenv import load_dotenv

load_dotenv()


def _parse_int_env(name: str, default: int, minimum: int, maximum: int) -> int:
    """Parse and clamp an integer environment variable safely."""
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return max(minimum, min(maximum, value))


@dataclass(frozen=True)
class Settings:
    """Immutable runtime settings for AeroShield."""

    app_name: str
    app_version: str
    app_env: str
    gemini_api_key: str
    gemini_model: str
    gemini_base_url: str
    open_meteo_geo_url: str
    open_meteo_aq_url: str
    open_meteo_weather_url: str
    request_timeout_seconds: float
    aq_cache_ttl_seconds: int
    plan_cache_ttl_seconds: int
    rate_limit_per_minute: int
    max_request_body_bytes: int


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings derived from environment variables."""
    timeout = float(_parse_int_env("REQUEST_TIMEOUT_SECONDS", 25, 5, 60))
    return Settings(
        app_name="AeroShield — Urban Air Quality & Winter Smog Assistant",
        app_version="1.0.0",
        app_env=os.getenv("APP_ENV", "development").strip() or "development",
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash",
        gemini_base_url="https://generativelanguage.googleapis.com/v1beta/models",
        open_meteo_geo_url="https://geocoding-api.open-meteo.com/v1/search",
        open_meteo_aq_url="https://air-quality-api.open-meteo.com/v1/air-quality",
        open_meteo_weather_url="https://api.open-meteo.com/v1/forecast",
        request_timeout_seconds=timeout,
        aq_cache_ttl_seconds=_parse_int_env("AQ_CACHE_TTL_SECONDS", 600, 30, 3600),
        plan_cache_ttl_seconds=_parse_int_env("PLAN_CACHE_TTL_SECONDS", 900, 30, 7200),
        rate_limit_per_minute=_parse_int_env("RATE_LIMIT_PER_MINUTE", 30, 5, 300),
        max_request_body_bytes=65_536,
    )
