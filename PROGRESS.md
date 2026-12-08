# İlerleme — son hal (2026-12-08)

Testler: `.\venv\Scripts\python.exe -m pytest -q` → **103 geçiyor**. Tüm işler commit'li ve GitHub'da (mehmet402/reachsmith-engine).

## 2026-12-08 eklenenler
- **Yerel web arayüzü** (`python web.py` → http://127.0.0.1:5000): tahmin/çalıştır, canlı kayıt, geçmiş, skora göre lead tablosu, CSV/Excel indirme, hariç tutma listesi düzenleyici (+ bir çalıştırmanın tüm firmalarını tek tıkla hariç tutma), profil kaydetme, ayarlar/kota sayfası, Türkçe "Nasıl kullanılır". Ücretli servis seçilirse onay kutusu zorunlu.
- **Site tarama:** ana sayfa açılmazsa `www`/`http` varyantları denenir; açılmama nedeni kaydedilir (`captcha`, `status:403`, `conn`, `ssl`, `timeout`, `robots`) ve özette görünür. Eski 20 açılmayan sitede yeniden deneme: 2'si kurtuldu; kalanların 8'i bot koruması/captcha (bilerek aşılmaz), 4'ü ölü alan adı, 3'ü 404, 2'si zaman aşımı, 1'i robots.txt. Yani açılma oranındaki asıl sınır bot koruması.
- **Haiku ile karar verici** (`extract/llm.py`, model `claude-haiku-5-5`, $0.10/$0.50 per 1M token): VARSAYILAN KAPALI. Yalnız kural tabanlı isim bulamazsa çağrılır; `--llm` ya da `.env` `LLM_DECISION_MAKER=on` + `ANTHROPIC_API_KEY`. Sert tavan: çalıştırma başı 20 istek ve $0.05. Modelin verdiği isim sitede geçmiyorsa atılır. Tahmini maliyet firma başı ~$0.001. Gerçek API'yle henüz denenmedi (anahtar yok).
- **Texas sicili** (`signals/registry/texas.py`): data.texas.gov "Active Franchise Taxpayers" (9cir-efmm), canlı sorgu doğrulandı. **AZ/UT:** açık, anahtarsız firma bazlı veri seti bulunamadı (yalnız web formu; kazıma yok) → iskelet kaldı, gerekçe `signals/registry/stubs.py`.
- Örnek profil: `profiles/austin_cleaning.yaml`.

## Çalışıyor (gerçek denemeyle doğrulandı)
- Amaç 1 hattı uçtan uca (OSM → site tarama → karar verici → e-posta → MX → SQLite/CSV) — Phoenix + Denver, 20'şer firma, $0.
- Aşama 2: domain birleştirme, zincir filtresi (gerçek kayıtlarda Circle K / Anago / Morgan & Morgan elendi), önbellek, `profiles/*.yaml` + `--profile`, `history`, CSV + Excel, exclude.csv, `--dry-run`, kota sayacı.
- Aşama 3: site sinyalleri (4 "açık ilan" sinyali elle doğrulandı), skor/`top_signal`/`score_reasons`, skora göre sıralı çıktı, **Colorado sicil adapter'ı canlı çalışıyor**. Sonuçlar: RESULTS.md.
- `compare-apollo` (mock'lu test; gerçek Apollo CSV'siyle henüz çalıştırılmadı).

## Kodu var ama gerçek API'yle DENENMEDİ (anahtar/hesap yok; mock'lu testli)
- Google Places (New): field mask, grid, istek sınırı, SKU notu. İlk gerçek çalıştırmada SKU/fiyatı faturalama ekranından doğrula.
- Reoon (ve MillionVerifier/ZeroBounce): yanıt durum değerleri resmi belgeden doğrulanamadı; eşleme savunmacı. İlk denemede 5–10 adresle bak.
- Instantly modülü (`instantly-export`): belge şemasına göre yazıldı, yalnız mock testler; gerçek API'ye hiç istek atılmadı. Varsayılan KAPALI, `--confirm` yoksa ağ isteği yok, aktif kampanyaya ekleme reddedilir, e-posta göndermez.

## Çalışmıyor / sınırlı
- `mx_ok` posta kutusu kanıtı değil; kalıp tahminleri (`email_source=pattern`) doğrulanmamış. Gerçek `valid` oranı ancak Reoon ile ölçülür → **"Bitti" ölçütleri 2–3 (Apollo kıyası, lead başı maliyet) henüz ölçülemedi.**
- Sitelerin ~yarısı açılmıyor; çoğu bot koruması/captcha ya da ölü alan adı. Bot korumasını aşmıyoruz (bilinçli karar).
- Karar verici bulma kural tabanlı ile %10–20; Haiku seçeneği hazır ama anahtar olmadan kapalı.
- AZ/UT sicil adapter'ları iskelet (açık veri yok); ücretli sinyaller (yorum metni, reklam kütüphanesi, iş ilanı siteleri) iskelet ve kapalı (gerekçe: DECISIONS #23).
- Skor tavanı örnekte 37: Google puan/yorum, doğrulanmış e-posta ve sicil sinyalleri anahtarsız devrede değil.
- Windows Uygulama Denetimi: pip sonrası SQLAlchemy `.pyd` hatası olursa `.\scripts\fix_sqlalchemy_pyd.ps1`.

## Döndüğünde SENİN yapman gerekenler
1. `Copy-Item .env.example .env` (henüz `.env` yok) ve anahtarları gir:
   - `GOOGLE_PLACES_API_KEY` (Google Cloud → Places API (New); **bütçe uyarısı koy**),
   - `REOON_API_KEY` + `VERIFIER=reoon` (ücretsiz plan limitlerini hesabında kontrol et; `.env`'deki `REOON_DAILY/MONTHLY_LIMIT` varsayımdır).
2. Önce `--dry-run`, sonra çok küçük gerçek deneme: `python run.py --profile denver_law --source google_places --limit 10` (≤10 Places isteği, ≤20 doğrulama; varsayılan korumalar zaten bunu uygular).
3. **Apollo CSV'sini ver** (aynı niş+şehir): `python run.py compare-apollo --apollo apollo.csv` → RESULTS.md.
4. `exclude.csv` oluştur (`Copy-Item exclude.example.csv exclude.csv`): mevcut müşteriler, rakipler, daha önce mail atılanlar.
5. İstersen `scoring.yaml` ağırlıklarını ve `data/chains.txt` listesini kendi nişlerine göre düzenle. `top_signal` varsayılan dili İngilizce; Türkçe için `SIGNAL_LANG=tr`.
6. Instantly'yi kullanmak istersen: `INSTANTLY_API_KEY` gir, önce `python run.py instantly-export --run N` (dry-run) ile bak; gerçek aktarım `--confirm` ister. Kampanyaya ekleme işini elle yapacağını belirtmiştin, bu yüzden varsayılan hedef lead listesi.

## Önerilen sonraki adımlar
1. Anahtarlarla 10 firmalık gerçek deneme; Places SKU/fiyatı, Reoon durum değerleri ve kredi sayacını gerçek kullanımla doğrula (`COST_*`/limitleri düzelt).
2. Apollo kıyası + gerçek `valid` oranı → "Bitti" ölçütlerini kapat.
3. `ANTHROPIC_API_KEY` ile Haiku'yu 10 firmada dene (tavan $0.05); isim bulma oranındaki artışı RESULTS.md'ye yaz.
4. AZ/UT için ücretli toplu sicil verisi gerekip gerekmediğine karar ver.
5. Sonra Amaç 3 (yanıt çekme/sınıflandırma; Instantly anahtarı gerekir) ve Amaç 4 (müşteri başına çalışma alanı).
