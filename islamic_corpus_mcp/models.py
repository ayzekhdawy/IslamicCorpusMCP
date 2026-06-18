# -*- coding: utf-8 -*-
"""
models.py — MCP araclari icin Pydantic cevap modelleri.

Anti-hallusinasyon: yapilandirilmis cikti, AI'nin ayet uydurmasini onler.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# Kur'an
# ---------------------------------------------------------------------------

class SurahInfo(BaseModel):
    """Sure metaverisi."""
    id: int = Field(description="Sure numarasi (1-114)")
    name_ar: str = Field(description="Arapca sure adi")
    name_tr: str | None = Field(default=None, description="Turkce sure adi")
    name_en: str | None = Field(default=None, description="Ingilizce sure adi")
    type: str | None = Field(default=None, description="Nuzul yeri: meccan | medinan")
    ayah_count: int | None = Field(default=None, description="Suredeki ayet sayisi")


class AyahResult(BaseModel):
    """Tek ayet sonucu."""
    surah_id: int = Field(description="Sure numarasi (1-114)")
    ayah_no: int = Field(description="Sure ici ayet numarasi")
    text_uthmani: str = Field(description="Osmani imla ile ayet metni")
    surah_name_ar: str | None = Field(default=None, description="Arapca sure adi")


class AyahRangeResult(BaseModel):
    """Ayet araligi sonucu."""
    surah_id: int
    surah_name_ar: str | None = None
    ayahs: list[AyahResult] = Field(default_factory=list, description="Ayet listesi")


class QuranSearchResult(BaseModel):
    """Kur'an FULLTEXT arama sonucu."""
    total: int = Field(description="Toplam eslesen ayet sayisi")
    ayahs: list[AyahResult] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Tefsir
# ---------------------------------------------------------------------------

class TafsirResult(BaseModel):
    """Tek tefsir kaydi."""
    id: int = Field(description="Tefsir kayit ID")
    surah_id: int | None = Field(default=None, description="Sure numarasi (eslesmezse null)")
    ayah_no: int | None = Field(default=None, description="Ayet numarasi (eslesmezse null)")
    source_book: str = Field(description="Tefsir kitabi adi")
    text: str = Field(description="Tefsir metni")
    match_status: str = Field(description="Eslesme durumu: matched | fuzzy | unmatched")
    confidence: float | None = Field(default=None, description="Eslesme guven skoru (0-1)")
    surah_name_ar: str | None = Field(default=None, description="Arapca sure adi")


class TafsirBookInfo(BaseModel):
    """Tefsir kitabi metaverisi."""
    source_book: str = Field(description="Tefsir kitabi adi")
    total_entries: int = Field(description="Toplam kayit sayisi")
    matched_entries: int = Field(description="Eslesen kayit sayisi")


class UnmatchedTafsirResult(BaseModel):
    """Eslesmeyen tefsir kaydi."""
    id: int
    raw_surah_name_ar: str | None = None
    raw_ayah_text: str | None = None
    normalized_surah: str | None = None
    source_book: str | None = None
    reason: str | None = None


# ---------------------------------------------------------------------------
# Hadis
# ---------------------------------------------------------------------------

class HadithBookInfo(BaseModel):
    """Hadis kitabi metaverisi."""
    id: int = Field(description="Kitap ID")
    slug: str | None = Field(default=None, description="Kitap kisa adi (orn: bukhari)")
    name_ar: str | None = Field(default=None, description="Arapca kitap adi")
    name_en: str | None = Field(default=None, description="Ingilizce kitap adi")


class HadithResult(BaseModel):
    """Tek hadis kaydi."""
    id: int = Field(description="Hadis ID")
    book_id: int = Field(description="Kitap ID")
    book_slug: str | None = Field(default=None, description="Kitap kisa adi")
    book_name_en: str | None = Field(default=None, description="Kitap Ingilizce adi")
    number: int | None = Field(default=None, description="Kitap ici hadis numarasi")
    text_ar: str | None = Field(default=None, description="Arapca hadis metni")
    text_en: str | None = Field(default=None, description="Ingilizce hadis metni")


class HadithSearchResult(BaseModel):
    """Hadis arama sonucu."""
    total: int = Field(description="Toplam eslesen hadis sayisi")
    hadiths: list[HadithResult] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Meta
# ---------------------------------------------------------------------------

class SurahResolution(BaseModel):
    """Sure adi cozumleme sonucu."""
    surah_id: int = Field(description="Bulunan sure numarasi")
    surah_name_ar: str = Field(description="Arapca sure adi")
    matched_variant: str | None = Field(default=None, description="Eslesen ad varyanti")


class NormalizationResult(BaseModel):
    """Normalizasyon sonucu."""
    original: str = Field(description="Orijinal metin")
    normalized: str = Field(description="normalize_text() ciktisi")
    ayah_key: str = Field(description="normalize_ayah_key() ciktisi (S2 agresif)")


class DatabaseStats(BaseModel):
    """Veritabani istatistikleri."""
    surahs: int = 0
    ayahs: int = 0
    hadith_books: int = 0
    hadiths: int = 0
    tafsir_entries: int = 0
    tafsir_matched: int = 0
    tafsir_fuzzy: int = 0
    tafsir_unmatched: int = 0
    translations: int = 0
