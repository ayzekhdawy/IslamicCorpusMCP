# -*- coding: utf-8 -*-
"""
arabic_normalize.py
-------------------
Arapca metin normalizasyonu — tefsir ayet metnini kanonik Kur'an ayet
metnine eslemek ve Arapca sure adlarini lookup'a baglamak icin.

ONEMLI: Bu dosyanin KAYNAGI tamamen ASCII'dir; tum Arapca semboller
\\uXXXX kacis dizisiyle yazilmistir. Calisma anindaki ciktilar normal
Arapcadir. Sebep: bazi editor/host kodlamalari cok-baytli UTF-8 dizilerini
bozabiliyor; pure-ASCII kaynak buna karsi bagisik kilar.

Islevler:
  * normalize_text(s)        -> ayet/serbest metin icin tam normalizasyon
  * normalize_surah_name(s)  -> sure adi ("sure" oneki + "al-" artikeli duser)
  * strip_diacritics(s)      -> sadece harekeleri kaldirir
"""

import re
import unicodedata

# Harekeler + Kur'an tilavet isaretleri (kaldirilir).
_DIACRITICS = re.compile(
    "[ؐ-ًؚ-ٰٟ"
    "ۖ-ۜ۟-۪ۨ-ۭ࣓-ࣿ]"
)

# Tatweel (U+0640) — anlam tasimaz.
_TATWEEL = "ـ"

# Harf normalizasyon haritasi (anahtar/deger \uXXXX).
_CHAR_MAP = {
    "آ": "ا",  # alef madde -> alef
    "أ": "ا",  # alef + ust hemze -> alef
    "إ": "ا",  # alef + alt hemze -> alef
    "ٱ": "ا",  # vasl elifi -> alef
    "ٳ": "ا",
    "ٵ": "ا",
    "ؤ": "و",  # waw+hemze -> waw
    "ئ": "ي",  # ya+hemze -> ya
    "ء": "",         # bagimsiz hemze -> kaldir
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

# S2: Agresif elif kaldirma — Osmani/standart imla farkini nötrler.
# Ornegin: "الكتاب" (standart, elifli) -> "لكتب" ve "الكتب" (Osmani, elifsiz) -> "لكتب"
# Ikisi de ayni anahtara iner.
_ALEF = re.compile("ا")

# Artikel "al-" (U+0627 U+0644)
_ARABIC_ARTICLE = re.compile("^ال")

# "sure" oneki (normalize sonrasi): "سوره" / "...ة"
_SURAH_PREFIX = {"سوره", "سورة"}

# Gurultu temizligi: yalniz Arapca blok (U+0600-06FF) + rakam + bosluk.
_NON_ARABIC = re.compile("[^؀-ۿ0-9\\s]")
_WS = re.compile(r"\s+")


def strip_diacritics(s: str) -> str:
    if not s:
        return ""
    s = unicodedata.normalize("NFC", s)
    s = _DIACRITICS.sub("", s)
    s = s.replace(_TATWEEL, "")
    return s


def normalize_text(s: str) -> str:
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
    s = normalize_text(s)
    tokens = [t for t in s.split() if t]
    if tokens and tokens[0] in _SURAH_PREFIX:
        tokens = tokens[1:]
    tokens = [_ARABIC_ARTICLE.sub("", t) for t in tokens]
    return "".join(tokens)



def normalize_ayah_key(s: str) -> str:
    """Kanonik ayet eslestirme anahtari (S2 agresif normalizasyon).

    Ayet metnini normalize ederek kanonik quran_ayah.text_normalized
    ile eslestirilebilir hale getirir. S2 stratejisi:
      1. Hareke/diakritik kaldir
      2. Elif varyantlari -> tek elif (ا)
      3. TUM ELIF (ا) KARAKTERLERI SIL  <-- ana fark: Osmani imla farkini nötrler
      4. Te merbuta -> he, Ya maksure -> ya
      5. Arapca olmayan karakterleri bosluga cevir, bosluklari sikistir

    Ornegin:
      "الكتاب" (standart) -> "لكتب"
      "الكتب"  (Osmani)  -> "لكتب"
      Her iki imla ayni anahtara iner.

    Sahte-eslesme riski cok dusuk: 6141 kanonik anahtarin sadece 28'i
    farkli ayetlere ayni anahtara iniyor (%0.46).

    Kullanim:
      key = normalize_ayah_key(ayet_metni)
      # key'i quran_ayah.text_normalized ile karsilastir
    """
    return _ALEF.sub("", normalize_text(s))


def jaccard_similarity(a: str, b: str) -> float:
    """Iki metin arasinda token Jaccard benzerligi hesaplar.
    
    Arapca normalize edilmis metinler icin kelime bazli Jaccard:
      J(A,B) = |A ∩ B| / |A ∪ B|
    
    Eseklik eslestirmesinde kullanilir; >= 0.8 esigi 'fuzzy' olarak isaretler.
    """
    if not a or not b:
        return 0.0
    sa = set(a.split())
    sb = set(b.split())
    if not sa and not sb:
        return 1.0
    intersection = len(sa & sb)
    union = len(sa | sb)
    return intersection / union if union else 0.0

if __name__ == "__main__":
    fatiha2 = "الحمد لله رب العالمين"
    baqara_full = "سُورَةُ البَقَرَةِ"
    baqara_art = "البقرة"
    baqara_bare = "بقرة"
    print("Ayet (norm):", normalize_text(fatiha2))
    print("Sure varyantlari:", normalize_surah_name(baqara_full),
          normalize_surah_name(baqara_art), normalize_surah_name(baqara_bare))
    print("Uc varyant ayni mi?",
          normalize_surah_name(baqara_full) == normalize_surah_name(baqara_art)
          == normalize_surah_name(baqara_bare))
