# İlerleme

## Bitti
- [x] 1. İskelet: git, venv, .gitignore, requirements, .env.example, config
- [x] 2. Kaynaklar: OSM (gerçek, canlı test edildi) + Google Places (mock'lu testler, anahtarsız devre dışı)

- [x] 3. crawler: PoliteFetcher (robots.txt, host başına bekleme, timeout, boyut sınırı) + crawl_site (ana sayfa + contact/about/team, e-posta, JSON-LD); canlı denendi

## Sıradaki
- [ ] 4. extract (kural tabanlı karar verici)
- [ ] 5. email_finder (kalıplar + sözdizimi/MX doğrulama + ücretli doğrulayıcı iskeletleri)
- [ ] 6. storage (SQLAlchemy, dedup, CSV)
- [ ] 7. pipeline + run.py
- [ ] 8. Gerçek denemeler (Phoenix/commercial cleaning, Denver/law firm; limit 20) -> RESULTS.md
- [ ] 9. README.md, son PROGRESS.md

Testleri çalıştır: `.\venv\Scripts\python.exe -m pytest -q`
