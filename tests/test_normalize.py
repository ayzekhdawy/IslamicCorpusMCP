# -*- coding: utf-8 -*-
"""test_normalize.py — Arapca normalizasyon birim testleri (DB gerektirmez)."""

from islamic_corpus_mcp.normalize import (
    jaccard_similarity,
    normalize_ayah_key,
    normalize_surah_name,
    normalize_text,
    strip_diacritics,
)


def test_strip_diacritics_removes_harakat():
    """Hareke (fatha, kasra, damma, sukun) kaldirilmali."""
    assert strip_diacritics("بِسْمِ") == "بسم"


def test_normalize_text_removes_diacritics_and_tatweel():
    assert normalize_text("بِسْمِ اللّٰهِ") == "بسم الله"
    # Tatweel (ـ) anlam tasimaz, kaldirilmali.
    assert "ـ" not in normalize_text("الـرحمن")


def test_normalize_text_unifies_alef_variants():
    """Alef madde/hemzeli varyantlar -> düz elif (teh marbuta da he'ye doner)."""
    assert normalize_text("آمن") == "امن"
    assert normalize_text("أمة") == "امه"  # أ→ا, ة→ه


def test_normalize_text_unifies_ya_and_teh_marbuta():
    assert normalize_text("ى") == "ي"  # alef maksure -> ya
    assert normalize_text("ة") == "ه"  # teh marbuta -> he


def test_normalize_ayah_key_strips_all_alef():
    """S2 agresif: tüm elif (ا) silinmeli — Osmani/standart imla nötrlenir."""
    key = normalize_ayah_key("الحمد لله")
    assert "ا" not in key
    assert "لحمد" in key  # elif silindikten sonra kalan kok


def test_normalize_ayah_key_empty():
    assert normalize_ayah_key("") == ""


def test_normalize_surah_name_drops_article_and_prefix():
    """'al-' artikeli ve 'sure' oneki dusmeli."""
    # "سورة الفاتحة" -> "الفاتحة" -> artikel dusup "فاتحة"
    name = normalize_surah_name("سورة الفاتحة")
    assert "سور" not in name  # 'sure' oneki dustu
    assert not name.startswith("ال")  # artikel dustu


def test_jaccard_similarity_identical():
    assert jaccard_similarity("الحمد", "الحمد") == 1.0


def test_jaccard_similarity_disjoint():
    assert jaccard_similarity("كتاب", "قلم") == 0.0


def test_jaccard_similarity_partial():
    s = jaccard_similarity("الحمد لله", "الحمد")
    assert 0 < s < 1


def test_jaccard_similarity_empty():
    # Bos girdi guard'da 0.0 doner (mevcut davranis).
    assert jaccard_similarity("", "") == 0.0
    assert jaccard_similarity("a", "") == 0.0
