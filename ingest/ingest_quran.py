# -*- coding: utf-8 -*-
"""
ingest_quran.py — Kur'an metni + çevirileri kanonik omurgaya yükler.

Kaynak (ikisinden biri):
  A) AbdullahGhanem/quran-database  -> quran.sql (MySQL dump)
  B) rn0x/Quran-Data               -> JSON (surah/ayah numaralı)

Doldurulan tablolar: quran_surah, quran_ayah, quran_translation.
text_normalized alanı arabic_normalize.normalize_text ile üretilir.

Tekrar çalıştırılabilir: INSERT ... ON DUPLICATE KEY UPDATE kullanır.

>>> DOĞRULAMA KURALI: gerçek dosyanın kolon adları KESİNLEŞMEDEN tam
    yükleme yapma. Önce  --inspect  ile yapıyı gör,  --sample 50  ile
    küçük örnek yükle, sayıları kontrol et, sonra tamamını yükle.

Kullanım:
    python ingest_quran.py --inspect            path/to/quran.sql
    python ingest_quran.py --sample 50 --json   path/to/quran-data.json
    python ingest_quran.py --full --json        path/to/quran-data.json
"""

import argparse
import json
import sys

from arabic_normalize import normalize_text, normalize_surah_name, normalize_ayah_key
from db import get_conn

# ---------------------------------------------------------------------
# KOLON HARİTASI — gerçek dosyaya göre BURAYI doğrula/güncelle.
# rn0x/Quran-Data tipik alanları (doğrulanacak):
#   surah: { "index" / "id", "name", "englishName", "revelationType", "ayahs":[...] }
#   ayah : { "numberInSurah", "text" }
# AbdullahGhanem dump: quran(surah_id, ayah_id/number, text) + translations tablosu
# ---------------------------------------------------------------------
SURAH_ID   = ("index", "id", "number", "surah_id")
SURAH_NAME = ("name", "name_ar", "arabic")
SURAH_TR   = ("name_tr", "turkishName", "name_translation")
SURAH_EN   = ("englishName", "name_en", "english", "name_en")
SURAH_TYPE = ("revelationType", "type", "type_en")
AYAHS_KEY  = ("array", "ayahs", "verses", "ayat")  # Quran.json: 'array'
AYAH_NO    = ("numberInSurah", "ayah", "ayah_no", "number", "verse", "id")
AYAH_TEXT  = ("ar", "text", "text_uthmani", "arabic")  # Quran.json: 'ar'


def _pick(d: dict, keys):
    for k in keys:
        if k in d and d[k] not in (None, ""):
            return d[k]
    return None


def _norm_type(v):
    if not v:
        return None
    v = str(v).strip().lower()
    if v.startswith("mecc") or "mekk" in v or v == "makkah":
        return "meccan"
    if v.startswith("medin") or "madin" in v:
        return "medinan"
    return None


def inspect_json(path):
    data = json.load(open(path, encoding="utf-8-sig"))
    print("Üst seviye tip:", type(data).__name__)
    sample = data[0] if isinstance(data, list) else next(iter(data.values()))
    print("İlk sure anahtarları:", list(sample.keys()) if isinstance(sample, dict) else sample)
    # Ayah yapısını göster
    ayahs_key = _pick(sample, AYAHS_KEY)
    if ayahs_key and isinstance(ayahs_key, list) and len(ayahs_key) > 0:
        print("İlk ayet anahtarları:", list(ayahs_key[0].keys()) if isinstance(ayahs_key[0], dict) else ayahs_key[0])
        print("Ayet sayısı (ilk sûre):", len(ayahs_key))


def load_json(path, limit=None):
    data = json.load(open(path, encoding="utf-8-sig"))
    surahs = data if isinstance(data, list) else list(data.values())
    conn = get_conn()
    n_surah = n_ayah = 0
    with conn.cursor() as cur:
        for s in surahs:
            sid = int(_pick(s, SURAH_ID))
            name_ar = _pick(s, SURAH_NAME)
            cur.execute(
                """INSERT INTO quran_surah (id,name_ar,name_tr,name_en,type)
                   VALUES (%s,%s,%s,%s,%s)
                   ON DUPLICATE KEY UPDATE name_ar=VALUES(name_ar),
                     name_tr=VALUES(name_tr), name_en=VALUES(name_en), type=VALUES(type)""",
                (sid, name_ar, _pick(s, SURAH_TR), _pick(s, SURAH_EN),
                 _norm_type(_pick(s, SURAH_TYPE))),
            )
            # alias: kanonik adın normalize hâlini lookup'a ekle
            if name_ar:
                cur.execute(
                    """INSERT INTO surah_name_alias (surah_id,name_variant,name_normalized,source)
                       VALUES (%s,%s,%s,'quran')""",
                    (sid, name_ar, normalize_surah_name(name_ar)),
                )
            n_surah += 1
            ayahs = _pick(s, AYAHS_KEY) or []
            if isinstance(ayahs, list):
                pass
            else:
                ayahs = []
            for a in ayahs:
                ano_raw = _pick(a, AYAH_NO)
                try:
                    ano = int(ano_raw)
                except (ValueError, TypeError):
                    continue
                txt = _pick(a, AYAH_TEXT) or ""
                cur.execute(
                    """INSERT INTO quran_ayah (surah_id,ayah_no,text_uthmani,text_normalized)
                       VALUES (%s,%s,%s,%s)
                       ON DUPLICATE KEY UPDATE text_uthmani=VALUES(text_uthmani),
                         text_normalized=VALUES(text_normalized)""",
                    (sid, ano, txt, normalize_ayah_key(txt)),
                )
                n_ayah += 1
                if limit and n_ayah >= limit:
                    break
            if limit and n_ayah >= limit:
                break
    conn.commit()
    conn.close()
    print(f"Yüklendi: {n_surah} sure, {n_ayah} ayet.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--json", action="store_true", help="JSON kaynağı (rn0x/Quran-Data)")
    ap.add_argument("--inspect", action="store_true")
    ap.add_argument("--sample", type=int, default=None)
    ap.add_argument("--full", action="store_true")
    args = ap.parse_args()

    if args.inspect:
        if args.json:
            inspect_json(args.path)
        else:
            print("SQL dump için: mysql islam_corpus < %s  (dump zaten MySQL)." % args.path)
            print("Sonra translations tablosunu quran_translation'a map'leyin.")
        return
    if not args.json:
        print("Not: quran.sql doğrudan MySQL dump'ı; mysql ile yükleyip kolonları "
              "quran_ayah/quran_translation'a SELECT INSERT ile taşıyın.", file=sys.stderr)
        return
    load_json(args.path, limit=args.sample if not args.full else None)


if __name__ == "__main__":
    main()
