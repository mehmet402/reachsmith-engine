# Reachsmith Lead Engine

Niş + konum + limit -> karar verici e-postaları. Apollo'ya bağımlılığı azaltmak için kendi lead motorumuz. **E-posta göndermez**; yalnızca SQLite veritabanı ve Instantly'ye yüklenebilir CSV üretir.

Akış: kaynak (OSM veya Google Places) -> site tarama (robots.txt'ye uyar) -> kural tabanlı karar verici çıkarma (LLM yok) -> e-posta bulma/kalıp üretme -> doğrulama -> SQLite + CSV.

## Kurulum (PowerShell)

```powershell
cd C:\Users\berat\Projects\reachsmith-engine
python -m venv venv
.\venv\Scripts\Activate.ps1          # script engeli olursa: Set-ExecutionPolicy -Scope Process Bypass
pip install -r requirements.txt
Copy-Item .env.example .env          # sonra .env'i düzenle (aşağıya bak)
```

> **Windows "Uygulama Denetimi" hatası:** `import sqlalchemy` sırasında `DLL load failed ... Uygulama Denetimi ilkesi bu dosyayı engelledi` görürsen `.\scripts\fix_sqlalchemy_pyd.ps1` çalıştır (yalnızca venv içindeki derlenmiş uzantıları siler, SQLAlchemy düz Python'a düşer). Her `pip install` sonrası gerekebilir.

## Çalıştırma

```powershell
python run.py --niche "commercial cleaning" --location "Phoenix, AZ" --limit 20 --source osm
python run.py --niche "law firm" --location "Denver, CO" --limit 20
```

| Parametre | Anlamı |
|---|---|
| `--niche`, `--location` | Zorunlu. Koda gömülü sektör/şehir yok. |
| `--limit` | İşlenecek en fazla firma (varsayılan 20). Geliştirmede 10–20 tut. |
| `--source` | `osm` (varsayılan, ücretsiz) veya `google_places` (anahtar gerekir) |
| `--verifier` | `auto` (anahtarı olan ücretli, yoksa ücretsiz), `free`, `millionverifier`, `reoon`, `zerobounce` |
| `--out`, `--db` | CSV yolu / veritabanı URL'si (varsayılan `output/leads_...csv`, `sqlite:///reachsmith.db`) |

Çıktı: `output/*.csv` (Instantly sütun sırası: `email, first_name, last_name, company_name, website, ...`) ve `reachsmith.db` (tablolar: `runs, companies, contacts, emails, cost_events`). Aynı domain ikinci kez işlenmez (tekrar ayıklama).

**E-posta durumları:** `valid`/`catch_all` (ücretli servis), `mx_ok` (ücretsiz kontrol: sözdizimi + MX; posta kutusunu **kanıtlamaz**). `email_source=pattern` satırları tahmindir.

## .env anahtarları

| Anahtar | Nereden / ne işe yarar |
|---|---|
| `GOOGLE_PLACES_API_KEY` | Google Cloud Console -> Places API (New) -> API key. Boşsa `google_places` kaynağı otomatik devre dışı. Faturalandırma + bütçe uyarısı aç. |
| `MILLIONVERIFIER_API_KEY` / `REOON_API_KEY` / `ZEROBOUNCE_API_KEY` | Doğrulama servisi hesabı. Biri doluysa `VERIFIER=auto` onu kullanır; hiçbiri yoksa ücretsiz kontrol. |
| `VERIFIER` | `auto` / `free` / servis adı |
| `DATABASE_URL` | Varsayılan SQLite; ileride Postgres URL'si |
| `USER_AGENT`, `CRAWL_DELAY_SECONDS`, `HTTP_TIMEOUT_SECONDS` | Tarama nezaketi ayarları |
| `COST_*` | Birim maliyet tahminleri (güncel fiyatlarla düzelt) |

`.env` asla commit edilmez.

## Testler

```powershell
.\venv\Scripts\python.exe -m pytest -q
```
Harici servisler mock'lanır; ağ gerekmez.

## Yapı

`sources/` (OSM, Google Places; ortak `LeadSource` arayüzü; niş eşlemesi `osm_niches.json`) · `crawler/` · `extract/` · `email_finder/` · `storage/` · `pipeline.py` · `run.py`. Ayrıntılı kararlar: `DECISIONS.md`, sonuçlar: `RESULTS.md`, durum: `PROGRESS.md`.
