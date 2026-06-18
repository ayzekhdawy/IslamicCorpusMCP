# -*- coding: utf-8 -*-
"""
tools_meta.py — Meta araclari (sure cozumleme, normalizasyon, istatistik).

Araclar:
  * resolve_surah    — sure adini surah_id'ye cozumler
  * normalize_arabic — Arapca metin normalizasyonu (S2)
  * get_db_stats     — veritabani istatistikleri
"""

from __future__ import annotations

import aiomysql

from .db import get_pool
from .models import DatabaseStats, NormalizationResult, SurahResolution
from .normalize import normalize_ayah_key, normalize_surah_name, normalize_text


async def resolve_surah(name: str) -> SurahResolution | None:
    """Sure adini surah_id'ye cozumler.

    Arapca, Turkce veya Ingilizce sure adi verilir.
    Oncelikle surah_name_alias tablosunda normalize edilmis adla arar,
    sonra quran_surah tablosunda name_ar, name_tr, name_en ile dener.

    Args:
        name: Sure adi (orn: "Bakara", "الفاتحة", "Al-Fatihah")
    """
    norm_name = normalize_surah_name(name)

    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.cursor(aiomysql.DictCursor) as cur:
            # 1. surah_name_alias tablosunda ara
            await cur.execute(
                "SELECT s.id, s.name_ar, sna.name_variant "
                "FROM surah_name_alias sna "
                "JOIN quran_surah s ON sna.surah_id = s.id "
                "WHERE sna.name_normalized = %s "
                "LIMIT 1",
                (norm_name,),
            )
            row = await cur.fetchone()

            if row:
                return SurahResolution(
                    surah_id=row["id"],
                    surah_name_ar=row["name_ar"],
                    matched_variant=row.get("name_variant"),
                )

            # 2. quran_surah tablosunda direkt adla ara
            await cur.execute(
                "SELECT id, name_ar FROM quran_surah "
                "WHERE name_ar = %s OR name_tr = %s OR name_en = %s "
                "LIMIT 1",
                (name, name, name),
            )
            row = await cur.fetchone()

            if row:
                return SurahResolution(
                    surah_id=row["id"],
                    surah_name_ar=row["name_ar"],
                    matched_variant=name,
                )

            # 3. Normalize edilmis adi quran_surah.name_ar uzerinde dene
            # (bazı adlar alias'ta olmayabilir)
            await cur.execute(
                "SELECT id, name_ar FROM quran_surah "
                "WHERE name_ar = %s LIMIT 1",
                (name,),
            )
            row = await cur.fetchone()

    if row:
        return SurahResolution(
            surah_id=row["id"],
            surah_name_ar=row["name_ar"],
            matched_variant=name,
        )

    return None


async def normalize_arabic(text: str) -> NormalizationResult:
    """Arapca metin normalizasyonu yapar.

    S2 agresif normalizasyon: hareke kaldirma, harf normalizasyonu, elif silme.

    Args:
        text: Normalize edilecek Arapca metin
    """
    return NormalizationResult(
        original=text,
        normalized=normalize_text(text),
        ayah_key=normalize_ayah_key(text),
    )


async def get_db_stats() -> DatabaseStats:
    """Veritabani istatistiklerini dondurur."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.cursor(aiomysql.DictCursor) as cur:
            await cur.execute("SELECT COUNT(*) AS cnt FROM quran_surah")
            surahs = (await cur.fetchone())["cnt"]

            await cur.execute("SELECT COUNT(*) AS cnt FROM quran_ayah")
            ayahs = (await cur.fetchone())["cnt"]

            await cur.execute("SELECT COUNT(*) AS cnt FROM hadith_book")
            hadith_books = (await cur.fetchone())["cnt"]

            await cur.execute("SELECT COUNT(*) AS cnt FROM hadith")
            hadiths = (await cur.fetchone())["cnt"]

            await cur.execute("SELECT COUNT(*) AS cnt FROM tafsir")
            tafsir_entries = (await cur.fetchone())["cnt"]

            await cur.execute(
                "SELECT "
                "SUM(CASE WHEN match_status = 'matched' THEN 1 ELSE 0 END) AS matched, "
                "SUM(CASE WHEN match_status = 'fuzzy' THEN 1 ELSE 0 END) AS fuzzy, "
                "SUM(CASE WHEN match_status = 'unmatched' THEN 1 ELSE 0 END) AS unmatched "
                "FROM tafsir"
            )
            tafsir_row = await cur.fetchone()

            await cur.execute("SELECT COUNT(*) AS cnt FROM quran_translation")
            translations = (await cur.fetchone())["cnt"]

    return DatabaseStats(
        surahs=surahs,
        ayahs=ayahs,
        hadith_books=hadith_books,
        hadiths=hadiths,
        tafsir_entries=tafsir_entries,
        tafsir_matched=tafsir_row["matched"] or 0,
        tafsir_fuzzy=tafsir_row["fuzzy"] or 0,
        tafsir_unmatched=tafsir_row["unmatched"] or 0,
        translations=translations,
    )
