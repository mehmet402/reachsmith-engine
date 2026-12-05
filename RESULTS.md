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
