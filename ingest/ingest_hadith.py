# -*- coding: utf-8 -*-
"""
ingest_hadith.py — Kütüb-i Tis'a hadislerini yükler (ANA kaynak: hadith-json).

Kaynak: AhmedBaset/hadith-json
  Tipik yapı (kitap başına bir JSON):
    {
      "metadata": {...},
      "hadiths": [
        { "id":1, "chapterId":1, "bookId":..., "arabic":"...",
          "english": {"narrator":"...", "text":"..."} },
        ...
      ]
    }

Doldurulan: hadith_book, hadith.
text_tr ve grade BU FAZDA BOŞ bırakılır (telif / kaynak kararı bekliyor).
Ravi (narrator) tabloları LK-Hadith-Corpus'tan ayrı bir scriptle doldurulacak.

>>> DOĞRULAMA: önce  --inspect  ile gerçek anahtarları gör, --sample ile
    küçük yükle, sayıları kontrol et, sonra --full.

Kullanım:
    python ingest_hadith.py --inspect  path/to/bukhari.json
    python ingest_hadith.py --sample 100 --slug bukhari --name-en "Sahih al-Bukhari" path/to/bukhari.json
    python ingest_hadith.py --full --slug bukhari --name-en "Sahih al-Bukhari" path/to/bukhari.json
"""

import argparse
import glob
import json
import os

from db import get_conn, executemany_chunked


def _get(d, *keys, default=None):
    for k in keys:
        if isinstance(d, dict) and k in d and d[k] not in (None, ""):
            return d[k]
    return default


def inspect(path):
    data = json.load(open(path, encoding="utf-8"))
    print("Üst seviye anahtarlar:", list(data.keys()) if isinstance(data, dict) else type(data))
    hadiths = data.get("hadiths") if isinstance(data, dict) else data
    print("Hadis sayısı:", len(hadiths))
    print("İlk hadis anahtarları:", list(hadiths[0].keys()))
    print("Örnek english alanı:", hadiths[0].get("english"))


def ensure_book(cur, slug, name_ar, name_en):
    cur.execute(
        """INSERT INTO hadith_book (slug,name_ar,name_en) VALUES (%s,%s,%s)
           ON DUPLICATE KEY UPDATE name_ar=VALUES(name_ar), name_en=VALUES(name_en)""",
        (slug, name_ar, name_en),
    )
    cur.execute("SELECT id FROM hadith_book WHERE slug=%s", (slug,))
    return cur.fetchone()["id"]


def load_book(path, slug, name_ar, name_en, limit=None):
    data = json.load(open(path, encoding="utf-8"))
    hadiths = data.get("hadiths") if isinstance(data, dict) else data
    if limit:
        hadiths = hadiths[:limit]
    conn = get_conn()
    with conn.cursor() as cur:
        book_id = ensure_book(cur, slug, name_ar, name_en)
        rows = []
        for h in hadiths:
            eng = h.get("english") or {}
            text_en = eng.get("text") if isinstance(eng, dict) else eng
            rows.append((
                book_id,
                _get(h, "chapterId", "chapter_id"),
                _get(h, "id", "idInBook", "number"),
                _get(h, "arabic", "text_ar"),
                text_en,
            ))
        n = executemany_chunked(
            cur,
            """INSERT INTO hadith (book_id,chapter_id,number,text_ar,text_en)
               VALUES (%s,%s,%s,%s,%s)""",
            rows,
        )
    conn.commit()
    conn.close()
    print(f"[{slug}] yüklendi: {n} hadis.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path", help="tek JSON dosyası veya klasör (--dir ile)")
    ap.add_argument("--inspect", action="store_true")
    ap.add_argument("--slug")
    ap.add_argument("--name-ar", default=None)
    ap.add_argument("--name-en", default=None)
    ap.add_argument("--sample", type=int, default=None)
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--dir", action="store_true",
                    help="path bir klasör; içindeki her *.json bir kitap (slug=dosya adı)")
    args = ap.parse_args()

    if args.inspect:
        inspect(args.path)
        return

    if args.dir:
        for fp in sorted(glob.glob(os.path.join(args.path, "*.json"))):
            slug = os.path.splitext(os.path.basename(fp))[0]
            load_book(fp, slug, None, None,
                      limit=args.sample if not args.full else None)
    else:
        slug = args.slug or os.path.splitext(os.path.basename(args.path))[0]
        load_book(args.path, slug, args.name_ar, args.name_en,
                  limit=args.sample if not args.full else None)


if __name__ == "__main__":
    main()
