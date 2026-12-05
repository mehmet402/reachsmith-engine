# İlerleme

Son güncelleme: 2026-12-06. Testler: `.\venv\Scripts\python.exe -m pytest -q` (73 geçiyor).

## Amaç 1 (MVP CLI) — TAMAM (önceki oturum)

## Yeni plan (CLAUDE.md "Aşamalar")
### Aşama 1 — veri motoru: KOD TAMAM (anahtarsız, mock'lu testli)
- [x] Reoon adapter'ı (+ MillionVerifier/ZeroBounce), kota/kredi sayacı (SQLite `usage_events`), VERIFIER=reoon|millionverifier|none|free|auto; limit dolunca "unverified"
- [x] Kredi tasarrufu: site adresi → olasılık sıralı kalıplar, geçerli bulununca dur, catch_all ayrı etiket
- [x] Places (New): katı field mask, grid, SKU/kota notu, istek sınırı
- [x] Maliyet korumaları: MAX_PLACES_REQUESTS_PER_RUN=10, MAX_VERIFICATIONS_PER_RUN=20, aylık/günlük sayaç + uyarı, `--dry-run`, çalışma sonu kullanım özeti
- [x] exclude.csv, `compare-apollo`
### Aşama 2 — veri kalitesi: KOD TAMAM
- [x] Domain bazlı birleştirme + kaynak saklama (`company_sources`)
- [x] Zincir/franchise filtresi (bilinen marka listesi `data/chains.txt`, OSM brand, sitede franchise ifadesi, çok şube sayfası, tekrar eden isim); varsayılan hariç, `--include-chains`
- [x] Önbellek (site + arama; Places'te yalnız place_id+website kalıcı)
- [x] `profiles/*.yaml` + `--profile`
- [x] `history` komutu
- [x] CSV + Excel (.xlsx, filtrelenebilir, sabit başlık)
### Aşama 3 — sinyaller: KOD TAMAM
- [x] Site sinyalleri (randevu, chat, form, kariyer/ilan, telif yılı, mobil, SSL), Google puan/yorum, Colorado sicil adapter'ı (çalışan), AZ/UT/TX iskelet, ücretli sinyaller iskelet+kapalı
- [x] Skorlama (`scoring.yaml`), `score`, `score_reasons`, `top_signal`, skora göre sıralı çıktı
- [ ] Gerçek denemeler (OSM, Phoenix + Denver, ≤20) → RESULTS.md
### Zaman kalırsa — Instantly (yalnız veri aktarımı)
- [ ] integrations/instantly/ (mock'lu)

### Son
- [ ] README.md, son PROGRESS.md
