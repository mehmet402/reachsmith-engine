# Ortak sunucuya kurulum (kısa rehber)

Amaç: arayüzü bir sunucuda çalıştırmak, sen ve iki arkadaşın (Windows ya da Mac fark etmez) tarayıcıdan
**şifreyle** girebilsin. Kimsenin bir şey kurmasına gerek yok, sadece bir adres ve şifre.

Güvenlik özeti:
- Giriş zorunlu. Kullanıcı/şifre tanımlı değilse uygulama internete **açılmayı reddeder**.
- Hatalı şifre 5 kez denenirse o adres 15 dakika kilitlenir. Formlar CSRF korumalı, çerezler HttpOnly + Secure.
- API anahtarları **yalnız sunucu panelindeki ortam değişkenlerinde** durur; repoya, imaja ya da ekrana girmez.
- `.env`, `apollo/`, veritabanı, `exclude.csv` ve çıktılar Docker imajına ve GitHub'a girmez.
- Uygulama hiçbir zaman e-posta göndermez.

## Önerilen: Railway (aylık yaklaşık 5 $)

> Hesap açma ve kart ekleme adımlarını **Berat yapar**; bu rehber yalnız yolu gösterir.

1. railway.com'da GitHub ile giriş yap, **Hobby** planı seç (5 $/ay, içinde 5 $ kullanım hakkı var).
   *Usage* sayfasından bir **harcama limiti** (örn. 10 $) koy; aşılırsa servis durur, sürpriz fatura olmaz.
2. **New Project → Deploy from GitHub repo → mehmet402/reachsmith-engine**. Railway `Dockerfile`'ı kendisi bulur.
3. Servise sağ tıkla → **Attach Volume**, bağlama yolu: `/data` (1 GB yeter). Veritabanı ve çıktılar burada kalır,
   yeniden dağıtımda silinmez.
4. **Variables** sekmesine şunları ekle (değerleri kimseyle mesajla paylaşma):

   | Değişken | Değer |
   |---|---|
   | `APP_USERS` | `berat:uzun-sifre-1,ali:uzun-sifre-2,veli:uzun-sifre-3` |
   | `APP_SECRET_KEY` | 64 karakter rastgele (aşağıdaki komutla üret) |
   | `BEHIND_PROXY` | `1` |
   | `GOOGLE_PLACES_API_KEY` | senin anahtarın |
   | `REOON_API_KEY` | senin anahtarın |
   | `VERIFIER` | `reoon` |

   Rastgele anahtar üretmek için (kendi bilgisayarında, proje klasöründe):
   ```powershell
   .\venv\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))"
   ```
   `PORT`, `DATA_DIR=/data` ve `HOST` zaten ayarlı; dokunma. `DATABASE_URL` **ekleme**.
5. **Settings → Networking → Generate Domain**. Çıkan `https://....up.railway.app` adresini arkadaşlarına gönder.
6. Adresi aç → giriş sayfası gelmeli. Kendi kullanıcınla gir, önce **Tahmin** ile dene.

Güncelleme: GitHub'da `main` dalına her gönderimde Railway kendiliğinden yeniden kurar. Veriler `/data`'da kalır.

### Şifre yerine hash (isteğe bağlı)
Panelde düz şifre yerine hash saklamak istersen:
```powershell
.\venv\Scripts\python.exe -c "from werkzeug.security import generate_password_hash as g; print(g('sifre'))"
```
Çıkan `scrypt:...` değerini `APP_USERS` içinde şifrenin yerine yaz (`ali:scrypt:...`).

## Diğer seçenekler

- **Render:** Starter web servisi 7 $/ay + kalıcı disk (1 GB ≈ 0,25 $/ay). Adımlar aynı: Docker ile deploy,
  disk yolu `/data`, aynı değişkenler + `BEHIND_PROXY=1`.
- **Kendi VPS'in (örn. Hetzner, ~5-6 €/ay):** en ucuzu ama Linux bilgisi ister. Docker kurulu bir sunucuda:
  ```sh
  docker build -t reachsmith .
  docker run -d --restart unless-stopped -p 127.0.0.1:8000:8000 -v reachsmith-data:/data --env-file sunucu.env reachsmith
  ```
  Önüne HTTPS için Caddy koy (`reverse_proxy 127.0.0.1:8000`) ve `BEHIND_PROXY=1` ekle.
  `sunucu.env` dosyası yalnız sunucuda durur, repoya girmez.

## Kendi bilgisayarında sunucu modunu denemek
```powershell
$env:APP_USERS="test:deneme-sifre"; $env:COOKIE_SECURE="0"; $env:PORT="8000"; .\venv\Scripts\python.exe serve.py
```
Sonra `http://127.0.0.1:8000` aç. (`COOKIE_SECURE=0` yalnız HTTPS olmayan yerel deneme içindir.)

## Bilinmesi gerekenler
- Aynı anda tek bir gerçek çalıştırma yapılır; biri çalıştırırken diğerleri bekler (tahmin serbest).
- Ücretli servis kullanan çalıştırma, onay kutusu işaretlenmeden başlamaz. Kota ve aylık sınırlar herkes için ortaktır.
- Yedek: Railway'de volume için **Backups** açılabilir; ya da arada bir Geçmiş sayfasından CSV/Excel indir.
