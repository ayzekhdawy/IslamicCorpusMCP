# Security Policy

Bu açık kaynak MCP sunucusu, Kur'an / hadis / tefsir korpusunu model bağlamlı
protokol (MCP) üzerinden **çok kullanıcılı** erişime sunar. Güvenlik birinci
önceliktir. Bu dosya bilinen sınırları ve önerilen dağıtım şeklini açıklar.

## Supported versions

Yalnızca en son yayınlanan sürüm desteklenir.

## Reporting a vulnerability

Güvenlik açığı bulursanız **lütfen public issue açmayın**. Şuraya e-posta /
private advisory gönderin: repository Security sekmesi → "Report a
vulnerability". Sorunu doğrulamadan 90 gün yayın yapmamanız rica olunur.

## Threat model & mitigations

### 1. Kimlik doğrulama (Authentication)
- **Remote transport (SSE / streamable-http) zorunlu Bearer token gerektirir**
  (`MCP_AUTH_TOKEN`). Token yoksa sunucu `exit(1)` ile başlamaz — kimse
  yanlışlıkla korumasız bir uç noktayı dışa açamaz.
- Token doğrulaması **sabit-zamanlı** (`hmac.compare_digest`) — timing attack
  önlenir.
- Token **asla kaynak koda gömülmez** — yalnızca ortam değişkeni.
- **stdio transport auth kullanmaz** (yerel istemci, güvenli kanal).

### 2. SQL injection
- Tüm sorgular **parametrize** (`%s` placeholder). Kullanıcı girdisi hiçbir
  SQL string'ine doğrudan eklenmez. f-string'ler yalnızca sabit kolon/adlandırma
  için kullanılır.

### 3. Veritabanı yetkisi
- Varsayılan kullanıcı `islam_readonly`. `root` ile başlatılırsa runtime uyarısı
  verilir.
- Önerilen:
  ```sql
  CREATE USER 'islam_readonly'@'%' IDENTIFIED BY '<parola>';
  GRANT SELECT ON islam_corpus.* TO 'islam_readonly'@'%';
  FLUSH PRIVILEGES;
  ```

### 4. Girdi doğrulama (Input validation)
- Tüm tool wrapper'larda Pydantic `Field` kısıtları: `surah_id ∈ [1,114]`,
  `book_id ∈ [1,9]`, `limit ∈ [1,100]`, `query` uzunluk sınırı, vb. Geçersiz
  girdi → 422/ValueError (crash yok).
- Semantik doğrulama: `mode ∈ {normalized, uthmani}`, `lang ∈ {ar, en}`,
  `match_status ∈ {matched, fuzzy, unmatched}`.

### 5. CORS
- Varsayılan **deny-all**. `MCP_CORS_ORIGINS` ile yalnızca açıkça listelenen
  origin'lere izin verilir. Boş bırakılırsa `Access-Control-Allow-Origin`
  header gönderilmez.

### 6. Rate limiting
- IP bazlı token-bucket (`MCP_RATE_LIMIT_REQUESTS` / `MCP_RATE_LIMIT_WINDOW`).
- **Sınırlama:** Tek-process, bellek-içi sayaçlar. Multi-worker (`uvicorn
  --workers>1`) veya yatay ölçekleme için Redis tabanlı limiter gerekir
  (gelecek çalışma). Production'da tek worker veya reverse-proxy arkasında
  kullanın.

### 7. TLS / HTTPS
- Self-signed `--https` modu **kaldırıldı**. Üretimde TLS, bir reverse-proxy
  (Caddy / nginx / fly.io / Railway yönetilen TLS) arkasında sağlanmalıdır.
- Sunucu düz HTTP dinler; proxy TLS sonlandırır ve `X-Forwarded-For` gönderir.

### 8. Anti-hallucination
- Yapılandırılmış Pydantic çıktı modelleri. Prompt'lar her adımda veriyi
  araçlardan getirmeyi, uydurmamayı söyler. Bu, güvenlik değil doğruluk
  kontrolüdür ama korpus bütünlüğü için kritik.

## Bilinen sınırlamalar (acknowledged)

| Sınırlama | Durum |
|-----------|-------|
| Rate limit tek-process | Belgelendi; multi-worker = Redis (gelecek) |
| IP kaynağı `X-Forwarded-For` | Reverse-proxy arkasında güvenilir; proxy yoksa sahte olabilir |
| Bearer token = paylaşılan secret | OAuth akışı gerekmiyorsa uygun; çok ekip için kısa ömürlü token rotasyonu öner |

## Dağıtım kontrol listesi

- [ ] `MCP_AUTH_TOKEN` güçlü rastgele değer (`secrets.token_urlsafe(32)`)
- [ ] DB kullanıcısı `islam_readonly` (yalnızca `SELECT`)
- [ ] `MCP_CORS_ORIGINS` yalnızca gereken origin'ler
- [ ] Reverse-proxy TLS sonlandırıyor
- [ ] Rate limit değerleri trafik seviyesine ayarlı
- [ ] `.env` commit edilmedi (`.gitignore` kapsıyor)
- [ ] Log'larda token dump edilmiyor (middleware token loglamaz)