# İlerleme

## Bitti
- [x] 1. İskelet: git, venv, .gitignore, requirements, .env.example, config
- [x] 2. Kaynaklar: OSM (gerçek, canlı test edildi) + Google Places (mock'lu testler, anahtarsız devre dışı)
- [x] 3. crawler: PoliteFetcher (robots.txt, bekleme, timeout) + crawl_site (ana + contact/about/team); canlı denendi
- [x] 4. extract: kural tabanlı karar verici (JSON-LD, "Ad, Unvan", kart yapısı, cümle kalıpları, e-posta yedeği); gerçek sitelerde denendi
- [x] 5. email_finder: kalıplar, site e-postaları, FreeVerifier (sözdizimi+MX), MillionVerifier/Reoon/ZeroBounce iskeletleri (anahtarsız devre dışı)
- [x] 6. storage: modeller (runs/companies/contacts/emails/cost_events), domain dedup, CSV export
- [x] 7. pipeline.py + run.py (CLI): tekrar ayıklama, limit üstüne çıkmaz, Places alanları saklama kuralı, maliyet kaydı

## Sıradaki
- [ ] 8. Gerçek denemeler (Phoenix/commercial cleaning, Denver/law firm; limit 20) -> RESULTS.md
- [ ] 9. README.md, son PROGRESS.md

Testleri çalıştır: `.\venv\Scripts\python.exe -m pytest -q`
