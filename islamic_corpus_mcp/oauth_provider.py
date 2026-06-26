# -*- coding: utf-8 -*-
"""
oauth_provider.py — Tek kullanici icin bellek-içi OAuth 2.1 yetki sunucusu.

ChatGPT ozel MCP connector'lari statik bearer token GONDEREMEZ; yalnizca
"No authorization" veya gercek OAuth 2.1 (PKCE + dinamik istemci kaydi)
destekler. Bu modul, MCP Python SDK'nin `OAuthAuthorizationServerProvider`
protokolunu bellek-içi depolarla uygular:

  * Dinamik istemci kaydi (RFC 7591) — `/register` (SDK handler'i client_id/
    client_secret uretir, biz sadece saklariz).
  * Yetki kodu akisi (PKCE S256) — `/authorize` tek-kullanici oldugu icin
    OTOMATIK onaylar (consent sayfasi yok); kod uretip redirect_uri'ye geri
    yonlendirir.
  * Token degisimi — `/token` (kod -> access + refresh token).
  * Token yenileme + iptal — `/revoke`.

Guvenlik notlari:
  * Tek process (Railway tek replica) icin bellek-içi depolar uygundur. Cok
    instance'a olceklemek icin Redis/postgres-backed bir provider gerekir.
  * Tum token/kod degerleri `secrets.token_urlsafe(32)` ile uretilir (>=128 bit).
  * `issuer_url`/`resource_server_url` server.py icinde PUBLIC Railway
    domainine (MCP_PUBLIC_URL) ayarlanmalidir — sahte issuer ChatGPT akisini
    bozar ("We couldn't connect your account").
  * `MCP_AUTH_TOKEN` ayarliysa, mevcut statik-bearer istemciler (Claude
    Desktop/Cline) calismaya devam eder: `OAuthOrStaticTokenVerifier` once
    OAuth access token'ini, sonra statik token'i dener. ChatGPT her zaman
    OAuth yolunu kullanir.
"""

from __future__ import annotations

import hmac
import secrets
import time

from mcp.server.auth.provider import (
    AccessToken,
    AuthorizationCode,
    AuthorizationParams,
    OAuthAuthorizationServerProvider,
    RefreshToken,
    TokenVerifier,
    construct_redirect_uri,
)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken

# Suresi dolan kod/token'lari tutmamak icin basit süre sabitleri.
_AUTH_CODE_TTL = 600  # 10 dk (RFC 6749 §10.5 onerisi)
_ACCESS_TOKEN_TTL = 3600  # 1 saat
_REFRESH_TOKEN_TTL = 30 * 86400  # 30 gun


class InMemoryOAuthProvider(
    OAuthAuthorizationServerProvider[AuthorizationCode, RefreshToken, AccessToken]
):
    """Tek kullanici, bellek-içi OAuth 2.1 yetki sunucusu.

    Her istemci (ChatGPT vb.) dinamik kayitla kendini `/register`'a ekler;
    `/authorize` otomatik onaylar (consent ekran yok — kisisel sunucu).
    """

    def __init__(self) -> None:
        self._clients: dict[str, OAuthClientInformationFull] = {}
        self._codes: dict[str, AuthorizationCode] = {}
        self._access_tokens: dict[str, AccessToken] = {}
        self._refresh_tokens: dict[str, RefreshToken] = {}
        # access_token -> refresh_token eslesmesi (iptalde ikisini de sil).
        self._access_to_refresh: dict[str, str] = {}

    # -- Istemci kaydi -----------------------------------------------------

    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        return self._clients.get(client_id)

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        if client_info.client_id is None:
            # SDK handler'i her zaman bir client_id uretir; yine de guvenlik kalkani.
            raise ValueError("client_id zorunlu")
        self._clients[client_info.client_id] = client_info

    # /authorize ----------------------------------------------------------

    async def authorize(
        self, client: OAuthClientInformationFull, params: AuthorizationParams
    ) -> str:
        """Otomatik onay: yetki kodu uretip istemcinin redirect_uri'sine yonlendir.

        Kisisel tek-kullanici sunucu oldugu icin ayri bir consent sayfasi yok;
        ChatGPT 'Sign in' tiklayinca bu metot hemen kod ile geri doner.
        """
        code = secrets.token_urlsafe(32)  # >=128 bit entropi
        scopes = params.scopes or []
        auth_code = AuthorizationCode(
            code=code,
            scopes=scopes,
            expires_at=time.time() + _AUTH_CODE_TTL,
            client_id=client.client_id or "",
            code_challenge=params.code_challenge,
            redirect_uri=params.redirect_uri,
            redirect_uri_provided_explicitly=params.redirect_uri_provided_explicitly,
            resource=params.resource,
        )
        self._codes[code] = auth_code
        return construct_redirect_uri(str(params.redirect_uri), code=code, state=params.state)

    # /token (kod degisimi) ----------------------------------------------

    async def load_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: str
    ) -> AuthorizationCode | None:
        code = self._codes.get(authorization_code)
        if code is None:
            return None
        # Token handler zaten client_id eslesmesini dogrular; biz sadece dondururuz.
        return code

    async def exchange_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: AuthorizationCode
    ) -> OAuthToken:
        # Tek kullanimlik kod: degisim sonrasi sil (RFC 6749 §4.1.2 tekrar kullanimi onle).
        self._codes.pop(authorization_code.code, None)
        return await self._issue_tokens(
            client_id=client.client_id or "",
            scopes=authorization_code.scopes,
            resource=authorization_code.resource,
        )

    # /token (yenileme) ---------------------------------------------------

    async def load_refresh_token(
        self, client: OAuthClientInformationFull, refresh_token: str
    ) -> RefreshToken | None:
        rt = self._refresh_tokens.get(refresh_token)
        if rt is None or rt.client_id != client.client_id:
            return None
        return rt

    async def exchange_refresh_token(
        self,
        client: OAuthClientInformationFull,
        refresh_token: RefreshToken,
        scopes: list[str],
    ) -> OAuthToken:
        # Rotate: eski refresh token'i iptal et, yenilerini ver.
        self._refresh_tokens.pop(refresh_token.token, None)
        return await self._issue_tokens(
            client_id=client.client_id or "",
            scopes=scopes or refresh_token.scopes,
            resource=None,
        )

    # Access token dogrulama (/mcp Bearer auth) ---------------------------

    async def load_access_token(self, token: str) -> AccessToken | None:
        at = self._access_tokens.get(token)
        if at is None:
            return None
        if at.expires_at is not None and at.expires_at < time.time():
            # Sure dolmus: temizle ve gecersiz kabul et.
            self._revoke_access(token)
            return None
        return at

    async def revoke_token(self, token: AccessToken | RefreshToken) -> None:
        """Access veya refresh token'i iptal eder; bagli olani da siler."""
        if isinstance(token, AccessToken):
            self._revoke_access(token.token)
        else:
            # Refresh token verildiyse: eslesen access token'lari da iptal et.
            self._refresh_tokens.pop(token.token, None)
            linked = [at for at, rt in self._access_to_refresh.items() if rt == token.token]
            for at in linked:
                self._revoke_access(at)

    # -- Yardimcilar -------------------------------------------------------

    def _revoke_access(self, access_token: str) -> None:
        self._access_tokens.pop(access_token, None)
        self._access_to_refresh.pop(access_token, None)

    async def _issue_tokens(
        self, client_id: str, scopes: list[str], resource: str | None
    ) -> OAuthToken:
        access_token = secrets.token_urlsafe(32)
        refresh_token = secrets.token_urlsafe(32)
        now = int(time.time())
        self._access_tokens[access_token] = AccessToken(
            token=access_token,
            client_id=client_id,
            scopes=scopes,
            expires_at=now + _ACCESS_TOKEN_TTL,
            resource=resource,
        )
        self._refresh_tokens[refresh_token] = RefreshToken(
            token=refresh_token,
            client_id=client_id,
            scopes=scopes,
            expires_at=now + _REFRESH_TOKEN_TTL,
        )
        self._access_to_refresh[access_token] = refresh_token
        return OAuthToken(
            access_token=access_token,
            token_type="Bearer",
            expires_in=_ACCESS_TOKEN_TTL,
            scope=" ".join(scopes) if scopes else None,
            refresh_token=refresh_token,
        )


class OAuthOrStaticTokenVerifier(TokenVerifier):
    """Oncelikle OAuth access token'ini dener; yoksa statik `MCP_AUTH_TOKEN`.

    ChatGPT OAuth ile aldigi access token'i gonderir. Mevcut statik-bearer
    istemciler (Claude Desktop/Cline) `MCP_AUTH_TOKEN` ile baglanmaya devam
    eder. Statik token yapilandirilmamissa sadece OAuth dogrulanir.
    """

    def __init__(
        self,
        provider: InMemoryOAuthProvider,
        static_token: str | None = None,
    ) -> None:
        self._provider = provider
        self._static = static_token.encode("utf-8") if static_token else None

    async def verify_token(self, token: str) -> AccessToken | None:
        if token:
            access = await self._provider.load_access_token(token)
            if access is not None:
                return access
            # Statik token fallback (sabit-zamanli karsilastirma).
            if self._static is not None:
                candidate = token.encode("utf-8")
                if hmac.compare_digest(candidate, self._static):
                    return AccessToken(
                        token=token,
                        client_id="static-bearer",
                        scopes=[],
                    )
        return None


__all__ = ["InMemoryOAuthProvider", "OAuthOrStaticTokenVerifier"]
