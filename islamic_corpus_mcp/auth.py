# -*- coding: utf-8 -*-
"""
auth.py — Uzak transport (SSE / streamable-http) icin Bearer token dogrulama.

`MCP_AUTH_TOKEN` ortam degiskeninden beklenen token okunur. Her istegin
`Authorization: Bearer <token>` basligi sabit-zamanli (hmac.compare_digest)
karsilastirma ile dogrulanir. stdio transport'i auth kullanmaz (yerel).

Güvenlik notlari:
  * Token asla kaynak kodda tutulmaz — sadece ortam degiskeni.
  * Dogrulama sabit-zamanlidir (timing attack onleme).
  * Token yoksa remote baslatma server.py icinde engellenir (sys.exit(1)).
"""

from __future__ import annotations

import hmac
import os

from mcp.server.auth.provider import AccessToken, TokenVerifier


class StaticTokenVerifier(TokenVerifier):
    """Tek sabit Bearer token dogrulayici.

    OAuth akisi degil — paylasilan bir secret. Acik kaynak SSE server icin
    uygun: kullanici `MCP_AUTH_TOKEN` ile kendi token'ini uretir ve sadece
    o token'i tasiyan istemciler erisir.
    """

    def __init__(self, expected_token: str) -> None:
        if not expected_token:
            raise ValueError(
                "StaticTokenVerifier bos token ile olusturulamaz. "
                "Remote transport icin MCP_AUTH_TOKEN ayarlayin."
            )
        # Sabit-zamanli karsilastirma icin byte'a cevir.
        self._expected = expected_token.encode("utf-8")

    async def verify_token(self, token: str) -> AccessToken | None:
        """Gelen token'i beklenen token ile sabit-zamanli karsilastirir.

        Basari -> AccessToken (gizli bir client_id, bos scope).
        Basarisizlik -> None (middleware 401 doner).
        """
        if not token:
            return None
        candidate = token.encode("utf-8")
        # hmac.compare_digest sabit-zamanli; length farkini da sizdirmaz.
        if not hmac.compare_digest(candidate, self._expected):
            return None
        return AccessToken(
            token=token,
            client_id="static-bearer",
            scopes=[],
        )


def load_auth_token() -> str | None:
    """`MCP_AUTH_TOKEN` ortam degiskenini dondurur (yoksa None)."""
    return os.getenv("MCP_AUTH_TOKEN") or None
