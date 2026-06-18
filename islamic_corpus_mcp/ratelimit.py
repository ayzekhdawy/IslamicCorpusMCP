# -*- coding: utf-8 -*-
"""
ratelimit.py — IP bazli token-bucket rate limiting ASGI middleware.

`MCP_RATE_LIMIT_REQUESTS` (default 60) istek / `MCP_RATE_LIMIT_WINDOW`
(default 60) saniye penceresinde. Asimda 429 Too Many Requests.

Sinirlama:
  * Tek-process, bellek-içi sayaclar. Multi-worker (uvicorn --workers>1 /
    container yatay olcek) Redis gerekir (gelecek calisma, README'de belirtildi).
  * IP kaynagi: `X-Forwarded-For` (reverse-proxy arkasi) veya ASGI client host.
    Reverse-proxy olmadan X-Forwarded-For sahte olabilir — production'da
    güvenilir proxy (Caddy/nginx) arkasinda calistirin.
"""

from __future__ import annotations

import os
import time
from collections import defaultdict

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response


def _rate_limit_requests() -> int:
    return int(os.getenv("MCP_RATE_LIMIT_REQUESTS", "60"))


def _rate_limit_window() -> float:
    return float(os.getenv("MCP_RATE_LIMIT_WINDOW", "60"))


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Sliding-window token bucket (basit: pencere basina sayaç)."""

    def __init__(self, app, max_requests: int, window: float) -> None:
        super().__init__(app)
        self.max_requests = max_requests
        self.window = window
        # ip -> (window_baslangic, sayac)
        self._buckets: dict[str, tuple[float, int]] = defaultdict(
            lambda: (0.0, 0)
        )

    def _client_ip(self, request: Request) -> str:
        # Güvenilir proxy arkasinda X-Forwarded-For kullan.
        xff = request.headers.get("x-forwarded-for", "")
        if xff:
            # Ilk deger orijinal istemci.
            return xff.split(",")[0].strip()
        if request.client:
            return request.client.host
        return "unknown"

    async def dispatch(self, request: Request, call_next):
        # SSE/HTTP preflight (OPTIONS) sayma — browser her istek oncesi gonderir.
        if request.method == "OPTIONS":
            return await call_next(request)

        ip = self._client_ip(request)
        now = time.monotonic()
        window_start, count = self._buckets[ip]

        if now - window_start > self.window:
            # Yeni pencere sifirla.
            window_start, count = now, 0

        count += 1
        self._buckets[ip] = (window_start, count)

        if count > self.max_requests:
            retry = max(1.0, self.window - (now - window_start))
            return JSONResponse(
                status_code=429,
                content={
                    "error": "rate_limit_exceeded",
                    "message": "Too many requests. Try again later.",
                    "retry_after_seconds": round(retry, 1),
                },
                headers={
                    "Retry-After": str(int(retry) + 1),
                },
            )

        response: Response = await call_next(request)
        # Geriye uyumlu kalan kalan quota header (bilgilendirme).
        response.headers["X-RateLimit-Limit"] = str(self.max_requests)
        response.headers["X-RateLimit-Remaining"] = str(
            max(0, self.max_requests - count)
        )
        return response


def add_rate_limit_middleware(app) -> object:
    """ASGI app'i rate-limit middleware ile sarar. Env'den ayar okur."""
    return RateLimitMiddleware(app, _rate_limit_requests(), _rate_limit_window())
