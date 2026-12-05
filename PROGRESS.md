# İlerleme — Amaç 1 (MVP CLI): TAMAMLANDI (anahtarsız/ücretsiz modda)

Son güncelleme: 2026-12-05. 37 test geçiyor (`.\venv\Scripts\python.exe -m pytest -q`).

## Yapıldı
- [x] git, venv, .gitignore (.env, venv, *.db, output/), requirements, .env.example
- [x] sources/: OSM (Nominatim+Overpass; gerçek, canlı çalışıyor, geri çekilmeli yeniden deneme) + Google Places (New) adapter'ı (anahtarsız devre dışı, mock'lu testler, grid taraması)
- [x] crawler/: robots.txt'ye uyan, hız limitli, timeout'lu tarayıcı (ana + contact/about/team)
- [x] extract/: kural tabanlı karar verici (JSON-LD, "Ad, Unvan", kart, cümle kalıpları, e-posta yedeği), LLM yok
- [x] email_finder/: site e-postaları + kalıplar + ücretsiz doğrulama (sözdizimi+MX) + MillionVerifier/Reoon/ZeroBounce adapter'ları (anahtarsız devre dışı)
- [x] storage/: SQLAlchemy (runs, companies, contacts, emails, cost_events), domain dedup, Instantly CSV
- [x] pipeline.py + run.py, maliyet kaydı, Places saklama kuralı (place_id dışı alanlar siteden)
- [x] Gerçek denemeler: Phoenix/commercial cleaning ve Denver/law firm, 20'şer firma -> RESULTS.md
- [x] README.md, DECISIONS.md (11 karar), RESULTS.md

## Çalışıyor
`python run.py --niche "..." --location "City, ST" --limit 20 --source osm` uçtan uca, ücretsiz.

## Çalışmıyor / sınırlı
- **Google Places gerçek API ile denenmedi** (anahtar yok): kod API belgesine göre yazıldı, yalnızca mock testli. İlk gerçek çalıştırmada alan maskesi/fiyat doğrulanmalı.
- **Ücretli doğrulayıcılar gerçek API ile denenmedi**; yanıt eşlemeleri belgeye göre yazıldı, mock testli.
- **Ücretsiz mod gerçek "valid" üretmez:** `mx_ok` posta kutusunu kanıtlamaz; kalıp tahminleri doğrulanmamıştır.
- **Sitelerin yarısı açılmıyor** (403 bot koruması, ölü alan adları); bot korumasını aşmıyoruz.
- Kural tabanlı isim bulma %10–20 (örnek 20'şer firma). LLM destekli çıkarım (Haiku) bunu artırır; şimdilik ücretli API kullanmayacağımız için eklenmedi.
- OSM kapsamı sınırlı, niş eşlemesi ad-regex'e dayanıyor (bazı alakasız kayıtlar).
- "Bitti" ölçütü 2 (Apollo'ya yakın valid oranı) ve 3 (lead başı maliyet < Apollo) **henüz ölçülemedi**: ücretli doğrulama ve Apollo karşılaştırma verisi gerekiyor.
- Windows Uygulama Denetimi nedeniyle SQLAlchemy `.pyd` dosyaları venv'den silindi (bkz. DECISIONS #11, `scripts/fix_sqlalchemy_pyd.ps1`).

## Döndüğünde yapman gerekenler
1. **Google Cloud:** Places API (New) aç, API key al, bütçe uyarısı koy -> `.env` içine `GOOGLE_PLACES_API_KEY`. Önce `--limit 10` ile dene.
2. **Doğrulama servisi seç** (MillionVerifier / Reoon / ZeroBounce; ucuzluk için ilk ikisi) ve anahtarı `.env`'e yaz. Bunu yapınca `valid/catch_all` oranını ve gerçek lead başı maliyeti ölçebiliriz (Bitti ölçütleri 2–3).
3. Örnek bir Apollo çıktısı (aynı niş+şehir) ver: oran/maliyet kıyaslaması için.
4. RESULTS.md'deki CSV'leri gözle kontrol et (özellikle `pattern` satırları ve çıkarılan unvanlar).

## Önerilen sonraki adımlar
1. Yukarıdaki anahtarlarla 10–20 firmalık gerçek deneme; Places alan maskesi ve maliyet tahminlerini (`COST_*`) gerçek faturayla düzelt.
2. Site açılma oranı: https->http yedek deneme, `www` varyantı; 403 veren sitelerde Places telefon/adres ile yetinme.
3. Karar verici çıkarımına Haiku ekle (CLAUDE.md'nin asıl planı) — sadece kural tabanlı sonuç bulamayan firmalarda çağırarak maliyeti düşük tut.
4. Aynı domain için çoklu kişi/e-posta politikası ve rol adresi tercihi (info@) netleştir.
5. Sonra Amaç 2 (sinyaller/skorlama).
