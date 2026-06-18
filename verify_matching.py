# -*- coding: utf-8 -*-
"""
verify_matching.py — MySQL gerektirmeden iki geçişli eşleştirmeyi doğrular.

Quran.json (kanonik omurga) + tefsir parquet dosyalarını okur,
S2 normalizasyon + bulanık eşleşme (Jaccard ≥ 0.8) oranlarını hesaplar.
Sonuçları konsola ve reports/ klasörüne yazar.

Bu script ingest_tafsir.py'nin eşleştirme mantığıyla AYNI algoritmayı kullanır;
farkı: MySQL yerine bellek içi sözlük. Sonuçlar tutarlı olmalı.

Kullanım:
    python verify_matching.py
    (data/ klasöründeki dosyaları otomatik bulur)
"""

import json
import glob
import os
import sys

import pandas as pd

# Proje kökü
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(PROJECT_ROOT, "data")
REPORT_DIR = os.path.join(PROJECT_ROOT, "reports")
REPORT_PATH = os.path.join(REPORT_DIR, "normalization_report.md")

sys.path.insert(0, os.path.join(PROJECT_ROOT, "ingest"))
from arabic_normalize import normalize_text, normalize_surah_name, normalize_ayah_key, jaccard_similarity

JACCARD_HIGH = 0.8   # Geçiş 2 eşiği
JACCARD_LOW  = 0.6   # Geçiş 3 eşiği


def load_quran():
    """Quran.json'dan kanonik omurgayı yükle."""
    quran_path = os.path.join(DATA_DIR, "quran", "Quran.json")
    if not os.path.exists(quran_path):
        # Alternatif yolları dene
        alt_paths = glob.glob(os.path.join(DATA_DIR, "quran", "**", "Quran.json"), recursive=True)
        if not alt_paths:
            alt_paths = glob.glob(os.path.join(DATA_DIR, "quran", "**", "quran.json"), recursive=True)
        if alt_paths:
            quran_path = alt_paths[0]
        else:
            raise FileNotFoundError("Quran.json bulunamadı. data/quran/ içine koyun.")

    with open(quran_path, encoding="utf-8-sig") as f:
        data = json.load(f)

    surahs = data if isinstance(data, list) else list(data.values())

    # Kanonik omurga: surah_id -> surah info
    # (surah_id, ayah_no) -> normalized text
    surah_lookup = {}  # name_normalized -> surah_id
    ayah_lookup = {}    # (surah_id, normalized_key) -> ayah_no
    ayah_texts = {}     # surah_id -> {ayah_no -> normalized_text}

    for s in surahs:
        # Surah ID
        sid = None
        for k in ("index", "id", "number", "surah_id"):
            if k in s and s[k] is not None:
                sid = int(s[k])
                break
        if sid is None:
            continue

        # Surah name
        name_ar = None
        for k in ("name", "name_ar", "arabic"):
            if k in s and s[k]:
                name_ar = s[k]
                break
        if name_ar:
            surah_lookup[normalize_surah_name(name_ar)] = sid

        # Ayahs — Quran.json'da 'array' alanında, ayah_no 'id' alanında (string),
        # metin 'ar' alanında (Uthmani). Diğer kaynaklarda 'ayahs'/'verses' kullanılabilir.
        ayahs = s.get("array") or s.get("ayahs") or s.get("verses") or []
        for a in ayahs:
            ano = None
            # Quran.json: 'id' (string), diğer: 'numberInSurah' vb.
            for k in ("numberInSurah", "ayah", "ayah_no", "number", "verse", "id"):
                if k in a and a[k] is not None:
                    try:
                        ano = int(a[k])
                    except (ValueError, TypeError):
                        continue
                    break
            if ano is None:
                continue

            txt = None
            # Quran.json: 'ar' (Uthmani), diğer: 'text', 'text_uthmani'
            for k in ("ar", "text", "text_uthmani", "arabic"):
                if k in a and a[k]:
                    txt = a[k]
                    break
            if txt is None:
                continue

            norm_key = normalize_ayah_key(txt)
            ayah_lookup[(sid, norm_key)] = ano
            ayah_texts.setdefault(sid, {})[ano] = norm_key

    total_ayahs = sum(
        len(s.get("array") or s.get("ayahs") or s.get("verses") or [])
        for s in surahs
    )
    return surah_lookup, ayah_lookup, ayah_texts, len(surahs), total_ayahs


def load_tafsir():
    """Tefsir parquet dosyalarını yükle."""
    tafsir_dir = os.path.join(DATA_DIR, "tafsir")
    files = sorted(glob.glob(os.path.join(tafsir_dir, "**", "*.parquet"), recursive=True))
    if not files:
        raise FileNotFoundError("Tefsir parquet bulunamadı. data/tafsir/ içine koyun.")
    return pd.concat((pd.read_parquet(f) for f in files), ignore_index=True), files


def fuzzy_match_ayah(norm_ayah, surah_id, ayah_texts, threshold=JACCARD_HIGH):
    """Bulanık eşleşme: Jaccard >= threshold."""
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


def run_verification(limit=None):
    """Üç geçişli eşleştirmeyi çalıştır ve raporla."""
    print("Kanonik omurga yükleniyor...")
    surah_lookup, ayah_lookup, ayah_texts, n_surahs, n_ayahs = load_quran()
    print(f"  {n_surahs} sûre, {n_ayahs} ayet yüklendi")
    print(f"  Sûre adı lookup: {len(surah_lookup)} girdi")

    print("\nTefsir yükleniyor...")
    df, files = load_tafsir()
    if limit:
        df = df.head(limit)
    print(f"  {len(df)} satır, {len(files)} parquet dosyası")

    # Eşleşme
    stats = {"matched": 0, "fuzzy_high": 0, "fuzzy_low": 0, "unmatched": 0}
    reason_counts = {"surah_not_found": 0, "fuzzy_no_match": 0}
    unmatched_examples = []
    fuzzy_examples = []

    print("\nÜç geçişli eşleştirme çalışıyor...")
    for idx, (_, row) in enumerate(df.iterrows()):
        if (idx + 1) % 50000 == 0:
            print(f"  {idx+1}/{len(df)} satır işlendi...")

        raw_surah = row.get("surah_name")
        raw_ayah = row.get("ayah") or ""
        book = row.get("tafsir_book")

        norm_surah = normalize_surah_name(str(raw_surah)) if raw_surah else ""
        norm_ayah = normalize_ayah_key(str(raw_ayah))

        sid = surah_lookup.get(norm_surah)
        match_status = "unmatched"
        confidence = None
        reason = None

        if sid is None:
            reason = "surah_not_found"
        else:
            # GEÇİŞ 1: Birebir
            ayah_no = ayah_lookup.get((sid, norm_ayah))
            if ayah_no is not None:
                match_status = "matched"
                confidence = 1.0
            else:
                # GEÇİŞ 2: Yüksek güven bulanık (Jaccard >= 0.8)
                fuzzy_result = fuzzy_match_ayah(norm_ayah, sid, ayah_texts, threshold=JACCARD_HIGH)
                if fuzzy_result is not None:
                    _, confidence = fuzzy_result
                    match_status = "fuzzy"
                    stats["fuzzy_high"] += 1
                    if len(fuzzy_examples) < 10:
                        fuzzy_examples.append({
                            "surah": str(raw_surah)[:40],
                            "book": str(book)[:30],
                            "confidence": confidence,
                            "ayah_norm": norm_ayah[:80],
                        })
                else:
                    # GEÇİŞ 3: Orta güven bulanık (Jaccard >= 0.6)
                    fuzzy_result = fuzzy_match_ayah(norm_ayah, sid, ayah_texts, threshold=JACCARD_LOW)
                    if fuzzy_result is not None:
                        _, confidence = fuzzy_result
                        match_status = "fuzzy"
                        stats["fuzzy_low"] += 1
                    else:
                        reason = "fuzzy_no_match"

        if match_status == "matched":
            stats["matched"] += 1
        elif match_status == "unmatched":
            reason = reason or "surah_not_found"
            reason_counts[reason] += 1
            stats["unmatched"] += 1
            if len(unmatched_examples) < 30:
                unmatched_examples.append({
                    "surah": str(raw_surah)[:40],
                    "reason": reason,
                    "norm_surah": norm_surah,
                    "ayah_norm": norm_ayah[:100],
                })

    # Sonuçlar
    total = sum(stats.values())
    rate_exact = (stats["matched"] / total * 100) if total else 0.0
    rate_fh = (stats["fuzzy_high"] / total * 100) if total else 0.0
    rate_fl = (stats["fuzzy_low"] / total * 100) if total else 0.0
    rate_total = ((stats["matched"] + stats["fuzzy_high"] + stats["fuzzy_low"]) / total * 100) if total else 0.0

    print(f"\n{'='*60}")
    print(f"EŞLEŞME SONUÇLARI (S2 + üç geçişli)")
    print(f"{'='*60}")
    print(f"Toplam tefsir satırı: {total}")
    print(f"  matched (birebir):      {stats['matched']:>7d}  (%{rate_exact:.2f})")
    print(f"  fuzzy_high (J≥0.8):    {stats['fuzzy_high']:>7d}  (%{rate_fh:.2f})")
    print(f"  fuzzy_low  (J≥0.6):   {stats['fuzzy_low']:>7d}  (%{rate_fl:.2f})")
    print(f"  unmatched:              {stats['unmatched']:>7d}  (%{100-rate_total:.2f})")
    print(f"  Toplam eşleşme:          {stats['matched']+stats['fuzzy_high']+stats['fuzzy_low']:>7d}  (%{rate_total:.2f})")
    print(f"\nEşleşmeme nedenleri:")
    for k, v in reason_counts.items():
        print(f"  {k}: {v}")

    # Rapor yaz
    write_report(total, stats, rate_exact, rate_fh, rate_fl, rate_total,
                 reason_counts, unmatched_examples, fuzzy_examples,
                 len(files), bool(limit))

    return stats


def write_report(total, stats, rate_exact, rate_fh, rate_fl, rate_total,
                 reasons, unmatched_examples, fuzzy_examples,
                 n_files, is_sample):
    os.makedirs(REPORT_DIR, exist_ok=True)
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
    lines.append("\n## Bulanık eşleşme örnekleri (ilk 10)\n")
    lines.append("| # | sure | kitap | güven | ayet (normalize, kırpılmış) |")
    lines.append("|---|------|-------|--------|------------------------------|")
    for i, e in enumerate(fuzzy_examples, 1):
        lines.append(f"| {i} | {e['surah']} | {e['book']} | {e['confidence']} | {e['ayah_norm']} |")
    lines.append("\n## Eşleşmeyen ilk 30 örnek\n")
    lines.append("| # | sure (ham) | neden | sure (norm) | ayet (normalize, kırpılmış) |")
    lines.append("|---|------------|-------|-------------|------------------------------|")
    for i, e in enumerate(unmatched_examples, 1):
        lines.append(f"| {i} | {e['surah']} | {e['reason']} | {e['norm_surah']} | {e['ayah_norm']} |")
    open(REPORT_PATH, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print(f"\nRapor yazıldı: {REPORT_PATH}")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", type=int, default=None, help="Örneklem boyu (tümü için belirtme)")
    ap.add_argument("--full", action="store_true", help="Tüm veriyi işle")
    args = ap.parse_args()
    run_verification(limit=args.sample if not args.full else None)