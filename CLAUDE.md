# Reachsmith Lead Engine

## Proje nedir
GetReachsmith, ABD'deki B2B hizmet şirketleri için outbound (soğuk e-posta) ve randevu ayarlama ajansı. Bu uygulama ajansın kendi lead bulma motoru: amacı Apollo aboneliğini bırakıp lead'leri açık kaynaklardan kendimiz üretmek.

- Uygulama **niş ve konumdan bağımsız** olmalı. Hiçbir sektör veya şehir koda gömülmez; her şey parametre.
- Şu anki nişler sadece test için: ticari temizlik (commercial cleaning), hukuk büroları. Bölgeler: Colorado, Utah, Arizona, Texas.
- Gönderim Instantly üzerinden yapılmaya devam edecek. Bu uygulama e-posta GÖNDERMEZ, sadece lead listesi üretir.

## Uzun vadeli amaçlar (sırasıyla)
1. **Maliyeti düşürmek** — Apollo yerine kendi veri motorumuz ← ŞU AN BU
2. Lead kalitesi — sinyaller (iş ilanı, reklam, yeni kuruluş, şikâyetli yorumlar), skorlama, kişiye özel ilk cümle
3. Otomasyon — Instantly API ile lead gönderme, cevapları çekip yapay zekâ ile sınıflandırma
4. Ölçeklenme — müşteri başına çalışma alanı, ortak suppression listesi
5. Müşteri portalı ve raporlar
6. İleride SaaS

Kodu bugünden bu amaçlara genişleyebilecek şekilde yaz (modüler yapı, kaynaklar eklenti/adapter mantığında), ama SADECE Amaç 1'i uygula.

## Amaç 1 — kapsam (MVP)
Girdi: niş + bölge + limit. Örnek:
`python run.py --niche "commercial cleaning" --location "Phoenix, AZ" --limit 100`

Akış:
1. **Google Places** ile firma bul: ad, web sitesi, telefon, adres, kategori, puan, yorum sayısı. Büyük bölgelerde sonuç limiti nedeniyle grid taraması.
2. **Site tarama**: ana sayfa + about / team / contact sayfaları; sayfadaki e-postaları regex ile topla.
3. **Claude API (Haiku)** ile sayfa metninden karar vericiyi çıkar: `{first_name, last_name, title, icp_fit, reason}` JSON.
4. **E-posta kalıpları**: first@, first.last@, flast@, firstl@ vb. üret.
5. **Doğrulama servisi** ile kontrol et; sadece "valid" olanları tut (catch-all ayrıca işaretlenir).
6. **Maliyet kaydı**: her lead için Places + LLM + doğrulama maliyeti.
7. **Çıktı**: SQLite veritabanı + Instantly'ye yüklenebilir CSV.

Kapsam DIŞI (şimdilik): arayüz, Instantly API, sinyaller, çoklu müşteri, diğer veri kaynakları.

## CSV sütunları (taslak)
company_name, website, domain, phone, address, city, state, category, rating, review_count, first_name, last_name, title, email, email_status (valid/catch_all), email_source (website/pattern), icp_fit, cost_usd, found_at

## "Bitti" ölçütü
1. Herhangi bir niş + şehir girince uçtan uca çalışır.
2. 100 firmada doğrulanmış e-posta oranı Apollo'ya yakın veya üstünde.
3. Lead başı maliyet Apollo'nun altında.

## Teknik
- Windows + PowerShell ortamı; komutları buna göre yaz.
- Python 3.12+, sanal ortam (venv), `requirements.txt`
- SQLite (ileride Postgres'e geçecek şekilde SQLAlchemy kullan)
- API anahtarları `.env` içinde; `.env.example` güncel tutulur; `.env` asla commit edilmez ve anahtarları asla koda yazma
- Her adım ayrı modül (`sources/`, `crawler/`, `extract/`, `email_finder/`, `storage/`), harici API'ler testlerde mock'lanır

## Kurallar
- LinkedIn kazıma YOK.
- Google Places verisi kalıcı saklama şartlarına uy (place_id dışında kalıcı veri firmanın kendi sitesinden alınır).
- SMTP doğrulamasını kendi makinemizden yapma; doğrulama servisi kullan.
- Scraping'de makul hız limiti, robots.txt'ye saygı.
- Geliştirme sırasında küçük limitlerle (10–20 firma) test et; API maliyetini kontrol altında tut.

## Çalışma şekli
- Her modülden önce kısa plan göster, onay bekle, sonra kodla.
- Her modül bitince nasıl test edileceğini söyle.

## Aşamalar (güncel plan — 2026-12-06)
Amaç 1 (MVP CLI) tamamlandı; aşağıdaki aşamalar sırayla uygulanır. Genel: ücretsiz çalış (ödeme/hesap/kart yok), ücretli servisler adapter + anahtar yoksa devre dışı + mock'lu test; ücretli LLM yok; SMTP doğrulama yok; e-posta metni YAZILMAZ; uygulama HİÇBİR ZAMAN e-posta göndermez.

**Aşama 1 — Veri motorunu tamamla:** Reoon adapter'ı + kredi sayacı (limit dolunca "unverified"), VERIFIER=reoon|millionverifier|none; kredi tasarrufu (site adresi → olasılık sıralı kalıplar, geçerli bulununca dur, catch_all ayrı); Places (New) field mask + SKU/ücretsiz kota notu (README) + grid; maliyet korumaları (MAX_PLACES_REQUESTS_PER_RUN=10, MAX_VERIFICATIONS_PER_RUN=20, aylık sayaç, --dry-run, çalışma sonu özeti); exclude.csv; compare-apollo komutu.
**Aşama 2 — Veri kalitesi ve düzen (Instantly YOK):** domain bazlı birleştirme + kaynak saklama; zincir/franchise filtresi (varsayılan hariç, bayrakla dahil); önbellek (Places: kalıcı olarak yalnız place_id); profiles/*.yaml (`--profile`); çalıştırma geçmişi (`history`); CSV + Excel (.xlsx) çıktı.
**Aşama 3 — Sinyaller ve skorlama:** ücretsiz site sinyalleri (randevu, chat, form, kariyer/ilan, telif yılı, mobil, SSL), Google puan/yorum, yeni kuruluş (eyalet sicili adapter'ı; Colorado örnek), ücretli/belirsiz sinyaller yalnız iskelet ve kapalı; ağırlıklar config dosyasında, 0-100 skor, "neden" ve `top_signal` sütunları, skora göre sıralı çıktı.
**Zaman kalırsa — Instantly (yalnız veri aktarımı):** integrations/instantly/; varsayılan KAPALI; hedef lead LİSTESİ; kampanyaya yalnız paused/draft; `--confirm` yoksa dry-run; exclude.csv ve mevcut e-posta kontrolü; mock'lu testler, gerçek API isteği yok; hiçbir zaman e-posta göndermez/kampanya başlatmaz.
