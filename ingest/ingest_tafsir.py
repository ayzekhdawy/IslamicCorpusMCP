# -*- coding: utf-8 -*-
"""
ingest_tafsir.py — Tefsiri kanonik ayet anahtarına EŞLEYEREK yükler (üç geçişli).

Kaynak: MohamedRashad/Quran-Tafseer (parquet, 84 kitap)
  Kolonlar: surah_name [Arapça ad], revelation_type, ayah [AYET METNİ],
            tafsir_book, tafsir_content

EŞLEŞME POLİTİKASI (üç geçişli):
  Geçiş 1 — Birebir normalize eşleşme (S2 agresif):
      normalize_ayah_key(tefsir_ayet) == quran_ayah.text_normalized
      -> match_status='matched', confidence=1.000
  Geçiş 2 — Yüksek güven bulanık (Jaccard >= 0.8):
      Jaccard(tefsir_ayet_norm, kanonik_ayet_norm) >= 0.8
      -> match_status='fuzzy', confidence=Jaccard skoru
  Geçiş 3 — Orta güven bulanık (Jaccard >= 0.6):
      Yukarıdaki geçişleri geçemeyenler için Jaccard >= 0.6
      -> match_status='fuzzy', confidence=Jaccard skoru
  Kalan -> match_status='unmatched', surah_id=NULL

Eşleşmeyen satırlar SİLİNMEZ; tafsir_unmatched_raw'da saklanır.

Kullanım:
    python ingest_tafsir.py --inspect            path/to/tafsir.parquet
    python ingest_tafsir.py --sample 2000        path/to/tafsir/
    python ingest_tafsir.py --full               path/to/tafsir/
"""

import argparse
import glob
import os

import pandas as pd

from arabic_normalize import normalize_text, normalize_surah_name, normalize_ayah_key, jaccard_similarity
from db import get_conn

REPORT_PATH = os.path.join(os.path.dirname(__file__), "..", "reports",
                           "normalization_report.md")

COL_SURAH = "surah_name"
COL_AYAH  = "ayah"
COL_BOOK  = "tafsir_book"
COL_TEXT  = "tafsir_content"

JACCARD_HIGH = 0.8   # Geçiş 2 eşiği
JACCARD_LOW  = 0.6   # Geçiş 3 eşiği


def _read_parquet_any(path):
    files = ([path] if path.endswith(".parquet")
             else sorted(glob.glob(os.path.join(path, "**", "*.parquet"), recursive=True)))
    if not files:
        raise SystemExit("Parquet bulunamadı: %s" % path)
    return pd.concat((pd.read_parquet(f) for f in files), ignore_index=True), files


def inspect(path):
    df, files = _read_parquet_any(path)
    print("Dosya sayısı:", len(files))
    print("Satır:", len(df))
    print("Kolonlar:", list(df.columns))
    print("Örnek surah_name değerleri:", df[COL_SURAH].dropna().unique()[:10])
    print(df.head(2).to_dict("records"))


def build_lookups(conn):
    """surah_name_alias ve quran_ayah'tan bellek içi eşleşme indeksleri.

    Returns:
        surah_by_name: {normalize_surah_name -> surah_id}
        ayah_by_key: {(surah_id, normalize_ayah_key) -> ayah_no}
        ayah_texts: {surah_id -> {ayah_no -> normalized_text}}  (fuzzy için)
    """
    with conn.cursor() as cur:
        cur.execute("SELECT surah_id, name_normalized FROM surah_name_alias")
        surah_by_name = {r["name_normalized"]: r["surah_id"] for r in cur.fetchall()}

        cur.execute("SELECT surah_id, ayah_no, text_normalized FROM quran_ayah")
        ayah_by_key = {}
        ayah_texts = {}
        for r in cur.fetchall():
            ayah_by_key[(r["surah_id"], r["text_normalized"])] = r["ayah_no"]
            ayah_texts.setdefault(r["surah_id"], {})[r["ayah_no"]] = r["text_normalized"]

    return surah_by_name, ayah_by_key, ayah_texts


def _fuzzy_match_ayah(norm_ayah, surah_id, ayah_texts, threshold=JACCARD_HIGH):
    """Verilen sûrede bulanık eşleşme arar.

    Jaccard >= threshold ile ayet eşleştirmeye çalışır.
    En yüksek Jaccard skoruyla eşleşen ayet_no'yu döndürür.

    Returns:
        (ayah_no, confidence) or None
    """
    if surah_id not in ayah_texts:
        return None

    norm_tokens = set(norm_ayah.split())
    if not norm_tokens:
        return None

    best_match = None
    best_jaccard = 0.0

    for ayah_no, canonical_norm in ayah_texts[surah_id].items():
        j = jaccard_similarity(norm_ayah, canonical_norm)
        if j >= threshold and j > best_jaccard:
            best_jaccard = j
            best_match = ayah_no

    if best_match is not None:
        return (best_match, round(best_jaccard, 3))
    return None


def run(path, limit=None):
    df, files = _read_parquet_any(path)
    if limit:
        df = df.head(limit)
    conn = get_conn()
    surah_by_name, ayah_by_key, ayah_texts = build_lookups(conn)
    if not surah_by_name or not ayah_by_key:
        raise SystemExit("Önce ingest_quran çalıştırılmalı (omurga boş).")

    stats = {"matched": 0, "fuzzy_high": 0, "fuzzy_low": 0, "unmatched": 0}
    reason_counts = {"surah_not_found": 0, "fuzzy_no_match": 0}
    unmatched_examples = []

    with conn.cursor() as cur:
        for _, row in df.iterrows():
            raw_surah = row.get(COL_SURAH)
            raw_ayah  = row.get(COL_AYAH) or ""
            book      = row.get(COL_BOOK)
            content   = row.get(COL_TEXT) or ""

            norm_surah = normalize_surah_name(str(raw_surah)) if raw_surah else ""
            norm_ayah  = normalize_ayah_key(str(raw_ayah))

            sid = surah_by_name.get(norm_surah)
            ayah_no = None
            match_status = "unmatched"
            confidence = None
            reason = None

            if sid is None:
                reason = "surah_not_found"
            else:
                # GEÇİŞ 1: Birebir normalize eşleşme
                ayah_no = ayah_by_key.get((sid, norm_ayah))
                if ayah_no is not None:
                    match_status = "matched"
                    confidence = 1.0
                else:
                    # GEÇİŞ 2: Yüksek güven bulanık (Jaccard >= 0.8)
                    fuzzy_result = _fuzzy_match_ayah(norm_ayah, sid, ayah_texts, threshold=JACCARD_HIGH)
                    if fuzzy_result is not None:
                        ayah_no, confidence = fuzzy_result
                        match_status = "fuzzy"
                        stats["fuzzy_high"] += 1
                    else:
                        # GEÇİŞ 3: Orta güven bulanık (Jaccard >= 0.6)
                        fuzzy_result = _fuzzy_match_ayah(norm_ayah, sid, ayah_texts, threshold=JACCARD_LOW)
                        if fuzzy_result is not None:
                            ayah_no, confidence = fuzzy_result
                            match_status = "fuzzy"
                            stats["fuzzy_low"] += 1
                        else:
                            reason = "fuzzy_no_match"

            if match_status == "matched":
                stats["matched"] += 1
            elif match_status == "fuzzy" and "fuzzy_high" not in match_status:
                pass  # already counted above
            elif match_status == "unmatched":
                reason = reason or "fuzzy_no_match"
                reason_counts[reason] += 1
                stats["unmatched"] += 1
                cur.execute(
                    """INSERT INTO tafsir_unmatched_raw
                       (tafsir_id,raw_surah_name_ar,raw_ayah_text,ayah_text_normalized,
                        normalized_surah,source_book,reason)
                       VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                    (cur.lastrowid, str(raw_surah), str(raw_ayah),
                     norm_ayah, norm_surah, book, reason),
                )
                if len(unmatched_examples) < 30:
                    unmatched_examples.append({
                        "surah": str(raw_surah), "reason": reason,
                        "ayah_norm": norm_ayah[:120],
                        "norm_surah": norm_surah,
                    })

            # Tafsir kaydını yaz (unmatched dahil)
            cur.execute(
                """INSERT INTO tafsir (surah_id,ayah_no,source_book,text,match_status,confidence)
                   VALUES (%s,%s,%s,%s,%s,%s)""",
                (sid if match_status != "unmatched" else None,
                 ayah_no, book, content, match_status, confidence),
            )

    conn.commit()
    conn.close()

    total = sum(stats.values())
    rate_exact = (stats["matched"] / total * 100) if total else 0.0
    rate_fh = (stats["fuzzy_high"] / total * 100) if total else 0.0
    rate_fl = (stats["fuzzy_low"] / total * 100) if total else 0.0
    rate_total = ((stats["matched"] + stats["fuzzy_high"] + stats["fuzzy_low"]) / total * 100) if total else 0.0
    write_report(total, stats, rate_exact, rate_fh, rate_fl, rate_total,
                 reason_counts, unmatched_examples, len(files), bool(limit))
    print(f"\n=== EŞLEŞME ÖZETİ (3 GEÇİŞ) ===\n"
          f"Toplam: {total}\n"
          f"  matched (birebir):      {stats['matched']:>7d}  (%{rate_exact:.2f})\n"
          f"  fuzzy_high (J>=0.8):    {stats['fuzzy_high']:>7d}  (%{rate_fh:.2f})\n"
          f"  fuzzy_low  (J>=0.6):    {stats['fuzzy_low']:>7d}  (%{rate_fl:.2f})\n"
          f"  unmatched:              {stats['unmatched']:>7d}  (%{100-rate_total:.2f})\n"
          f"  Toplam eşleşme:         {stats['matched']+stats['fuzzy_high']+stats['fuzzy_low']:>7d}  (%{rate_total:.2f})\n"
          f"Nedenler: {reason_counts}\n"
          f"Rapor: {os.path.normpath(REPORT_PATH)}")


def write_report(total, stats, rate_exact, rate_fh, rate_fl, rate_total,
                 reasons, examples, n_files, is_sample):
    os.makedirs(os.path.dirname(REPORT_PATH), exist_ok=True)
    lines = []
    lines.append("# Tefsir ↔ Ayet Normalize Eşleşme Raporu\n")
    lines.append(f"- Mod: {'ÖRNEKLEM' if is_sample else 'TAM'}  ({n_files} parquet dosyası)")
    lines.append(f"- Normalizasyon: S2 (agresif) + üç geçişli (birebir + J≥0.8 + J≥0.6)")
    lines.append(f"- Toplam tefsir satırı: **{total}**\n")
    lines.append("## Eşleşme oranları\n")
    lines.append("| Durum | Sayı | Oran |")
    lines.append("|-------|------|------|")
    lines.append(f"| matched (birebir) | {stats['matched']} | %{rate_exact:.2f} |")
    lines.append(f"| fuzzy_high (J≥0.8) | {stats['fuzzy_high']} | %{rate_fh:.2f} |")
    lines.append(f"| fuzzy_low (J≥0.6) | {stats['fuzzy_low']} | %{rate_fl:.2f} |")
    lines.append(f"| unmatched | {stats['unmatched']} | %{100-rate_total:.2f} |")
    lines.append(f"| **Toplam eşleşme** | **{stats['matched']+stats['fuzzy_high']+stats['fuzzy_low']}** | **%{rate_total:.2f}** |\n")
    lines.append("## Eşleşmeme nedenleri\n")
    for k, v in reasons.items():
        lines.append(f"- `{k}`: {v}")
    lines.append("\n## Eşleşmeyen ilk 30 örnek\n")
    lines.append("| # | sure (ham) | neden | sure (norm) | ayet (normalize, kırpılmış) |")
    lines.append("|---|------------|-------|-------------|------------------------------|")
    for i, e in enumerate(examples, 1):
        lines.append(f"| {i} | {e['surah']} | {e['reason']} | {e['norm_surah']} | {e['ayah_norm']} |")
    open(REPORT_PATH, "w", encoding="utf-8").write("\n".join(lines) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--inspect", action="store_true")
    ap.add_argument("--sample", type=int, default=None)
    ap.add_argument("--full", action="store_true")
    args = ap.parse_args()
    if args.inspect:
        inspect(args.path)
        return
    run(args.path, limit=args.sample if not args.full else None)


if __name__ == "__main__":
    main()