"""Gunicorn configuration auto-loaded when Render runs `gunicorn app:app`."""

from __future__ import annotations

import os

port = os.getenv("PORT", "10000")
bind = f"0.0.0.0:{port}"
worker_class = "uvicorn.workers.UvicornWorker"
workers = int(os.getenv("WEB_CONCURRENCY", "1"))
timeout = 120
keepalive = 5
accesslog = "-"
errorlog = "-"
