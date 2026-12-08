# Reachsmith Lead Engine

Niş + konum → karar verici e-postaları, sinyaller ve skor. Apollo'ya bağımlılığı azaltmak için kendi lead motorumuz.
**Bu uygulama HİÇBİR ZAMAN e-posta göndermez.** Çıktı: SQLite + CSV + Excel (`output/`).

Akış: kaynak (OSM / Google Places) → önbellek → exclude/zincir/tekrar elemesi → site tarama (robots.txt'ye uyar) → kural tabanlı karar verici → e-posta bulma → doğrulama (kota korumalı) → sinyaller → skor → CSV + Excel.

## Kurulum (PowerShell)

```powershell
cd C:\Users\berat\Projects\reachsmith-engine
python -m venv venv
.\venv\Scripts\Activate.ps1          # script engeli: Set-ExecutionPolicy -Scope Process Bypass
pip install -r requirements.txt
.\scripts\fix_sqlalchemy_pyd.ps1     # yalnızca "Uygulama Denetimi ... engelledi" hatası alırsan
Copy-Item .env.example .env          # sonra .env'i düzenle
.\venv\Scripts\python.exe -m pytest -q
```

## Web arayüzü (yerel)
Komut satırı yerine tarayıcıdan kullanmak için:

```powershell
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt   # ilk sefer (flask eklendi)
python web.py                     # http://127.0.0.1:5000 açılır; kapatmak: Ctrl+C
```

Arayüz `run.py`'yi arka planda çalıştırır, aynı korumalar geçerlidir: önce "Tahmin et" (dry-run), ücretli servis (Google Places / ücretli doğrulayıcı) seçiliyse onay kutusu olmadan çalışmaz. Geçmiş, skora göre sıralı lead tablosu ve CSV/Excel indirme vardır. Yalnız bu bilgisayardan erişilir (127.0.0.1). Kod: `webui/`.

### Arayüzdeki diğer sayfalar
- **Hariç tut:** `exclude.csv`'yi tarayıcıdan düzenle; bir çalıştırmanın tüm firmalarını tek tıkla ekle.
- **Ayarlar:** hangi API anahtarı var, bu ayki kota kullanımı, çalıştırma başı harcama tavanları.
- **Profil kaydet:** yeni arama formundaki ayarları `profiles/<ad>.yaml` olarak sakla.

## Haiku ile karar verici (isteğe bağlı, ÜCRETLİ, varsayılan KAPALI)
Kural tabanlı çıkarıcı isim bulamazsa Claude Haiku (`claude-haiku-5-5`) site metninden karar vericiyi bulur.
`.env`: `ANTHROPIC_API_KEY=...` ve ya `LLM_DECISION_MAKER=on` ya da tek çalıştırma için `python run.py ... --llm`
(arayüzde onay kutusu). Tavanlar: `MAX_LLM_CALLS_PER_RUN=20`, `MAX_LLM_USD_PER_RUN=0.05`. Modelin döndürdüğü isim
sitede geçmiyorsa kullanılmaz.

## Komutlar

```powershell
python run.py --niche "commercial cleaning" --location "Phoenix, AZ" --limit 20 --source osm
python run.py --profile phoenix_cleaning              # profiles/phoenix_cleaning.yaml
python run.py --profile phoenix_cleaning --dry-run    # istek atmadan tahmini istek/kredi/maliyet
python run.py --profile denver_law --include-chains   # zincirleri de dahil et
python run.py history                                 # çalıştırma geçmişi
python run.py compare-apollo --apollo apollo.csv      # Apollo karşılaştırması → RESULTS.md'ye eklenir
python run.py instantly-export --run 3                # Instantly dry-run (kapalı; aşağıya bak)
```

Başlıca bayraklar: `--limit` (konum başına), `--source osm|google_places`, `--verifier reoon|millionverifier|zerobounce|free|none|auto`, `--exclude exclude.csv`, `--grid N` (Places büyük bölge n×n grid), `--no-cache`, `--no-xlsx`, `--out`, `--db`.

### Profiller (`profiles/*.yaml`)
```yaml
niche: law firm
locations: ["Denver, CO"]       # birden çok olabilir; limit her konum için
source: osm
limit: 20
keywords: ["attorney at law"]   # ek ad kelimeleri (OSM)
target_titles: ["managing partner", owner]   # karar verici seçiminde öne çıkar
weights: {no_online_booking: 20}              # skor ağırlıklarını bu profilde ez
filters: {exclude_chains: true, min_rating: 4.0, min_reviews: 10, require_decision_maker: false, min_score: 0}
```

### exclude.csv
`Copy-Item exclude.example.csv exclude.csv`. İçindeki e-postalar ve domainler (alt alanlar dahil) çıktıya girmez; domainler taranmaz, engelli adresler doğrulanmaz (kredi harcanmaz). `exclude.csv` git'e girmez.

### Çıktı sütunları
`email, first_name, last_name, company_name, website` (Instantly sütun adları) + `domain, phone, address, city, state, category, rating, review_count, title, email_status, email_source, icp_fit, score, top_signal, score_reasons, signals, sources, is_chain, cost_usd, found_at`. Skora göre sıralı. Excel: sabit başlık, filtreli, okunaklı genişlikler.
**E-posta durumları:** `valid` / `catch_all` (ücretli doğrulayıcı), `mx_ok` (yalnız sözdizimi+MX; posta kutusunu kanıtlamaz), `unverified` (doğrulama kapalı veya kredi bitti). `email_source=pattern` = tahmin.

## Skor ve sinyaller
`scoring.yaml`: ağırlıklar, eşikler, `top_signal` ifadeleri (en/tr; `SIGNAL_LANG`). Skor = açık sinyallerin ağırlıkları + iletişim kalitesi, 0–100.
Ücretsiz sinyaller: online randevu yok, canlı chat yok, iletişim formu yok, kariyer sayfasında açık ilan, site güncel değil (telif yılı), mobil uyumsuz, SSL yok; Google puanı/yorum sayısı düşük (Places); yeni kurulmuş firma (Colorado sicili çalışır; AZ/UT/TX iskelet). Ücretli/belirsiz sinyaller (`signals/paid.py`) kapalı iskelet.

## .env anahtarları

| Anahtar | Ne işe yarar |
|---|---|
| `GOOGLE_PLACES_API_KEY` | Google Cloud → Places API (New). Boşsa Places kapalı. Faturalandırma + bütçe uyarısı aç. |
| `REOON_API_KEY` | Reoon hesabı → API anahtarı. `VERIFIER=reoon`. |
| `MILLIONVERIFIER_API_KEY`, `ZEROBOUNCE_API_KEY` | Alternatif doğrulayıcılar (iskelet + mock testli). |
| `VERIFIER` | `reoon`, `millionverifier`, `none` (doğrulama yok → `unverified`), `free` (MX), `auto` |
| `INSTANTLY_API_KEY` | Boşsa Instantly modülü tamamen kapalı. |
| `MAX_PLACES_REQUESTS_PER_RUN` (10), `MAX_VERIFICATIONS_PER_RUN` (20) | Çalışma başına sert üst sınırlar |
| `PLACES_MONTHLY_LIMIT` (1000), `REOON_MONTHLY_LIMIT` (600), `REOON_DAILY_LIMIT` (100) | Aylık/günlük sert sınırlar (ücretsiz plan) |
| `REOON_MODE` | `power` (catch-all tespiti) veya `quick` |
| `CACHE_TTL_DAYS` (30), `PLACES_CACHE_TTL_DAYS` (7) | Önbellek süreleri |
| `SIGNAL_LANG` | `en` / `tr` |
| `USER_AGENT`, `CRAWL_DELAY_SECONDS`, `HTTP_TIMEOUT_SECONDS`, `DATABASE_URL`, `COST_*` | Nezaket ve maliyet ayarları |

## Maliyet korumaları ve ücretsiz kotalar
- Her Places isteği (sayfa dahil) ve her doğrulama kredisi `usage_events` tablosunda sayılır (çalışma/gün/ay). Aylık kotanın %80'inde uyarı; sınırda durur (Places: kısmi sonuç; doğrulama: kalan adresler `unverified`). `--dry-run` tahmini gösterir; her çalışma sonunda harcanan istek/kredi özeti basılır; geçmişte `python run.py history`.
- **Google Places (New) Text Search:** İstenen alanlar `id, displayName, formattedAddress, websiteUri, nationalPhoneNumber, rating, userRatingCount, primaryTypeDisplayName, location` (yorum metni, fotoğraf vb. istenmez). Website/telefon/puan/yorum sayısı alanları **Text Search Enterprise** SKU'sunu tetikler (varsayım; Google faturalama ekranından doğrula). Google belgelerine göre Enterprise SKU: **ayda 1000 ücretsiz istek**, sonrası ~**35 USD / 1000 istek**. Sayfalama her sayfa için ayrı istektir (20 sonuç/sayfa, en fazla 3 sayfa/sorgu). Varsayılan `MAX_PLACES_REQUESTS_PER_RUN=10` ≈ en fazla ~200 sonuç. Güncel fiyat/kotayı Google Maps Platform fiyat sayfasından kontrol et.
- **Reoon:** ücretsiz plan ~600 kredi/ay (sağlayıcı ifadesi; günlük sınırı `.env`'den ayarla, doğrula). `unknown` sonuç kredi tüketmez (sayaç iade edilir).
- **Google verisi saklama:** kalıcı olarak yalnızca `place_id` (+ firmanın kendi domaini); ayrıntı DECISIONS.md #17.

## Instantly (isteğe bağlı, varsayılan KAPALI, yalnız veri aktarımı)
`INSTANTLY_API_KEY` yoksa hiçbir şey yapmaz. `python run.py instantly-export --run N` bayraksız **hiç ağ isteği atmaz**, yalnızca neyin aktarılacağını gösterir. `--confirm` ile: exclude.csv ve Instantly'de mevcut e-postalar elenir, lead'ler yeni/mevcut bir **lead listesine** (`score`, `top_signal` özel alanlarıyla) aktarılır. `--campaign-id` yalnızca durumu draft/paused olan kampanyalar için; aktif kampanya reddedilir. Hiçbir kampanya başlatılmaz/aktifleştirilmez, e-posta gönderilmez. Şu ana kadar yalnız mock testler var (gerçek API'ye istek atılmadı).

## Yapı
`sources/` · `crawler/` (+`features.py`) · `extract/` · `email_finder/` · `filters/` (exclude, zincir) · `signals/` (engine, scoring, registry, paid) · `storage/` (modeller, kota, önbellek, export, geçmiş) · `integrations/instantly/` · `tools/compare_apollo.py` · `pipeline.py` · `run.py`. Kararlar: `DECISIONS.md` · sonuçlar: `RESULTS.md` · durum: `PROGRESS.md`.
