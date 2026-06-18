# -*- coding: utf-8 -*-
"""
db.py — ortak MySQL bağlantı yardımcısı.

Tüm ingest scriptleri buradan bağlanır. Bağlantı bilgisi ortam
değişkenlerinden okunur (kod içine kimlik yazma):

    DB_HOST (varsayılan 127.0.0.1)
    DB_PORT (varsayılan 3306)
    DB_USER (varsayılan root)
    DB_PASS
    DB_NAME (varsayılan islam_corpus)

Bağımlılık: PyMySQL  ->  pip install pymysql
"""

import os
import pymysql


def get_conn(autocommit: bool = False) -> "pymysql.connections.Connection":
    return pymysql.connect(
        host=os.environ.get("DB_HOST", "127.0.0.1"),
        port=int(os.environ.get("DB_PORT", "3306")),
        user=os.environ.get("DB_USER", "root"),
        password=os.environ.get("DB_PASS", ""),
        database=os.environ.get("DB_NAME", "islam_corpus"),
        charset="utf8mb4",
        autocommit=autocommit,
        cursorclass=pymysql.cursors.DictCursor,
    )


def executemany_chunked(cur, sql: str, rows, chunk: int = 1000):
    """Büyük listeyi parça parça yükler (bellek + paket boyutu için)."""
    buf = []
    total = 0
    for r in rows:
        buf.append(r)
        if len(buf) >= chunk:
            cur.executemany(sql, buf)
            total += len(buf)
            buf.clear()
    if buf:
        cur.executemany(sql, buf)
        total += len(buf)
    return total
