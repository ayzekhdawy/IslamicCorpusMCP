# -*- coding: utf-8 -*-
"""
tools_tafsir.py — Tefsir ile ilgili MCP araclari.

Araclar:
  * fetch_tafsir          — bir ayetin tefsirlerini getir
  * search_tafsir         — FULLTEXT tefsir icerik aramasi
  * list_tafsir_books     — tefsir kitaplarinin listesi
  * list_tafsir_unmatched — eslesmeyen tefsir kayitlari
"""

from __future__ import annotations

import aiomysql

from .db import get_pool
from .models import (
    TafsirBookInfo,
    TafsirResult,
    UnmatchedTafsirResult,
)

DEFAULT_LIMIT = 20
MAX_LIMIT = 100

# Gecerli eslesme durumlari.
_VALID_MATCH_STATUS = {"matched", "fuzzy", "unmatched"}


def _validate_match_status(match_status: str | None) -> None:
    """match_status gecerli kumede mi kontrol eder."""
    if match_status is not None and match_status not in _VALID_MATCH_STATUS:
        raise ValueError(
            f"Gecersiz match_status={match_status!r}. "
            f"Gecerli: {sorted(_VALID_MATCH_STATUS)}."
        )


async def fetch_tafsir(
    surah_id: int,
    ayah_no: int,
    *,
    source_book: str | None = None,
    match_status: str | None = None,
    limit: int = DEFAULT_LIMIT,
    offset: int = 0,
) -> list[TafsirResult]:
    """Bir ayetin tefsirlerini getirir.

    Args:
        surah_id: Sure numarasi (1-114)
        ayah_no: Ayet numarasi
        source_book: Tefsir kitabi filtresi (orn: "ibn_kathir")
        match_status: Eslesme durumu filtresi ("matched", "fuzzy", "unmatched")
        limit: Sayfalama limiti
        offset: Sayfalama offseti
    """
    limit = min(limit, MAX_LIMIT)
    _validate_match_status(match_status)

    conditions = ["t.surah_id = %s", "t.ayah_no = %s"]
    params: list = [surah_id, ayah_no]

    if source_book:
        conditions.append("t.source_book = %s")
        params.append(source_book)

    if match_status:
        conditions.append("t.match_status = %s")
        params.append(match_status)
    else:
        # Varsayilan: sadece eslesenler
        conditions.append("t.match_status IN ('matched', 'fuzzy')")

    params.extend([limit, offset])

    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.cursor(aiomysql.DictCursor) as cur:
            await cur.execute(
                f"SELECT t.id, t.surah_id, t.ayah_no, t.source_book, t.text, "
                f"t.match_status, t.confidence, s.name_ar AS surah_name_ar "
                f"FROM tafsir t "
                f"JOIN quran_surah s ON t.surah_id = s.id "
                f"WHERE {' AND '.join(conditions)} "
                f"ORDER BY t.source_book, t.id "
                f"LIMIT %s OFFSET %s",
                params,
            )
            rows = await cur.fetchall()

    return [
        TafsirResult(
            id=r["id"],
            surah_id=r.get("surah_id"),
            ayah_no=r.get("ayah_no"),
            source_book=r["source_book"],
            text=r["text"],
            match_status=r["match_status"],
            confidence=float(r["confidence"]) if r.get("confidence") else None,
            surah_name_ar=r.get("surah_name_ar"),
        )
        for r in rows
    ]


async def search_tafsir(
    query: str,
    *,
    source_book: str | None = None,
    match_status: str | None = None,
    limit: int = DEFAULT_LIMIT,
    offset: int = 0,
) -> dict:
    """Tefsir iceriklerinde FULLTEXT arama yapar.

    Returns:
        {"total": int, "results": [TafsirResult, ...]}
    """
    limit = min(limit, MAX_LIMIT)
    _validate_match_status(match_status)

    conditions = ["MATCH(t.text) AGAINST(%s IN BOOLEAN MODE)"]
    params: list = [query]

    if source_book:
        conditions.append("t.source_book = %s")
        params.append(source_book)

    if match_status:
        conditions.append("t.match_status = %s")
        params.append(match_status)
    else:
        conditions.append("t.match_status IN ('matched', 'fuzzy')")

    params.extend([limit, offset])

    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.cursor(aiomysql.DictCursor) as cur:
            await cur.execute(
                f"SELECT COUNT(*) OVER() AS _total, "
                f"t.id, t.surah_id, t.ayah_no, t.source_book, t.text, "
                f"t.match_status, t.confidence, "
                f"s.name_ar AS surah_name_ar "
                f"FROM tafsir t "
                f"LEFT JOIN quran_surah s ON t.surah_id = s.id "
                f"WHERE {' AND '.join(conditions)} "
                f"ORDER BY t.id "
                f"LIMIT %s OFFSET %s",
                params,
            )
            rows = await cur.fetchall()
            total = rows[0]["_total"] if rows else 0

    results = [
        TafsirResult(
            id=r["id"],
            surah_id=r.get("surah_id"),
            ayah_no=r.get("ayah_no"),
            source_book=r["source_book"],
            text=r["text"],
            match_status=r["match_status"],
            confidence=float(r["confidence"]) if r.get("confidence") else None,
            surah_name_ar=r.get("surah_name_ar"),
        )
        for r in rows
    ]

    return {
        "total": total,
        "results": [r.model_dump() for r in results],
    }


async def list_tafsir_books() -> list[TafsirBookInfo]:
    """Tefsir kitaplarinin listesini ve istatistiklerini dondurur."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.cursor(aiomysql.DictCursor) as cur:
            await cur.execute(
                "SELECT source_book, "
                "COUNT(*) AS total_entries, "
                "SUM(CASE WHEN match_status = 'matched' THEN 1 ELSE 0 END) AS matched_entries "
                "FROM tafsir "
                "GROUP BY source_book "
                "ORDER BY source_book"
            )
            rows = await cur.fetchall()

    return [
        TafsirBookInfo(
            source_book=r["source_book"],
            total_entries=r["total_entries"],
            matched_entries=r["matched_entries"],
        )
        for r in rows
    ]


async def list_tafsir_unmatched(
    *,
    source_book: str | None = None,
    reason: str | None = None,
    limit: int = DEFAULT_LIMIT,
    offset: int = 0,
) -> dict:
    """Eslesmeyen tefsir kayitlarini listeler.

    Returns:
        {"total": int, "results": [UnmatchedTafsirResult, ...]}
    """
    limit = min(limit, MAX_LIMIT)

    conditions: list[str] = []
    params: list = []

    if source_book:
        conditions.append("source_book = %s")
        params.append(source_book)

    if reason:
        conditions.append("reason = %s")
        params.append(reason)

    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    params.extend([limit, offset])

    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.cursor(aiomysql.DictCursor) as cur:
            await cur.execute(
                f"SELECT COUNT(*) OVER() AS _total, id, raw_surah_name_ar, raw_ayah_text, "
                f"normalized_surah, source_book, reason "
                f"FROM tafsir_unmatched_raw "
                f"{where} "
                f"ORDER BY id "
                f"LIMIT %s OFFSET %s",
                params,
            )
            rows = await cur.fetchall()
            total = rows[0]["_total"] if rows else 0

    results = [
        UnmatchedTafsirResult(
            id=r["id"],
            raw_surah_name_ar=r.get("raw_surah_name_ar"),
            raw_ayah_text=r.get("raw_ayah_text"),
            normalized_surah=r.get("normalized_surah"),
            source_book=r.get("source_book"),
            reason=r.get("reason"),
        )
        for r in rows
    ]

    return {
        "total": total,
        "results": [r.model_dump() for r in results],
    }
