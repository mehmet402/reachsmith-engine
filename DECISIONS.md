# Kararlar (otonom calisma sirasinda alinan)

1. **Niş eşlemesi veri dosyasında** (`sources/osm_niches.json`), kodda değil. Eşleşme yoksa niş kelimelerinden ad-regex üretilir; böylece uygulama nişten bağımsız kalır. Bazı nişler için `exclude_regex` ile gürültü ayıklanır (ör. "Law Enforcement Credit Union").
2. **OSM sorguları sadece web sitesi olan kayıtları** getirir (`website` / `contact:website`); sitesi olmayan kayıt e-posta bulamayacağı için işe yaramaz. Overpass'a `limit*3` aday sorulur, tekilleştirilip `limit`e kırpılır. Etiketle eşleşenler (ör. `office=lawyer`) ad-regex eşleşmelerinden önce gelir.
3. **Nezaket:** Nominatim/Overpass istekleri arası 2 sn bekleme, anlamlı User-Agent (kişisel bilgi içermez), Overpass için yedek sunucu.
4. **Google Places:** `restricted=True` — CLAUDE.md'deki saklama şartı gereği place_id dışındaki alanlar (ad, telefon, adres, puan, yorum sayısı) DB'ye yazılmaz; ad/telefon/adres firmanın kendi sitesinden (JSON-LD/başlık) doldurulur. Maliyet: Text Search isteği başına yaklaşık 0,035 USD varsayıldı (`COST_PLACES_TEXT_SEARCH_REQUEST` ile ayarlanır; güncel fiyatı Google'dan doğrula).
5. **Python sürümü:** makinede Python 3.15 var; CLAUDE.md "3.12+" diyor, uyumlu.
6. **robots.txt:** 404/erişilemiyor -> serbest; 200 -> kurallara uy; 5xx -> temkinli, tüm siteyi atla. Her site için en fazla 5 sayfa (ana + contact/about/team); bağlantı bulunamazsa `/contact`, `/about`, `/team` tahmin edilir. Tarama sırasında sayfa başına host başı 1,5 sn bekleme.
