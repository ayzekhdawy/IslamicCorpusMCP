# -*- coding: utf-8 -*-
"""
cors.py — ASGI CORS middleware sarici.

`MCP_CORS_ORIGINS` ortam degiskeninden virgulle ayrilmis izinli origin listesi
okunur. BOS birakilirsa deny-all (Access-Control-Allow-Origin gonderilmez) —
güvenli varsayilan. SSE/streamable-http app'lerine middleware olarak eklenir.

Güvenlik: Varsayilan deny-all. Sadece acikca listelenen origin'lere izin verilir.
"""

from __future__ import annotations

import os

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response


def parse_cors_origins() -> list[str]:
    """`MCP_CORS_ORIGINS`'i parse eder. Bos/degisken yok -> [] (deny-all)."""
    raw = os.getenv("MCP_CORS_ORIGINS", "")
    return [o.strip() for o in raw.split(",") if o.strip()]


class CORSMiddleware(BaseHTTPMiddleware):
    """Minimal, acik-kaynak dostu CORS katmani.

    Sadece `allow` listesindeki origin'lere izin verir. CORS gerekli degilse
    `add_cors_middleware` middleware eklemeyebilir (performans).
    """

    def __init__(self, app, allow_origins: list[str]) -> None:
        super().__init__(app)
        self.allow_origins = set(allow_origins)

    async def dispatch(self, request: Request, call_next):
        origin = request.headers.get("origin", "")

        # Preflight?
        if request.method == "OPTIONS":
            response = Response(status_code=204)
            if origin and origin in self.allow_origins:
                response.headers["Access-Control-Allow-Origin"] = origin
                response.headers["Access-Control-Allow-Methods"] = (
                    "GET, POST, OPTIONS"
                )
                response.headers["Access-Control-Allow-Headers"] = (
                    "Authorization, Content-Type, Accept, Cache-Control"
                )
                response.headers["Access-Control-Allow-Credentials"] = "true"
                response.headers["Access-Control-Max-Age"] = "600"
            return response

        response = await call_next(request)
        if origin and origin in self.allow_origins:
            response.headers["Access-Control-Allow-Origin"] = origin
            response.headers["Access-Control-Allow-Credentials"] = "true"
            response.headers["Access-Control-Expose-Headers"] = (
                "Mcp-Session-Id, Content-Type"
            )
        return response


def add_cors_middleware(app, origins: list[str] | None = None):
    """ASGI app'i CORS middleware ile sarar.

    `origins` None ise `MCP_CORS_ORIGINS`'den okunur. Bos liste -> app
    degismeden doner (deny-all davamda CORS header gondermemek yeterli).
    """
    if origins is None:
        origins = parse_cors_origins()
    if not origins:
        # Hic izinli origin yok -> CORS header gonderme (deny-all).
        return app
    return CORSMiddleware(app, allow_origins=origins)
