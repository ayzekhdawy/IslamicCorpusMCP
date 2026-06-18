# -*- coding: utf-8 -*-
"""
normalize.py — MCP sorgu katmani icin Arapca metin normalizasyonu.

ingest/arabic_normalize.py'nin bagimsiz kopyasi. MCP sunucusu ingest
bagimliligina sahip olmadan calisabilmeli.

Islevler:
  * normalize_text(s)        -> ayet/serbest metin icin tam normalizasyon
  * normalize_surah_name(s)  -> sure adi ("sure" oneki + "al-" artikeli duser)
  * normalize_ayah_key(s)    -> S2 agresif (elif silme) ayet eslestirme anahtari
  * jaccard_similarity(a, b) -> token Jaccard benzerligi
  * strip_diacritics(s)      -> sadece harekeleri kaldirir
"""

import re
import unicodedata

# Harekeler + Kur'an tilavet isaretleri (kaldirilir).
_DIACRITICS = re.compile(
    "[ؐ-ًؚ-ٰٟ"
    "ۖ-ۜ۟-ۤۧ-۪ۨ-ۭ"
    "ࣔ-ࣿ]"
)

# Tatweel (U+0640) — anlam tasimaz.
_TATWEEL = "ـ"

# Harf normalizasyon haritasi.
_CHAR_MAP = {
    "آ": "ا",  # alef madde -> alef
    "أ": "ا",  # alef + ust hemze -> alef
    "إ": "ا",  # alef + alt hemze -> alef
    "ٱ": "ا",  # vasl elifi -> alef
    "ڳ": "ا",
    "ٵ": "ا",
    "ؤ": "و",  # waw+hemze -> waw
    "ئ": "ي",  # ya+hemze -> ya
    "ء": None,       # bagimsiz hemze -> kaldir
    "ى": "ي",  # alef maksure -> ya
    "ی": "ي",  # farsca ya -> ya
    "ة": "ه",  # te merbuta -> he
    "ک": "ك",  # farsca kef -> kef
    "گ": "ك",  # gaf -> kef
    "٠": "0", "١": "1", "٢": "2", "٣": "3",
    "٤": "4", "٥": "5", "٦": "6", "٧": "7",
    "٨": "8", "٩": "9",
}
_TRANSLATION = {ord(k): (v if v else None) for k, v in _CHAR_MAP.items()}

# S2: Agresif elif kaldirma.
_ALEF = re.compile("ا")

# Artikel "al-" (alef + lam)
_ARABIC_ARTICLE = re.compile("^ال")

# "sure" oneki (normalize sonrasi).
_SURAH_PREFIX = {"سوره", "سورة"}

# Gurultu temizligi: yalniz Arapca blok + rakam + bosluk.
_NON_ARABIC = re.compile("[^؀-ۿ0-9\\s]")
_WS = re.compile(r"\s+")


def strip_diacritics(s: str) -> str:
    """Hareke ve tilavet isaretlerini kaldirir."""
    if not s:
        return ""
    s = unicodedata.normalize("NFC", s)
    s = _DIACRITICS.sub("", s)
    s = s.replace(_TATWEEL, "")
    return s


def normalize_text(s: str) -> str:
    """Arapca metin icin tam normalizasyon: NFC + hareke + harf map + gurultu."""
    if not s:
        return ""
    s = unicodedata.normalize("NFC", s)
    s = _DIACRITICS.sub("", s)
    s = s.replace(_TATWEEL, "")
    s = s.translate(_TRANSLATION)
    s = _NON_ARABIC.sub(" ", s)
    s = _WS.sub(" ", s).strip()
    return s


def normalize_surah_name(s: str) -> str:
    """Sure adi icin normalizasyon: 'sure' oneki + 'al-' artikeli duser."""
    s = normalize_text(s)
    tokens = [t for t in s.split() if t]
    if tokens and tokens[0] in _SURAH_PREFIX:
        tokens = tokens[1:]
    tokens = [_ARABIC_ARTICLE.sub("", t) for t in tokens]
    return "".join(tokens)


def normalize_ayah_key(s: str) -> str:
    """Kanonik ayet eslestirme anahtari (S2 agresif normalizasyon).

    normalize_text() ciktisindaki TUM elif (ا) karakterlerini siler.
    Osmani/standart imla farkini nötrler.
    """
    return _ALEF.sub("", normalize_text(s))


def jaccard_similarity(a: str, b: str) -> float:
    """Iki metin arasinda token Jaccard benzerligi hesaplar."""
    if not a or not b:
        return 0.0
    sa = set(a.split())
    sb = set(b.split())
    if not sa and not sb:
        return 1.0
    intersection = len(sa & sb)
    union = len(sa | sb)
    return intersection / union if union else 0.0
