"""AeroShield Urban Air Quality Assistant application package."""

from __future__ import annotations

from typing import Any


def __getattr__(name: str) -> Any:
    """Lazily expose `app` at package root so `gunicorn app:app` works out of the box."""
    if name == "app":
        from app.main import app as fastapi_app

        return fastapi_app
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
