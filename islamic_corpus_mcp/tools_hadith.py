# -*- coding: utf-8 -*-
"""
tools_hadith.py — Hadis ile ilgili MCP araclari.

Araclar:
  * list_hadith_books     — 9 hadis kitabinin listesi
  * fetch_hadith          — kitap + hadis no ile getir
  * search_hadith         — FULLTEXT Arapca/Ingilizce arama
  * list_hadith_by_chapter — bir bolumdeki tum hadisler
"""

from __future__ import annotations

import aiomysql

from .db import get_pool
from .models import HadithBookInfo, HadithResult, HadithSearchResult

DEFAULT_LIMIT = 20
MAX_LIMIT = 100


async def list_hadith_books() -> list[HadithBookInfo]:
    """Hadis kitaplarinin listesini dondurur."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.cursor(aiomysql.DictCursor) as cur:
            await cur.execute(
                "SELECT id, slug, name_ar, name_en FROM hadith_book ORDER BY id"
            )
            rows = await cur.fetchall()

    return [
        HadithBookInfo(
            id=r["id"],
            slug=r.get("slug"),
            name_ar=r.get("name_ar"),
            name_en=r.get("name_en"),
        )
        for r in rows
    ]


async def fetch_hadith(book_id: int, number: int) -> HadithResult | None:
    """Belirli bir hadisi kitap ID ve hadis numarasi ile getirir.

    Args:
        book_id: Hadis kitabi ID (1-9)
        number: Kitap ici hadis numarasi
    """
    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.cursor(aiomysql.DictCursor) as cur:
            await cur.execute(
                "SELECT h.id, h.book_id, h.number, h.text_ar, h.text_en, "
                "hb.slug AS book_slug, hb.name_en AS book_name_en "
                "FROM hadith h "
                "JOIN hadith_book hb ON h.book_id = hb.id "
                "WHERE h.book_id = %s AND h.number = %s",
                (book_id, number),
            )
            row = await cur.fetchone()

    if row is None:
        return None

    return HadithResult(
        id=row["id"],
        book_id=row["book_id"],
        book_slug=row.get("book_slug"),
        book_name_en=row.get("book_name_en"),
        number=row.get("number"),
        text_ar=row.get("text_ar"),
        text_en=row.get("text_en"),
    )


async def search_hadith(
    query: str,
    *,
    lang: str = "ar",
    book_id: int | None = None,
    limit: int = DEFAULT_LIMIT,
    offset: int = 0,
) -> HadithSearchResult:
    """Hadis metinlerinde FULLTEXT arama yapar.

    Args:
        query: Arama sorgusu (Arapca veya Ingilizce)
        lang: "ar" (Arapca) veya "en" (Ingilizce)
        book_id: Kitap filtresi (orn: 1 = Buhari)
        limit: Sayfalama limiti (max 100)
        offset: Sayfalama offseti
    """
    limit = min(limit, MAX_LIMIT)

    if lang not in ("ar", "en"):
        raise ValueError(
            f"Gecersiz lang={lang!r}. 'ar' (Arapca) veya 'en' (Ingilizce) olmali."
        )

    # FULLTEXT kolonu sec
    ft_col = "h.text_ar" if lang == "ar" else "h.text_en"

    conditions = [f"MATCH({ft_col}) AGAINST(%s IN BOOLEAN MODE)"]
    params: list = [query]

    if book_id is not None:
        conditions.append("h.book_id = %s")
        params.append(book_id)

    params.extend([limit, offset])

    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.cursor(aiomysql.DictCursor) as cur:
            await cur.execute(
                f"SELECT COUNT(*) OVER() AS _total, "
                f"h.id, h.book_id, h.number, h.text_ar, h.text_en, "
                f"hb.slug AS book_slug, hb.name_en AS book_name_en "
                f"FROM hadith h "
                f"JOIN hadith_book hb ON h.book_id = hb.id "
                f"WHERE {' AND '.join(conditions)} "
                f"ORDER BY h.book_id, h.number "
                f"LIMIT %s OFFSET %s",
                params,
            )
            rows = await cur.fetchall()
            total = rows[0]["_total"] if rows else 0

    results = [
        HadithResult(
            id=r["id"],
            book_id=r["book_id"],
            book_slug=r.get("book_slug"),
            book_name_en=r.get("book_name_en"),
            number=r.get("number"),
            text_ar=r.get("text_ar"),
            text_en=r.get("text_en"),
        )
        for r in rows
    ]

    return HadithSearchResult(
        total=total,
        hadiths=results,
    )


async def list_hadith_by_chapter(
    book_id: int,
    chapter_id: int,
    *,
    limit: int = DEFAULT_LIMIT,
    offset: int = 0,
) -> HadithSearchResult:
    """Bir bolumdeki tum hadisleri listeler.

    Args:
        book_id: Hadis kitabi ID
        chapter_id: Bolum numarasi
        limit: Sayfalama limiti
        offset: Sayfalama offseti
    """
    limit = min(limit, MAX_LIMIT)

    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.cursor(aiomysql.DictCursor) as cur:
            await cur.execute(
                "SELECT COUNT(*) OVER() AS _total, "
                "h.id, h.book_id, h.number, h.text_ar, h.text_en, "
                "hb.slug AS book_slug, hb.name_en AS book_name_en "
                "FROM hadith h "
                "JOIN hadith_book hb ON h.book_id = hb.id "
                "WHERE h.book_id = %s AND h.chapter_id = %s "
                "ORDER BY h.number "
                "LIMIT %s OFFSET %s",
                (book_id, chapter_id, limit, offset),
            )
            rows = await cur.fetchall()
            total = rows[0]["_total"] if rows else 0

    results = [
        HadithResult(
            id=r["id"],
            book_id=r["book_id"],
            book_slug=r.get("book_slug"),
            book_name_en=r.get("book_name_en"),
            number=r.get("number"),
            text_ar=r.get("text_ar"),
            text_en=r.get("text_en"),
        )
        for r in rows
    ]

    return HadithSearchResult(
        total=total,
        hadiths=results,
    )
