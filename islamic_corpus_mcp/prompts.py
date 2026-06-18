# -*- coding: utf-8 -*-
"""
prompts.py — MCP calisma akisi prompt'lari.

Her prompt, AI asistanina adim adim ne yapmasi gerektigini soyler.
Anti-hallusinasyon: Her adimda veriyi araclardan getir, uydurma.
"""

from __future__ import annotations

STUDY_AYAH = """Bir Kur'an ayetini derinlemesine incele.

Ayet: {surah_id}:{ayah_no}

Adimlar:
1. fetch_ayah araciyla ayetin Osmani metnini getir.
2. fetch_tafsir araciyla tum tefsir kaynaklarini getir (eslesenler).
3. Eger ayet Arapca kelimeler iceriyorsa, search_quran ile ilgili diger ayetleri bul.
4. Sonuclari derleyip: ayet metni, tefsir ozetleri ve iliskili ayetler bir rapor sun.

ONEMLI: Ayet metnini asla uydurma, her zaman fetch_ayah'dan getir.
"""

COMPARE_TAFSIRS = """Bir ayetin farkli tefsir kaynaklarindaki yorumlarini karsilastir.

Ayet: {surah_id}:{ayah_no}

Adimlar:
1. fetch_ayah araciyla ayetin Osmani metnini getir.
2. fetch_tafsir araciyla tum tefsir kaynaklarini getir (source_book filtresi olmadan).
3. Her tefsir kaynagini ayri ayri ozetle.
4. Ortak temalar ve farkliliklari vurgula.

ONEMLI: Tefsir metinlerini asla uydurma, her zaman fetch_tafsir'dan getir.
"""

SURAH_OVERVIEW = """Bir Kur'an suresinin genel bakisini sun.

Sure numarasi: {surah_id}

Adimlar:
1. get_surah_info araciyla surenin metaverisini ve ayet listesini getir.
2. list_tafsir_books araciyla mevcut tefsir kaynaklarini kontrol et.
3. Surenin ilk ve son ayetlerini fetch_ayah ile getir.
4. get_db_stats araciyla veritabani kapsam hakkinda bilgi al.

Sunum: Surenin ismi, nuzul yeri, ayet sayisi, baslangic ve bitis ayetleri,
temel temalar (varsa tefsirlerden).

ONEMLI: Tum bilgiyi araclardan getir, uydurma.
"""

HADITH_ANALYSIS = """Bir hadisi bul ve analiz et.

Kitap: {book_id}, Hadis no: {number}

Adimlar:
1. fetch_hadith araciyla hadisin Arapca ve Ingilizce metnini getir.
2. Eger hadiste Kur'an ayetine atif varsa, fetch_ayah ile ilgili ayetleri getir.
3. search_hadith ile ayni konudaki diger hadisleri bul.
4. Hadisin metnini, kaynagini ve ilgili ayetleri raporla.

ONEMLI: Hadis metnini asla uydurma, her zaman fetch_hadith'den getir.
"""
