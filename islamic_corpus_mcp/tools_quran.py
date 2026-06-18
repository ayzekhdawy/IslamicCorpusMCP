# -*- coding: utf-8 -*-
"""
tools_quran.py — Kur'an ile ilgili MCP araclari.

Araclar:
  * list_surahs      — 114 surenin listesi
  * fetch_ayah       — belirli ayeti getir (surah_id + ayah_no)
  * fetch_ayah_range — ayet araligi getir
  * search_quran     — FULLTEXT Arapca metin aramasi
  * get_surah_info    — sure detayi + ayet listesi
"""

from __future__ import annotations

import aiomysql

from .db import get_pool
from .models import AyahRangeResult, AyahResult, QuranSearchResult, SurahInfo
from .normalize import normalize_ayah_key

# Varsayilan sayfalama
DEFAULT_LIMIT = 20
MAX_LIMIT = 100


async def list_surahs() -> list[SurahInfo]:
    """114 surenin tam listesini dondurur (id, ad, tur, ayet sayisi)."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.cursor(aiomysql.DictCursor) as cur:
            await cur.execute(
                "SELECT id, name_ar, name_tr, name_en, type, ayah_count "
                "FROM quran_surah ORDER BY id"
            )
            rows = await cur.fetchall()
    return [
        SurahInfo(
            id=r["id"],
            name_ar=r["name_ar"] or "",
            name_tr=r.get("name_tr"),
            name_en=r.get("name_en"),
            type=r.get("type"),
            ayah_count=r.get("ayah_count"),
        )
        for r in rows
    ]


async def fetch_ayah(surah_id: int, ayah_no: int) -> AyahResult | None:
    """Belirli bir ayeti surah_id ve ayah_no ile getirir."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.cursor(aiomysql.DictCursor) as cur:
            await cur.execute(
                "SELECT a.surah_id, a.ayah_no, a.text_uthmani, s.name_ar AS surah_name_ar "
                "FROM quran_ayah a "
                "JOIN quran_surah s ON a.surah_id = s.id "
                "WHERE a.surah_id = %s AND a.ayah_no = %s",
                (surah_id, ayah_no),
            )
            row = await cur.fetchone()
    if row is None:
        return None
    return AyahResult(
        surah_id=row["surah_id"],
        ayah_no=row["ayah_no"],
        text_uthmani=row["text_uthmani"],
        surah_name_ar=row.get("surah_name_ar"),
    )


async def fetch_ayah_range(
    surah_id: int, start: int, end: int
) -> AyahRangeResult:
    """Bir suredeki ayet araligini getirir (ornegin 2:255-260)."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.cursor(aiomysql.DictCursor) as cur:
            # Sure adi
            await cur.execute(
                "SELECT name_ar FROM quran_surah WHERE id = %s", (surah_id,)
            )
            surah_row = await cur.fetchone()

            # Ayet araligi
            await cur.execute(
                "SELECT a.surah_id, a.ayah_no, a.text_uthmani "
                "FROM quran_ayah a "
                "WHERE a.surah_id = %s AND a.ayah_no >= %s AND a.ayah_no <= %s "
                "ORDER BY a.ayah_no",
                (surah_id, start, end),
            )
            rows = await cur.fetchall()

    return AyahRangeResult(
        surah_id=surah_id,
        surah_name_ar=surah_row["name_ar"] if surah_row else None,
        ayahs=[
            AyahResult(
                surah_id=r["surah_id"],
                ayah_no=r["ayah_no"],
                text_uthmani=r["text_uthmani"],
            )
            for r in rows
        ],
    )


async def search_quran(
    query: str,
    *,
    surah_id: int | None = None,
    mode: str = "normalized",
    limit: int = DEFAULT_LIMIT,
    offset: int = 0,
) -> QuranSearchResult:
    """Kur'an ayetlerinde arama yapar.

    Arama modlari:
      - "normalized" (varsayilan): Girdi normalize edilip text_normalized sutununda
        LIKE ile aranir. Hareke/diakritik farklarini goz arar eder, en iyi
        Arapca arama modudur. Arapca kelimelerin kisa olmasi ve FULLTEXT'in
        dusuk token eslesmesi nedeniyle LIKE kullanilir.
      - "uthmani": Ham Arapca girdiyi text_uthmani sutununda FULLTEXT ile arar.
        Osmani imla ile yazilmis metinlerde etkilidir ama diakritiksiz kelimeler
        diakritikli metinleri bulamayabilir.

    Args:
        query: Arama sorgusu (Arapca).
        surah_id: Opsiyonel — sadece bu surede ara.
        mode: "normalized" veya "uthmani".
        limit: Sonuc limiti (max 100).
        offset: Sayfalama offseti.
    """
    limit = min(limit, MAX_LIMIT)
    pool = await get_pool()

    if mode not in ("normalized", "uthmani"):
        raise ValueError(
            f"Gecersiz mode={mode!r}. 'normalized' veya 'uthmani' olmali."
        )

    if mode == "normalized":
        # Normalize mod: S2 agresif normalize edip LIKE ile arama
        # (elif silme ile Osmani/modern imla farklarini nötrler)
        norm_query = normalize_ayah_key(query)
        like_pattern = f"%{norm_query}%"

        async with pool.acquire() as conn:
            async with conn.cursor(aiomysql.DictCursor) as cur:
                if surah_id is not None:
                    await cur.execute(
                        "SELECT COUNT(*) OVER() AS _total, "
                        "a.surah_id, a.ayah_no, a.text_uthmani, "
                        "s.name_ar AS surah_name_ar "
                        "FROM quran_ayah a "
                        "JOIN quran_surah s ON a.surah_id = s.id "
                        "WHERE a.surah_id = %s "
                        "AND a.text_normalized LIKE %s "
                        "ORDER BY a.surah_id, a.ayah_no "
                        "LIMIT %s OFFSET %s",
                        (surah_id, like_pattern, limit, offset),
                    )
                else:
                    await cur.execute(
                        "SELECT COUNT(*) OVER() AS _total, "
                        "a.surah_id, a.ayah_no, a.text_uthmani, "
                        "s.name_ar AS surah_name_ar "
                        "FROM quran_ayah a "
                        "JOIN quran_surah s ON a.surah_id = s.id "
                        "WHERE a.text_normalized LIKE %s "
                        "ORDER BY a.surah_id, a.ayah_no "
                        "LIMIT %s OFFSET %s",
                        (like_pattern, limit, offset),
                    )
                rows = await cur.fetchall()
                total = rows[0]["_total"] if rows else 0
    else:
        # Uthmani mod: FULLTEXT arama
        async with pool.acquire() as conn:
            async with conn.cursor(aiomysql.DictCursor) as cur:
                if surah_id is not None:
                    await cur.execute(
                        "SELECT COUNT(*) OVER() AS _total, "
                        "a.surah_id, a.ayah_no, a.text_uthmani, "
                        "s.name_ar AS surah_name_ar "
                        "FROM quran_ayah a "
                        "JOIN quran_surah s ON a.surah_id = s.id "
                        "WHERE a.surah_id = %s "
                        "AND MATCH(a.text_uthmani) AGAINST(%s IN BOOLEAN MODE) "
                        "ORDER BY a.surah_id, a.ayah_no "
                        "LIMIT %s OFFSET %s",
                        (surah_id, query, limit, offset),
                    )
                else:
                    await cur.execute(
                        "SELECT COUNT(*) OVER() AS _total, "
                        "a.surah_id, a.ayah_no, a.text_uthmani, "
                        "s.name_ar AS surah_name_ar "
                        "FROM quran_ayah a "
                        "JOIN quran_surah s ON a.surah_id = s.id "
                        "WHERE MATCH(a.text_uthmani) AGAINST(%s IN BOOLEAN MODE) "
                        "ORDER BY a.surah_id, a.ayah_no "
                        "LIMIT %s OFFSET %s",
                        (query, limit, offset),
                    )
            rows = await cur.fetchall()
            total = rows[0]["_total"] if rows else 0

    return QuranSearchResult(
        total=total,
        ayahs=[
            AyahResult(
                surah_id=r["surah_id"],
                ayah_no=r["ayah_no"],
                text_uthmani=r["text_uthmani"],
                surah_name_ar=r.get("surah_name_ar"),
            )
            for r in rows
        ],
    )


async def get_surah_info(surah_id: int) -> dict | None:
    """Sure detayini ve ayet listesini getirir."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.cursor(aiomysql.DictCursor) as cur:
            # Sure metaverisi
            await cur.execute(
                "SELECT id, name_ar, name_tr, name_en, type, ayah_count "
                "FROM quran_surah WHERE id = %s",
                (surah_id,),
            )
            surah = await cur.fetchone()
            if surah is None:
                return None

            # Ayet listesi
            await cur.execute(
                "SELECT ayah_no, text_uthmani FROM quran_ayah "
                "WHERE surah_id = %s ORDER BY ayah_no",
                (surah_id,),
            )
            ayahs = await cur.fetchall()

    return {
        "surah": SurahInfo(
            id=surah["id"],
            name_ar=surah["name_ar"],
            name_tr=surah.get("name_tr"),
            name_en=surah.get("name_en"),
            type=surah.get("type"),
            ayah_count=surah.get("ayah_count"),
        ).model_dump(),
        "ayahs": [
            {"ayah_no": a["ayah_no"], "text_uthmani": a["text_uthmani"]}
            for a in ayahs
        ],
    }
