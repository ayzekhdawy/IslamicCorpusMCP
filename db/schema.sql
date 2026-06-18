-- =====================================================================
--  İslami Metin Korpusu — MySQL Şeması (Faz 1: veri temeli)
--  Kur'an + Kütüb-i Tis'a (hadis) + Tefsir
--
--  Tasarım notları:
--   * Motor: InnoDB (FK + transaction + FULLTEXT desteği için).
--   * Karakter seti: utf8mb4 / utf8mb4_unicode_ci  (Arapça tam destek).
--   * Kanonik omurga: quran_surah + quran_ayah  (sayısal surah_id, ayah_no).
--   * Arapça metin alanlarında FULLTEXT index kuruldu. Arapça boşlukla
--     ayrılan bir dil olduğu için varsayılan parser çalışır; alt-dize /
--     kök araması gerekirse ilgili index NGRAM parser'a çevrilebilir
--     (yorumlarda WITH PARSER ngram alternatifi belirtildi).
--   * Bu fazda BİLİNÇLİ boş bırakılanlar: hadith_ayah, hadith.grade,
--     text_tr alanları (telif kararı kullanıcıda).
-- =====================================================================

SET NAMES utf8mb4;
SET FOREIGN_KEY_CHECKS = 0;

-- ---------------------------------------------------------------------
-- 1) KUR'AN — KANONİK OMURGA
-- ---------------------------------------------------------------------

DROP TABLE IF EXISTS quran_surah;
CREATE TABLE quran_surah (
    id        SMALLINT UNSIGNED NOT NULL,            -- 1..114 (kanonik surah_id)
    name_ar   VARCHAR(100)  NOT NULL,                -- Arapça ad (ör. الفاتحة)
    name_tr   VARCHAR(100)  NULL,                    -- Türkçe ad (ör. Fâtiha)
    name_en   VARCHAR(100)  NULL,                    -- İngilizce ad (ör. Al-Fatihah)
    type      ENUM('meccan','medinan') NULL,         -- nüzul yeri
    ayah_count SMALLINT UNSIGNED NULL,               -- sûredeki ayet sayısı (doğrulama için)
    PRIMARY KEY (id),
    KEY idx_surah_name_ar (name_ar)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Arapça sure adı -> surah_id eşlemesi için ALIAS lookup tablosu.
-- Tefsir seti sureyi Arapça adıyla tutuyor; yazım/diakritik farkları
-- olabilir. name_normalized üzerinden eşleşme yapılır.
DROP TABLE IF EXISTS surah_name_alias;
CREATE TABLE surah_name_alias (
    id              INT UNSIGNED NOT NULL AUTO_INCREMENT,
    surah_id        SMALLINT UNSIGNED NOT NULL,
    name_variant    VARCHAR(150) NOT NULL,           -- kaynaktaki ham ad
    name_normalized VARCHAR(150) NOT NULL,           -- normalize edilmiş ad (eşleşme anahtarı)
    source          VARCHAR(60)  NULL,               -- bu varyant hangi kaynaktan
    PRIMARY KEY (id),
    KEY idx_alias_surah (surah_id),
    KEY idx_alias_norm  (name_normalized),
    CONSTRAINT fk_alias_surah FOREIGN KEY (surah_id)
        REFERENCES quran_surah(id) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

DROP TABLE IF EXISTS quran_ayah;
CREATE TABLE quran_ayah (
    id              INT UNSIGNED NOT NULL AUTO_INCREMENT,
    surah_id        SMALLINT UNSIGNED NOT NULL,
    ayah_no         SMALLINT UNSIGNED NOT NULL,       -- sûre içi ayet no
    text_uthmani    TEXT NOT NULL,                    -- Osmani imla (orijinal)
    text_normalized TEXT NOT NULL,                    -- S2 normalize (eslesme anahtari) (eşleşme anahtarı)
    PRIMARY KEY (id),
    UNIQUE KEY uq_ayah (surah_id, ayah_no),           -- kanonik anahtar
    KEY idx_ayah_surah (surah_id),
    CONSTRAINT fk_ayah_surah FOREIGN KEY (surah_id)
        REFERENCES quran_surah(id) ON DELETE CASCADE ON UPDATE CASCADE,
    FULLTEXT KEY ft_ayah_uthmani   (text_uthmani),
    FULLTEXT KEY ft_ayah_normalized (text_normalized)
    -- Alt-dize araması gerekirse:
    --   ALTER TABLE quran_ayah DROP INDEX ft_ayah_normalized,
    --     ADD FULLTEXT KEY ft_ayah_normalized (text_normalized) WITH PARSER ngram;
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

DROP TABLE IF EXISTS quran_translation;
CREATE TABLE quran_translation (
    id        INT UNSIGNED NOT NULL AUTO_INCREMENT,
    surah_id  SMALLINT UNSIGNED NOT NULL,
    ayah_no   SMALLINT UNSIGNED NOT NULL,
    lang      CHAR(2) NOT NULL,                       -- ISO 639-1: 'tr','en','ar',...
    source    VARCHAR(120) NOT NULL,                  -- çeviri kaynağı / mütercim
    text      TEXT NOT NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uq_translation (surah_id, ayah_no, lang, source),
    KEY idx_tr_lang (lang),
    KEY idx_tr_ayah (surah_id, ayah_no),
    CONSTRAINT fk_tr_ayah FOREIGN KEY (surah_id, ayah_no)
        REFERENCES quran_ayah(surah_id, ayah_no) ON DELETE CASCADE ON UPDATE CASCADE,
    FULLTEXT KEY ft_translation_text (text)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ---------------------------------------------------------------------
-- 2) TEFSİR
-- ---------------------------------------------------------------------

DROP TABLE IF EXISTS tafsir;
CREATE TABLE tafsir (
    id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    surah_id     SMALLINT UNSIGNED NULL,              -- eşleşmeyince NULL kalabilir
    ayah_no      SMALLINT UNSIGNED NULL,
    source_book  VARCHAR(200) NOT NULL,               -- tafsir_book
    text         MEDIUMTEXT NOT NULL,                 -- tafsir_content
    match_status ENUM('matched','fuzzy','unmatched') NOT NULL DEFAULT 'unmatched',
    confidence   DECIMAL(4,3) NULL,                   -- fuzzy=0.800..1.000; matched=1.000
    PRIMARY KEY (id),
    KEY idx_tafsir_ayah  (surah_id, ayah_no),
    KEY idx_tafsir_book  (source_book),
    KEY idx_tafsir_status(match_status),
    -- NOT: FK gevşek tutuldu; eşleşmeyen satırların da tabloda kalması
    -- gerekiyor (match_status='unmatched', surah_id NULL).
    CONSTRAINT fk_tafsir_ayah FOREIGN KEY (surah_id, ayah_no)
        REFERENCES quran_ayah(surah_id, ayah_no) ON DELETE SET NULL ON UPDATE CASCADE,
    FULLTEXT KEY ft_tafsir_text (text)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Eşleşmeyen tefsir satırlarının HAM hâlini (orijinal Arapça sure adı +
-- ayet metni) saklayan staging tablosu. SİLME/TAHMİN yok; sonradan
-- elle/yarı-otomatik mutabakat için ayrı tutulur.
DROP TABLE IF EXISTS tafsir_unmatched_raw;
CREATE TABLE tafsir_unmatched_raw (
    id                   BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    tafsir_id            BIGINT UNSIGNED NULL,         -- ilgili tafsir.id (varsa)
    raw_surah_name_ar    VARCHAR(150) NULL,            -- kaynaktaki Arapça sure adı
    raw_ayah_text        MEDIUMTEXT NULL,              -- kaynaktaki ayet metni (ham)
    ayah_text_normalized MEDIUMTEXT NULL,             -- S2 normalize edilmiş hâli
    normalized_surah     VARCHAR(150) NULL,            -- normalize sûre adı (lookup için)
    source_book          VARCHAR(200) NULL,
    reason               VARCHAR(120) NULL,            -- 'surah_not_found','ayah_text_no_match','fuzzy_no_match',...
    PRIMARY KEY (id),
    KEY idx_unmatched_surah (raw_surah_name_ar),
    KEY idx_unmatched_norm  (normalized_surah),
    CONSTRAINT fk_unmatched_tafsir FOREIGN KEY (tafsir_id)
        REFERENCES tafsir(id) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ---------------------------------------------------------------------
-- 3) HADİS (Kütüb-i Tis'a)
-- ---------------------------------------------------------------------

DROP TABLE IF EXISTS hadith_book;
CREATE TABLE hadith_book (
    id       SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT,
    slug     VARCHAR(60)  NULL,                        -- hadith-json bookId (ör. 'bukhari')
    name_ar  VARCHAR(150) NULL,
    name_en  VARCHAR(150) NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uq_book_slug (slug)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

DROP TABLE IF EXISTS hadith;
CREATE TABLE hadith (
    id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    book_id     SMALLINT UNSIGNED NOT NULL,
    chapter_id  INT UNSIGNED NULL,                     -- hadith-json chapterId
    number      INT UNSIGNED NULL,                     -- kitap içi hadis no
    text_ar     MEDIUMTEXT NULL,                       -- arabic
    text_en     MEDIUMTEXT NULL,                       -- english.text
    text_tr     MEDIUMTEXT NULL,                       -- BU FAZDA BOŞ (telif kararı kullanıcıda)
    grade       VARCHAR(60) NULL,                      -- BU FAZDA BOŞ (kaynak netleşince)
    PRIMARY KEY (id),
    KEY idx_hadith_book (book_id),
    KEY idx_hadith_book_num (book_id, number),
    KEY idx_hadith_chapter (chapter_id),
    CONSTRAINT fk_hadith_book FOREIGN KEY (book_id)
        REFERENCES hadith_book(id) ON DELETE CASCADE ON UPDATE CASCADE,
    FULLTEXT KEY ft_hadith_ar (text_ar),
    FULLTEXT KEY ft_hadith_en (text_en)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Ravi / isnad (LK-Hadith-Corpus'tan doldurulabildiği kadar)
DROP TABLE IF EXISTS narrator;
CREATE TABLE narrator (
    id      INT UNSIGNED NOT NULL AUTO_INCREMENT,
    name_ar VARCHAR(255) NOT NULL,
    PRIMARY KEY (id),
    KEY idx_narrator_name (name_ar)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

DROP TABLE IF EXISTS hadith_narrator;
CREATE TABLE hadith_narrator (
    hadith_id   BIGINT UNSIGNED NOT NULL,
    narrator_id INT UNSIGNED NOT NULL,
    position    SMALLINT UNSIGNED NOT NULL,            -- isnad zincirindeki sıra
    PRIMARY KEY (hadith_id, narrator_id, position),
    KEY idx_hn_narrator (narrator_id),
    CONSTRAINT fk_hn_hadith FOREIGN KEY (hadith_id)
        REFERENCES hadith(id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_hn_narrator FOREIGN KEY (narrator_id)
        REFERENCES narrator(id) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ---------------------------------------------------------------------
-- 4) HADİS–AYET BAĞI  (BU FAZDA BOŞ — sadece tablo)
-- ---------------------------------------------------------------------

DROP TABLE IF EXISTS hadith_ayah;
CREATE TABLE hadith_ayah (
    id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    hadith_id     BIGINT UNSIGNED NOT NULL,
    surah_id      SMALLINT UNSIGNED NOT NULL,
    ayah_no       SMALLINT UNSIGNED NOT NULL,
    relation_type VARCHAR(40) NULL,                    -- 'quote','reference','allusion',...
    confidence    DECIMAL(4,3) NULL,                   -- 0.000..1.000
    PRIMARY KEY (id),
    KEY idx_ha_hadith (hadith_id),
    KEY idx_ha_ayah   (surah_id, ayah_no),
    CONSTRAINT fk_ha_hadith FOREIGN KEY (hadith_id)
        REFERENCES hadith(id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_ha_ayah FOREIGN KEY (surah_id, ayah_no)
        REFERENCES quran_ayah(surah_id, ayah_no) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

SET FOREIGN_KEY_CHECKS = 1;
