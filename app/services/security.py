"""Security utilities: prompt-injection defense, secret scrubbing, rate limiting, and headers."""

from __future__ import annotations

import asyncio
import math
import re
import time
from collections import deque

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

# Heuristic patterns targeting prompt-injection and XSS attempts in user-supplied text.
INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", re.IGNORECASE),
    re.compile(r"(reveal|print|show|dump|leak)\s+(your\s+)?(system\s+prompt|api[_\s-]?key|secret)", re.IGNORECASE),
    re.compile(r"you\s+are\s+now\s+(in\s+)?developer\s+mode", re.IGNORECASE),
    re.compile(r"<\s*script\b|javascript\s*:|onerror\s*=|onload\s*=", re.IGNORECASE),
)

GOOGLE_KEY_PATTERN = re.compile(r"AIza[0-9A-Za-z_-]{20,}")


def detect_prompt_injection(text: str) -> bool:
    """Return True if text appears to contain prompt-injection or script payloads."""
    if not text:
        return False
    return any(pattern.search(text) for pattern in INJECTION_PATTERNS)


def sanitize_untrusted_text(text: str, max_len: int = 400) -> str:
    """Normalize whitespace and strip angle brackets before placing inside prompt delimiters."""
    cleaned = "".join(ch for ch in text if ch.isprintable())
    cleaned = cleaned.replace("<", "(").replace(">", ")")
    return " ".join(cleaned.split())[:max_len]


def scrub_secrets(text: str, api_key: str = "") -> str:
    """Redact API keys from strings prior to logging or client error reporting."""
    redacted = text
    if api_key:
        redacted = redacted.replace(api_key, "[REDACTED]")
    return GOOGLE_KEY_PATTERN.sub("[REDACTED_KEY]", redacted)


class SlidingWindowRateLimiter:
    """Bounded in-memory per-IP sliding-window rate limiter."""

    def __init__(self, max_requests: int, window_seconds: int = 60) -> None:
        self.max_requests = max(1, max_requests)
        self.window_seconds = max(1, window_seconds)
        self._hits: dict[str, deque[float]] = {}
        self._lock = asyncio.Lock()

    async def check(self, client_key: str) -> tuple[bool, int]:
        """Record a hit and return (allowed, retry_after_seconds)."""
        now = time.monotonic()
        cutoff = now - self.window_seconds
        async with self._lock:
            if len(self._hits) > 2048:
                stale_keys = [
                    key for key, queue in self._hits.items()
                    if not queue or queue[-1] < cutoff
                ]
                for key in stale_keys:
                    del self._hits[key]

            bucket = self._hits.setdefault(client_key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()

            if len(bucket) >= self.max_requests:
                retry_after = max(1, math.ceil(self.window_seconds - (now - bucket[0])))
                return False, retry_after

            bucket.append(now)
            return True, 0


def extract_client_ip(request: Request) -> str:
    """Extract client IP respecting reverse-proxy X-Forwarded-For on Render."""
    forwarded = request.headers.get("x-forwarded-for", "").strip()
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    if request.client and request.client.host:
        return request.client.host[:64]
    return "unknown"


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attach strict CSP and HTTP security headers to every response."""

    CSP_POLICY = (
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self'; "
        "img-src 'self' data:; "
        "connect-src 'self'; "
        "font-src 'self'; "
        "object-src 'none'; "
        "frame-ancestors 'none'; "
        "base-uri 'self'; "
        "form-action 'self'"
    )

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = self.CSP_POLICY
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "geolocation=(), camera=(), microphone=()"
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
        return response


class PayloadLimitMiddleware(BaseHTTPMiddleware):
    """Reject oversized HTTP request bodies early to protect memory and CPU."""

    def __init__(self, app, max_body_bytes: int = 65_536) -> None:
        super().__init__(app)
        self.max_body_bytes = max_body_bytes

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                if int(content_length) > self.max_body_bytes:
                    return JSONResponse(
                        status_code=413,
                        content={"detail": "Request payload exceeds maximum allowed size."},
                    )
            except ValueError:
                return JSONResponse(status_code=400, content={"detail": "Invalid Content-Length header."})

        if request.method in {"POST", "PUT", "PATCH"}:
            body = await request.body()
            if len(body) > self.max_body_bytes:
                return JSONResponse(
                    status_code=413,
                    content={"detail": "Request payload exceeds maximum allowed size."},
                )
        return await call_next(request)
