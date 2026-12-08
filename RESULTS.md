# Gerçek deneme sonuçları (2026-12-05)

Komut (her ikisi `--limit 20 --source osm --verifier free`, temiz DB, 20 firmanın üstüne çıkılmadı):

```powershell
python run.py --niche "commercial cleaning" --location "Phoenix, AZ" --limit 20 --source osm --verifier free
python run.py --niche "law firm" --location "Denver, CO" --limit 20 --source osm --verifier free
```

| Ölçü | Phoenix / commercial cleaning | Denver / law firm |
|---|---|---|
| OSM'den bulunan (web siteli) firma | 30 | 40 |
| İşlenen firma | 20 | 20 |
| Sitesi açılan firma | 11 | 11 |
| Sitede karar verici **adı** bulunan firma | 2 (%10) | 4 (%20) |
| E-postası olan firma (CSV'ye giren) | 4 (%20) | 6 (%30) |
| CSV satırı (e-posta) | 4 | 11 |
| ↳ sitede bulunan / kalıptan üretilen | 3 / 1 | 8 / 3 |
| MX kontrolünü geçen e-posta | 4 / 4 | 11 / 11 |
| Karar vericiye ait e-postası olan firma | 1 | 4 |
| Toplam maliyet | $0 | $0 |

CSV'ler: `output/phoenix_cleaning.csv`, `output/denver_law.csv` (git'e girmez; `output/` ignore'da).

## Yorum (dürüst okuma)

- **Çalışıyor:** niş + şehir -> OSM -> site tarama -> kural tabanlı isim -> e-posta -> MX -> SQLite + Instantly CSV, uçtan uca. Sıfır ücretli servis.
- **Sitesi açılan oran düşük (11/20).** İlk Phoenix denemesinde açılmayan 10 siteyi elle inceledim: 5'i 403 (bot koruması, ör. Cloudflare), 3'ü bağlantı hatası (ölü/yanlış alan adı), 2'si 404. Bot korumasını aşmaya çalışmıyoruz (kural: nazik tarama).
- **İsim bulma %10–20:** küçük işletme siteleri çoğu zaman sahip adını hiç yazmıyor; ayrıca kural tabanlı çıkarım bilerek temkinli (yanlış isim yerine "yok" der). Gerçek sitelerde ilk sürüm sahte isim üretti ("Industry Tumova", "Common Questions", "Fennemore Craig"); düzeltildi ve testlere eklendi. 20 firmalık örnekte kalan 6 isim elle kontrolde doğru görünüyor, ama örnek küçük.
- **"MX geçti" = 15/15 ama bu zayıf bir kanıt:** MX kontrolü yalnızca *alan adının* posta alıp almadığına bakar; gerçek bir alan adında her adres geçer. Yani `mx_ok` bir posta kutusunun var olduğunu **göstermez**. Özellikle `email_source=pattern` satırları (4 adet) tahmindir; gönderim öncesi ücretli doğrulama şart.
- **Apollo ile kıyas yapılamadı** ("Bitti" ölçütü 2 ve 3): doğrulanmış (valid) e-posta oranı ancak ücretli doğrulayıcıyla ölçülebilir; maliyet şu an $0 ama anlamlı bir lead başı maliyet için doğrulama + (Places kullanılırsa) arama maliyeti girmeli.
- **OSM kapsamı sınırlı:** OSM'de web sitesi olan işletme sayısı Google Places'e göre çok daha az (Phoenix temizlikte 30). Ayrıca niş eşlemesi ad-regex'e dayanıyor; "commercial cleaning" sonuçlarında çamaşırhane/benzin istasyonu gibi alakasız kayıtlar kalabiliyor. Google Places eklenince hacim ve isabet belirgin artar.

## Aşama 3 denemesi — sinyaller ve skor (2026-12-06)

Komutlar (anahtar yok → yalnızca OSM, doğrulama ücretsiz MX, 20'şer firma, temiz DB; Places/Reoon'a istek atılmadı):

```powershell
python run.py --profile phoenix_cleaning
python run.py --profile denver_law
```

| | Phoenix / commercial cleaning | Denver / law firm |
|---|---|---|
| OSM'den bulunan firma / işlenen | 30 / 20 | 40 / 20 |
| Zincir olarak elenen | 2 (Circle K, Anago Cleaning — bilinen marka listesi) | 1 (Morgan & Morgan — OSM `brand` etiketi) |
| Sitesi açılan (zincir değil) | 10 | 10 |
| CSV'ye giren e-posta / firma | 4 / 4 | 8 / 5 |
| Skor dağılımı (taranan, zincir olmayan 10 firma) | 0: 1 · 1–19: 4 · 20–39: 5 · 40+: 0 | 0: 0 · 1–19: 5 · 20–39: 5 · 40+: 0 |
| En yüksek skor | 37 | 37 |

Sinyal sayıları (10 taranan firma içinde): 

| Sinyal | Phoenix | Denver |
|---|---|---|
| no_live_chat | 7 | 7 |
| no_online_booking | 5 | 7 |
| hiring_open_positions | 2 | 2 |
| stale_site | 2 | 0 |
| no_contact_form | 2 | 1 |
| new_business | 0 (AZ sicili iskelet) | 0 |
| low_reviews / low_rating | — (OSM'de puan/yorum yok) | — |
| not_mobile_friendly / no_ssl | 0 | 0 |

Okuma:
- **Sinyaller gerçek sayfalardan geliyor ve elle kontrol ettiğim 4 "açık ilan" sinyali (Otten Johnson, McDivitt, Greater Phoenix Cleaning, Legion of Clean) gerçekten işe alım yapan firmalar** (kariyer sayfası / "Apply Now" / "Job Openings").
- Skor tavanı 37: bu örnekte hiçbir firma 40'ı geçmedi çünkü Google puan/yorum (Places gerektirir), yeni kuruluş (CO sicili) ve doğrulanmış e-posta (ücretli doğrulayıcı gerektirir) puanları devrede değil. Anahtarlarla skor aralığı genişler; ağırlıkları `scoring.yaml`'den ayarla.
- `top_signal` örnekleri: "has open job listings (careers page / hiring banner)", "no online booking or scheduling on the website", "website not updated since 2019". Dil `SIGNAL_LANG=tr` ile Türkçe olur.
- **Colorado sicil adapter'ı canlı doğrulandı** (Wolf Law LLC → 2012'de kurulmuş, 170 ay → sinyal yok; dün kurulan bir LLC → 0 ay → `new_business` üretir). Denver örneğindeki firmalar köklü olduğu için bu sinyal çıkmadı; adapter hatası değil.
- Site açılma oranı yine ~%50 (403/ölü alan adı). Zincir filtresi gerçek kayıtlarda çalıştı: Circle K, bilinen markalar ve Morgan & Morgan taranmadan/ kredi harcamadan elendi.
- **Eksik/doğrulanmamış:** Places ve Reoon gerçek API ile denenmedi (anahtar yok). `mx_ok` hâlâ posta kutusu kanıtı değildir.

## 2026-12-08 — İlk gerçek API denemesi (Google Places + Reoon), Denver hukuk, 10 firma
Komut: `python run.py --profile denver_law --source google_places --limit 10` (önce `--dry-run`).
- **Places (New) Text Search:** 3 istek (tahmin 2'ydi; sayfalama), 20 firma döndü; 3'ü zaten DB'deydi (kaynak birleştirildi), 1 zincir elendi, 10 işlendi. Ay kullanımı 3/1000 → ücretsiz kota içinde, **$0**.
- **Site açılan:** 9/10 (1 × 403). OSM'deki ~%50'ye göre çok daha iyi: Places'in verdiği siteler daha güncel.
- **Karar verici (kural tabanlı):** 5/10 isim (%50), 2'si "yes".
- **Reoon (power):** 15 kredi (ay 15/600, gün 15/100), **$0**. Görülen ham durumlar: `safe` → valid, `role_account` → valid (rol adresi), `catch_all` → catch_all. Sonuç: 4 valid + 2 catch_all; e-postası olan firma 4/10.
- **Toplam maliyet:** $0.00 (ikisi de ücretsiz kota içinde). CSV: 6 satır.
- Not: Places istek tahmini sayfalama yüzünden 1 eksik çıktı; sınır (10/çalıştırma) yine de korundu.
