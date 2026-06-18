# -*- coding: utf-8 -*-
"""
db.py — MCP icin aiomysql baglanti havuzu (async).

Ortam degiskenleri:
  ISLAM_DB_HOST (default: 127.0.0.1)
  ISLAM_DB_PORT (default: 3306)
  ISLAM_DB_USER (default: islam_readonly)
  ISLAM_DB_PASS (default: bos)
  ISLAM_DB_NAME (default: islam_corpus)
"""

from __future__ import annotations

import os
import warnings

import aiomysql

_pool: aiomysql.Pool | None = None

DB_HOST = os.getenv("ISLAM_DB_HOST", "127.0.0.1")
DB_PORT = int(os.getenv("ISLAM_DB_PORT", "3306"))
# Guvenlik: varsayilan kullanici read-only. root ile baglanmak tehlikeli
# (tum tablolara yazma yetkisi). Acik kaynak deploy icin READ-ONLY olmali.
DB_USER = os.getenv("ISLAM_DB_USER", "islam_readonly")
DB_PASS = os.getenv("ISLAM_DB_PASS", "")
DB_NAME = os.getenv("ISLAM_DB_NAME", "islam_corpus")
DB_POOL_MINSIZE = int(os.getenv("ISLAM_DB_POOL_MIN", "2"))
DB_POOL_MAXSIZE = int(os.getenv("ISLAM_DB_POOL_MAX", "10"))


def _warn_root_user() -> None:
    """root kullanici ile baglanirsa guvenlik uyari verir."""
    if DB_USER == "root":
        warnings.warn(
            "[islamic_corpus_mcp] Veritabani kullanici 'root'! "
            "Production'da READ-ONLY bir kullanici olusturun:\n"
            "  CREATE USER 'islam_readonly'@'%' IDENTIFIED BY '<parola>';\n"
            "  GRANT SELECT ON islam_corpus.* TO 'islam_readonly'@'%';\n"
            "Sonra ISLAM_DB_USER=islam_readonly ile baslatin.",
            stacklevel=2,
        )


async def get_pool() -> aiomysql.Pool:
    """Baglanti havuzunu olusturur (lazy singleton)."""
    global _pool
    if _pool is None:
        _warn_root_user()
        _pool = await aiomysql.create_pool(
            host=DB_HOST,
            port=DB_PORT,
            user=DB_USER,
            password=DB_PASS,
            db=DB_NAME,
            minsize=DB_POOL_MINSIZE,
            maxsize=DB_POOL_MAXSIZE,
            autocommit=True,
            charset="utf8mb4",
        )
    return _pool


async def close_pool() -> None:
    """Baglanti havuzunu kapatir."""
    global _pool
    if _pool is not None:
        _pool.close()
        await _pool.wait_closed()
        _pool = None
