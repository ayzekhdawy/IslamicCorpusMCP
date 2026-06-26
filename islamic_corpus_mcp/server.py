# -*- coding: utf-8 -*-
"""
server.py — Islamic Corpus MCP Sunucusu.

FastMCP ile Kur'an, tefsir ve hadis sorgulama araclari sunar. Açık kaynak,
çok kullanıcılı SSE/streamable-http uzak server olarak paylasilacak.

Calistirma (transport secimi):
  python -m islamic_corpus_mcp.server           (stdio — Claude Desktop, auth yok)
  MCP_PUBLIC_URL=https://... python -m islamic_corpus_mcp.server --http    (streamable-http — onerilen, ChatGPT)

Guvenlik (uzak transport):
  * MCP_PUBLIC_URL — public Railway domaini (ZORUNLU; OAuth issuer/resource icin).
    ChatGPT statik bearer GONDEREMEZ; gercek OAuth 2.1 akisi ister. Bu URL olmadan
    sahte/erisilemez issuer ile "We couldn't connect your account" hatasi alinir.
  * MCP_AUTH_TOKEN — opsiyonel statik Bearer (Claude Desktop/Cline fallback).
    Ayarliysa OAuth access token + statik token birlikte kabul edilir.
  * MCP_CORS_ORIGINS — virgulle ayrilmis izinli origin'ler (bos = deny-all).
  * MCP_RATE_LIMIT_REQUESTS / MCP_RATE_LIMIT_WINDOW — IP bazli rate limit.
  * TLS — reverse-proxy (Caddy/nginx) ile saglanmali (--https/self-signed kaldirildi).
  * DB — READ-ONLY kullanici (islam_readonly) öner; root ile uyarı verilir.

Ortam degiskenleri (DB):
  ISLAM_DB_HOST  — MySQL sunucu (default: 127.0.0.1)
  ISLAM_DB_PORT  — MySQL port (default: 3306)
  ISLAM_DB_USER  — MySQL kullanici (default: islam_readonly)
  ISLAM_DB_PASS  — MySQL sifre (default: bos)
  ISLAM_DB_NAME  — MySQL veritabani (default: islam_corpus)
  FASTMCP_HOST / FASTMCP_PORT — uzak transport varsayilan host/port.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from mcp.server.fastmcp import FastMCP

# Pydantic Field kislari — tool wrapper'larda girdi dogrulama.
from pydantic import Field

from .auth import load_auth_token
from .cors import add_cors_middleware, parse_cors_origins
from .db import close_pool, get_pool
from .prompts import COMPARE_TAFSIRS, HADITH_ANALYSIS, STUDY_AYAH, SURAH_OVERVIEW
from .ratelimit import add_rate_limit_middleware
from .tools_hadith import (
    fetch_hadith,
    list_hadith_books,
    list_hadith_by_chapter,
    search_hadith,
)

# NOTE: Meta araclari alias ile import edilir. Aksi halde ayni isimli tool
# wrapper fonksiyonlari bu importlari golgeler ve cagrim sonsuz recursion'a
# donusur (latent bug — auth/validation fazinda duzeltildi).
from .tools_meta import get_db_stats as _get_db_stats
from .tools_meta import normalize_arabic as _normalize_arabic
from .tools_meta import resolve_surah as _resolve_surah
from .tools_quran import (
    fetch_ayah,
    fetch_ayah_range,
    get_surah_info,
    list_surahs,
    search_quran,
)
from .tools_tafsir import (
    fetch_tafsir,
    list_tafsir_books,
    list_tafsir_unmatched,
    search_tafsir,
)

# ---------------------------------------------------------------------------
# Yasam dongusu — baglanti havuzunu baslat ve kapat
# ---------------------------------------------------------------------------


@asynccontextmanager
async def app_lifespan(server: FastMCP) -> AsyncIterator[dict]:
    """MCP sunucusu yasam dongusu: baglanti havuzunu baslatir ve kapatir."""
    pool = await get_pool()
    try:
        yield {"pool": pool}
    finally:
        await close_pool()


# ---------------------------------------------------------------------------
# FastMCP sunucu ornegi
# ---------------------------------------------------------------------------

mcp = FastMCP(
    "islamic-corpus",
    instructions="Islamic Text Corpus — Kur'an, Tefsir ve Hadis sorgu katmani. Ayet, tefsir ve hadis sorgulamak icin araclari kullanin. Anti-hallusinasyon icin her zaman araclardan veri getirin, uydurmayin.",
    lifespan=app_lifespan,
)


# ===========================================================================
# KUR'AN ARAÇLARI
# ===========================================================================


@mcp.tool()
async def quran_list_surahs() -> list[dict]:
    """114 surenin tam listesini dondurur (id, ad, tur, ayet sayisi)."""
    result = await list_surahs()
    return [r.model_dump() for r in result]


@mcp.tool()
async def quran_fetch_ayah(
    surah_id: int = Field(ge=1, le=114, description="Sure numarasi (1-114)"),
    ayah_no: int = Field(ge=1, description="Sure ici ayet numarasi"),
) -> dict | None:
    """Belirli bir Kur'an ayetini getirir.

    Args:
        surah_id: Sure numarasi (1-114). Ornegin 2 = Bakara.
        ayah_no: Sure ici ayet numarasi. Ornegin 255 = Ayetu'l-Kursi.
    """
    result = await fetch_ayah(surah_id, ayah_no)
    return result.model_dump() if result else None


@mcp.tool()
async def quran_fetch_ayah_range(
    surah_id: int = Field(ge=1, le=114, description="Sure numarasi (1-114)"),
    start: int = Field(ge=1, description="Baslangic ayet numarasi (dahil)"),
    end: int = Field(ge=1, description="Bitis ayet numarasi (dahil)"),
) -> dict:
    """Bir suredeki ayet araligini getirir.

    Args:
        surah_id: Sure numarasi (1-114).
        start: Baslangic ayet numarasi (dahil).
        end: Bitis ayet numarasi (dahil). Ornegin 2:255-260 icin start=255, end=260.
    """
    result = await fetch_ayah_range(surah_id, start, end)
    return result.model_dump()


@mcp.tool()
async def quran_search(
    query: str = Field(min_length=1, max_length=500, description="Arapca arama sorgusu"),
    surah_id: int | None = Field(default=None, ge=1, le=114, description="Opsiyonel sure filtresi"),
    mode: str = Field(default="normalized", description='"normalized" veya "uthmani"'),
    limit: int = Field(default=20, ge=1, le=100),
    offset: int = Field(default=0, ge=0),
) -> dict:
    """Kur'an ayetlerinde arama yapar.

    Varsayilan "normalized" modu Arapca girdiyi S2 normalize edip text_normalized
    sutununda arar — diakritik farklarini goz arar eder. "uthmani" modu ham Arapca
    girdiyi text_uthmani sutununda arar (Osmani imla ile hassas).

    Args:
        query: Arapca arama sorgusu. Ornegin "الحمد لله".
        surah_id: Opsiyonel — sadece bu surede ara.
        mode: "normalized" (default) veya "uthmani".
        limit: Sonuc limiti (max 100, default 20).
        offset: Sayfalama offseti.
    """
    result = await search_quran(query, surah_id=surah_id, mode=mode, limit=limit, offset=offset)
    return result.model_dump()


@mcp.tool()
async def quran_get_surah_info(
    surah_id: int = Field(ge=1, le=114, description="Sure numarasi (1-114)"),
) -> dict | None:
    """Sure detayini ve ayet listesini getirir.

    Args:
        surah_id: Sure numarasi (1-114).
    """
    return await get_surah_info(surah_id)


# ===========================================================================
# TEFSIR ARAÇLARI
# ===========================================================================


@mcp.tool()
async def tafsir_fetch(
    surah_id: int = Field(ge=1, le=114, description="Sure numarasi (1-114)"),
    ayah_no: int = Field(ge=1, description="Ayet numarasi"),
    source_book: str | None = Field(
        default=None, description='Tefsir kitabi filtresi (orn: "ibn_kathir")'
    ),
    match_status: str | None = Field(
        default=None,
        description='"matched" | "fuzzy" | "unmatched". Default: matched + fuzzy.',
    ),
    limit: int = Field(default=20, ge=1, le=100),
    offset: int = Field(default=0, ge=0),
) -> list[dict]:
    """Bir ayetin tefsirlerini getirir.

    Args:
        surah_id: Sure numarasi (1-114).
        ayah_no: Ayet numarasi.
        source_book: Opsiyonel — tefsir kitabi filtresi (orn: "ibn_kathir").
        match_status: Opsiyonel — eslesme durumu ("matched", "fuzzy", "unmatched").
                      Default: sadece matched ve fuzzy.
        limit: Sonuc limiti (max 100).
        offset: Sayfalama offseti.
    """
    result = await fetch_tafsir(
        surah_id,
        ayah_no,
        source_book=source_book,
        match_status=match_status,
        limit=limit,
        offset=offset,
    )
    return [r.model_dump() for r in result]


@mcp.tool()
async def tafsir_search(
    query: str = Field(min_length=1, max_length=500, description="Arama sorgusu"),
    source_book: str | None = Field(default=None, description="Tefsir kitabi filtresi"),
    match_status: str | None = Field(default=None, description='"matched" | "fuzzy" | "unmatched"'),
    limit: int = Field(default=20, ge=1, le=100),
    offset: int = Field(default=0, ge=0),
) -> dict:
    """Tefsir iceriklerinde FULLTEXT arama yapar.

    Arapca kelimelerle tefsir metinlerinde arama yapilabilir.

    Args:
        query: Arama sorgusu (Arapca veya Ingilizce).
        source_book: Opsiyonel — tefsir kitabi filtresi.
        match_status: Opsiyonel — eslesme durumu filtresi.
        limit: Sonuc limiti (max 100).
        offset: Sayfalama offseti.
    """
    return await search_tafsir(
        query,
        source_book=source_book,
        match_status=match_status,
        limit=limit,
        offset=offset,
    )


@mcp.tool()
async def tafsir_list_books() -> list[dict]:
    """Tefsir kitaplarinin listesini ve istatistiklerini dondurur."""
    result = await list_tafsir_books()
    return [r.model_dump() for r in result]


@mcp.tool()
async def tafsir_list_unmatched(
    source_book: str | None = Field(default=None, description="Tefsir kitabi filtresi"),
    reason: str | None = Field(
        default=None, description='Eslesmeme nedeni (orn: "surah_not_found")'
    ),
    limit: int = Field(default=20, ge=1, le=100),
    offset: int = Field(default=0, ge=0),
) -> dict:
    """Eslesmeyen tefsir kayitlarini listeler.

    Args:
        source_book: Opsiyonel — tefsir kitabi filtresi.
        reason: Opsiyonel — eslesmeme nedeni ("surah_not_found", "fuzzy_no_match").
        limit: Sonuc limiti (max 100).
        offset: Sayfalama offseti.
    """
    return await list_tafsir_unmatched(
        source_book=source_book,
        reason=reason,
        limit=limit,
        offset=offset,
    )


# ===========================================================================
# HADIS ARAÇLARI
# ===========================================================================


@mcp.tool()
async def hadith_list_books() -> list[dict]:
    """Kutub-i Tis'a hadis kitaplarinin listesini dondurur."""
    result = await list_hadith_books()
    return [r.model_dump() for r in result]


@mcp.tool()
async def hadith_fetch(
    book_id: int = Field(ge=1, le=9, description="Hadis kitabi ID (1-9). 1=Buhari"),
    number: int = Field(ge=1, description="Kitap ici hadis numarasi"),
) -> dict | None:
    """Belirli bir hadisi kitap ID ve hadis numarasi ile getirir.

    Args:
        book_id: Hadis kitabi ID (1-9). Ornegin 1 = Buhari.
        number: Kitap ici hadis numarasi.
    """
    result = await fetch_hadith(book_id, number)
    return result.model_dump() if result else None


@mcp.tool()
async def hadith_search(
    query: str = Field(min_length=1, max_length=500, description="Arama sorgusu"),
    lang: str = Field(default="ar", description='"ar" (Arapca) veya "en" (Ingilizce)'),
    book_id: int | None = Field(default=None, ge=1, le=9, description="Kitap filtresi"),
    limit: int = Field(default=20, ge=1, le=100),
    offset: int = Field(default=0, ge=0),
) -> dict:
    """Hadis metinlerinde FULLTEXT arama yapar.

    Args:
        query: Arama sorgusu (Arapca veya Ingilizce).
        lang: Dil — "ar" (Arapca) veya "en" (Ingilizce). Default: "ar".
        book_id: Opsiyonel — kitap filtresi.
        limit: Sonuc limiti (max 100).
        offset: Sayfalama offseti.
    """
    result = await search_hadith(
        query,
        lang=lang,
        book_id=book_id,
        limit=limit,
        offset=offset,
    )
    return result.model_dump()


@mcp.tool()
async def hadith_list_by_chapter(
    book_id: int = Field(ge=1, le=9, description="Hadis kitabi ID (1-9)"),
    chapter_id: int = Field(ge=1, description="Bolum numarasi"),
    limit: int = Field(default=20, ge=1, le=100),
    offset: int = Field(default=0, ge=0),
) -> dict:
    """Bir bolumdeki tum hadisleri listeler.

    Args:
        book_id: Hadis kitabi ID.
        chapter_id: Bolum numarasi.
        limit: Sonuc limiti (max 100).
        offset: Sayfalama offseti.
    """
    result = await list_hadith_by_chapter(
        book_id,
        chapter_id,
        limit=limit,
        offset=offset,
    )
    return result.model_dump()


# ===========================================================================
# META ARAÇLARI
# ===========================================================================


@mcp.tool()
async def resolve_surah(
    name: str = Field(min_length=1, max_length=100, description="Sure adi (ar/tr/en)"),
) -> dict | None:
    """Sure adini surah_id'ye cozumler.

    Arapca, Turkce veya Ingilizce sure adi verilebilir.
    Ornegin: "Bakara", "الفاتحة", "Al-Fatihah".

    Args:
        name: Sure adi.
    """
    result = await _resolve_surah(name)
    return result.model_dump() if result else None


@mcp.tool()
async def normalize_arabic(
    text: str = Field(min_length=1, max_length=2000, description="Normalize edilecek Arapca metin"),
) -> dict:
    """Arapca metin normalizasyonu yapar (S2 agresif).

    Hareke kaldirma, harf normalizasyonu ve elif silme islemleri uygular.

    Args:
        text: Normalize edilecek Arapca metin.
    """
    result = await _normalize_arabic(text)
    return result.model_dump()


@mcp.tool()
async def get_db_stats() -> dict:
    """Veritabani istatistiklerini dondurur (satir sayilari, eslesme oranlari)."""
    result = await _get_db_stats()
    return result.model_dump()


# ===========================================================================
# KAYNAKLAR (Resources)
# ===========================================================================


@mcp.resource("quran://schema")
async def resource_schema() -> str:
    """Veritabani semasini dondurur."""
    return json.dumps(
        {
            "tables": {
                "quran_surah": {
                    "description": "114 kanonik sure",
                    "columns": ["id", "name_ar", "name_tr", "name_en", "type", "ayah_count"],
                    "primary_key": "id",
                },
                "quran_ayah": {
                    "description": "6236 kanonik ayet (S2 normalize)",
                    "columns": ["id", "surah_id", "ayah_no", "text_uthmani", "text_normalized"],
                    "primary_key": "id",
                    "unique_key": "(surah_id, ayah_no)",
                },
                "quran_translation": {
                    "description": "Ayet cevirileri (bu fazda bos)",
                    "columns": ["id", "surah_id", "ayah_no", "lang", "source", "text"],
                },
                "surah_name_alias": {
                    "description": "Sure adi lookup (normalize edilmis adlar)",
                    "columns": ["id", "surah_id", "name_variant", "name_normalized", "source"],
                },
                "tafsir": {
                    "description": "218530 tefsir kaydi (%98.64 eslesme)",
                    "columns": [
                        "id",
                        "surah_id",
                        "ayah_no",
                        "source_book",
                        "text",
                        "match_status",
                        "confidence",
                    ],
                },
                "tafsir_unmatched_raw": {
                    "description": "2967 eslesmeyen tefsir kaydi",
                    "columns": [
                        "id",
                        "tafsir_id",
                        "raw_surah_name_ar",
                        "raw_ayah_text",
                        "normalized_surah",
                        "source_book",
                        "reason",
                    ],
                },
                "hadith_book": {
                    "description": "9 hadis kitabi (Kutub-i Tis'a)",
                    "columns": ["id", "slug", "name_ar", "name_en"],
                },
                "hadith": {
                    "description": "40943 hadis kaydi",
                    "columns": [
                        "id",
                        "book_id",
                        "chapter_id",
                        "number",
                        "text_ar",
                        "text_en",
                        "text_tr",
                        "grade",
                    ],
                },
            },
        },
        ensure_ascii=False,
        indent=2,
    )


@mcp.resource("quran://surahs")
async def resource_surahs() -> str:
    """114 surenin tam listesini JSON olarak dondurur."""
    result = await list_surahs()
    return json.dumps([r.model_dump() for r in result], ensure_ascii=False)


@mcp.resource("quran://stats")
async def resource_stats() -> str:
    """Veritabani istatistiklerini JSON olarak dondurur."""
    result = await get_db_stats()
    return json.dumps(result.model_dump(), ensure_ascii=False)


@mcp.resource("quran://tafsir-books")
async def resource_tafsir_books() -> str:
    """Tefsir kitaplarinin listesini JSON olarak dondurur."""
    result = await list_tafsir_books()
    return json.dumps([r.model_dump() for r in result], ensure_ascii=False)


# ===========================================================================
# PROMPT'LAR
# ===========================================================================


@mcp.prompt(title="Study Ayah")
def prompt_study_ayah(surah_id: int, ayah_no: int) -> str:
    """Bir Kur'an ayetini derinlemesine inceleme calismasi."""
    return STUDY_AYAH.format(surah_id=surah_id, ayah_no=ayah_no)


@mcp.prompt(title="Compare Tafsirs")
def prompt_compare_tafsirs(surah_id: int, ayah_no: int) -> str:
    """Bir ayetin farkli tefsir kaynaklarindaki yorumlarini karsilastirma."""
    return COMPARE_TAFSIRS.format(surah_id=surah_id, ayah_no=ayah_no)


@mcp.prompt(title="Surah Overview")
def prompt_surah_overview(surah_id: int) -> str:
    """Bir Kur'an suresinin genel bakisi."""
    return SURAH_OVERVIEW.format(surah_id=surah_id)


@mcp.prompt(title="Hadith Analysis")
def prompt_hadith_analysis(book_id: int, number: int) -> str:
    """Bir hadisi bulma ve analiz etme."""
    return HADITH_ANALYSIS.format(book_id=book_id, number=number)


# ===========================================================================
# GIRIS NOKTASI
# ===========================================================================


def _remote_app(transport: str, host: str, port: int):
    """Uzak transport (sse/streamable-http) icin ASGI app olusturur.

    Guvenlik katmanlari sirasi:
      1. FastMCP app (auth: OAuth 2.1 provider + Bearer token dogrulama)
      2. CORS middleware (deny-all varsayilan)
      3. Rate-limit middleware (IP bazli token-bucket)

    Auth, FastMCP app olustururken (sse_app/streamable_http_app) settings.auth,
    _auth_server_provider ve _token_verifier attribute'larini okuyarak
    BearerAuthBackend + RequireAuthMiddleware + OAuth route'larini (/authorize,
    /token, /register, /revoke, /.well-known/*) baglar. stdio'da auth yok.

    ChatGPT NOTU: ChatGPT connector'u statik bearer GONDEREMEZ; gercek OAuth 2.1
    akisi ister. Bu yuzden issuer_url/resource_server_url PUBLIC domain
    (MCP_PUBLIC_URL) olmalidir — sahte issuer ChatGPT 'Sign in' akisini bozar
    ("We couldn't connect your account"). MCP_AUTH_TOKEN opsiyonel: ayarliysa
    mevcut statik-bearer istemciler (Claude Desktop/Cline) calismaya devam eder.
    """
    public_url = os.getenv("MCP_PUBLIC_URL", "").strip().rstrip("/")
    if not public_url:
        print(
            "HATA: Uzak transport icin MCP_PUBLIC_URL (public Railway domaini) ayarli olmali.\n"
            "  Orn: export MCP_PUBLIC_URL=https://mcp.example.com\n"
            "ChatGPT OAuth akisi sahte/erisilemez issuer ile basarisiz olur.",
            file=sys.stderr,
        )
        sys.exit(1)

    # Statik token artik OPSIYONEL (mevcut istemciler icin fallback). ChatGPT
    # OAuth yoluyla baglanir; statik token yoksa sadece OAuth dogrulanir.
    static_token = load_auth_token()

    from mcp.server.auth.settings import (
        AuthSettings,
        ClientRegistrationOptions,
        RevocationOptions,
    )
    from mcp.server.transport_security import TransportSecuritySettings
    from pydantic import AnyHttpUrl

    from .oauth_provider import InMemoryOAuthProvider, OAuthOrStaticTokenVerifier

    provider = InMemoryOAuthProvider()

    # OAuth 2.1 yetki sunucusu + korumali kaynak metadatasini public URL'e bagla.
    # Dinamik istemci kaydi + token iptali acik (ChatGPT icin gerekli).
    mcp.settings.auth = AuthSettings(
        issuer_url=AnyHttpUrl(public_url),
        resource_server_url=AnyHttpUrl(public_url),
        client_registration_options=ClientRegistrationOptions(enabled=True),
        revocation_options=RevocationOptions(enabled=True),
    )
    mcp._auth_server_provider = provider
    # /mcp Bearer dogrulamasi: once OAuth access token, sonra statik token.
    mcp._token_verifier = OAuthOrStaticTokenVerifier(provider, static_token)

    # DNS-rebinding / Host header korumasi. SDK varsayilaninda yalnizca
    # localhost'a izin verir; reverse-proxy (Railway/Caddy/fly) arkasinda
    # public domain reddedilir ("Invalid Host header" 421). Proxy, host
    # routing'ini zaten dogruladigi icin rebinding korumasi varsayilan KAPALI.
    # Ilkel bir sunucu (proxy yok, dogrudan disa acik) kullananlar
    # MCP_ALLOWED_HOSTS ile whitelist acabilir (rebinding ON).
    custom_hosts = os.getenv("MCP_ALLOWED_HOSTS", "").strip()
    if custom_hosts:
        host_list = [h.strip() for h in custom_hosts.split(",") if h.strip()]
        normalized = [h if ":" in h else h + ":*" for h in host_list]
        mcp.settings.transport_security = TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=normalized,
        )
    else:
        # Reverse-proxy arkasi (Railway/fly/Caddy/nginx): host routing proxy'de.
        mcp.settings.transport_security = TransportSecuritySettings(
            enable_dns_rebinding_protection=False,
        )

    # Host/port ayarla.
    mcp.settings.host = host
    mcp.settings.port = port

    if transport == "sse":
        app = mcp.sse_app()
    else:
        app = mcp.streamable_http_app()

    # Guvenlik middleware'leri — sirayla sar.
    app = add_cors_middleware(app)
    app = add_rate_limit_middleware(app)
    return app


def main() -> None:
    """MCP sunucusunu baslatir.

    Transport secimi:
      stdio (default)         — Claude Desktop / yerel istemciler (auth yok)
      --sse                   — SSE transport (/sse + /messages/) — eski MCP istemcileri
      --http                  — streamable-http (/mcp) — onerilen modern remote transport

    Uzak transport'lar (sse/http) MCP_AUTH_TOKEN gerektirir; yoksa exit(1).
    TLS: reverse-proxy (Caddy/nginx) ile saglanmali — --https/self-signed kaldirildi.
    """
    default_host = os.getenv("FASTMCP_HOST", "0.0.0.0")
    default_port = int(os.getenv("FASTMCP_PORT", "8080"))

    parser = argparse.ArgumentParser(description="Islamic Corpus MCP Server")
    parser.add_argument(
        "--sse",
        action="store_true",
        help="SSE transport kullan (/sse + /messages/). Remote — MCP_AUTH_TOKEN gerekli.",
    )
    parser.add_argument(
        "--http",
        action="store_true",
        help="streamable-http transport kullan (/mcp). Remote — MCP_AUTH_TOKEN gerekli.",
    )
    parser.add_argument(
        "--host",
        default=default_host,
        help=f"Remote host (default: {default_host}). FASTMCP_HOST env.",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=default_port,
        help=f"Remote port (default: {default_port}). FASTMCP_PORT env.",
    )
    args = parser.parse_args()

    remote = args.sse or args.http

    if remote:
        transport = "sse" if args.sse else "streamable-http"
        app = _remote_app(transport, args.host, args.port)

        endpoint_path = "/sse" if args.sse else "/mcp"
        scheme = "https"  # reverse-proxy arkasi; README'de Caddy ornegi.
        public_url = os.getenv("MCP_PUBLIC_URL", "").strip().rstrip("/")
        print(f"Islamic Corpus MCP — {transport} transport")
        print(f"  Endpoint: {scheme}://{args.host}:{args.port}{endpoint_path}")
        print(f"  Public:  {public_url or '(MCP_PUBLIC_URL AYARLI DEGIL!)'}")
        print("  Auth: OAuth 2.1 (ChatGPT) + opsiyonel statik Bearer (MCP_AUTH_TOKEN)")
        print(f"  CORS: {parse_cors_origins() or 'deny-all (MCP_CORS_ORIGINS bos)'}")
        print("  Not: TLS icin reverse-proxy (Caddy/nginx) kullanin.")
        if not args.http:
            print(
                "  UYARI: ChatGPT streamable-http (--http) gerektirir; --sse sadece eski istemciler."
            )

        import uvicorn

        uvicorn.run(app, host=args.host, port=args.port)
    else:
        # stdio — yerel, auth yok.
        mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
