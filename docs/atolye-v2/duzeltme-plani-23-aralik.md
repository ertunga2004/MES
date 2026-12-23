# 23 Aralık hat testi sonrası düzeltme planı

**Bütün işler bugün (23 Aralık) biter.** Teslim 25 Aralık. Kaynak: 23 Aralık hat testi bulguları (8 madde), `b41b734`. Plan: Claude Opus taslağı ve Codex `gpt-6.2-sol` denetimi.

**Test sonucu:** kesimden ERPNext kaydına ana akış çalıştı. Fazla kesim, hurda kutu, eksik kapama ve tek `Manufacture` aynı emirde görüldü (`MFG-WO-2026-00005`).

## Bugün yapılacaklar

### Z1 · Kesim tabletinde yanlış emir seçimi (madde 1) · Zehra · ~2 sa
- **Neden:** Listenin ilk emri kendiliğinden seçili geliyor ve paket emirleri de listede.
- **Yap:** İlk seçenek boş "İş emri seçin"; seçmeden **Başla** kapalı; ekran yenilenince geçerli seçim korunur. Seçenekte kimlik, renk ve adet yazar. Paket emri listede görünmez **ve** sunucu (`bridge.basla`) paket emriyle istasyon başlatmayı reddeder.
- **Dokun:** `mes_web/static/istasyon.js`, `mes_web/stations/bridge.py`, yeni test. Mevcut `sirada` alanının biçimi değişmez.
- **Bitti:** iki test (liste süzülüyor; doğrudan istek reddediliyor), tam test yeşil, `KILITLI_DEGISIKLIK = 0`, ekran görüntüsü.

### Y1 · Teslim belgesi, B6.4 (PR #47) · Zeynep · ~3 sa
- 23 Aralık sonuçları, sapmalar ve bilinen sınırlar (aşağıdaki "Sonraya" listesi) işlenir.
- Kullanım notları: MES açılınca **Vardiya Başlat**; giyotin "bağlı değil" ise ESP32'de EN'e bir kez bas; paketleme sırası "paket emrini başlat → Paketleme Başlat → Bitir → kalite → Onayla ve Kapat"; **İş emirlerini yeniden yükle** düğmesine basma.
- **Bitti:** B6.4 kartının ölçütü; PR taslaktan çıkar.

### Y2 · Kiosk sayacı ve paketleme provası (madde 4 ve 6) · Zeynep · ~1 sa
- Yalnız deneme, kod yok. Demo kipinde üç kutuyla kiosk sayacı 1, 2, 3 ilerliyor mu; ilerlemiyorsa ekran görüntüsü ve adımlar. Paketleme doğru sırayla denenir.
- **Bitti:** sonuç PR #47 belgesine yazıldı.

- **Z2 · Kiosk'ta konveyör durdurma tuşu (madde 3), Zehra.** `kiosk.*` izni verildi (23 Aralık). Mevcut komut ucu; 409/503 hatası ekranda görünür; duruş cihaz durumundan teyit edilir; "acil durdurma değildir" yazar.
- **Z3 · İkizde bant rengi (madde 2), Zehra.** Renk şu an sabit mavi. Yalnız `digital-twin.js` ve `ikiz-olaylar.js`.

## Sonraya (teslimden sonra, B6.4'e bilinen sınır olarak yazılır)

| Madde | Durum |
|---|---|
| 8 · Paket emrinin kendiliğinden açılması | Hata değil, B3.5 kararı: paket emri elle yüklenir. Otomatik açma iptal ve yeniden başlatma durumları tasarlanınca yapılır. |
| 6 · Ayrı paketleme ekranı | Planda zaten teslim sonrası. |
| 5 · OEE 0 | Tasarım böyle: OEE yalnız paketleme kalite kararını sayar; paketleme yapılınca hesaplandı. |
| 7 · Renk performansı 0 | **Düzeltildi** (`9da1de1`, Atölye): renk paketleme kalite kararından sayılır. |

## Sıra

1. Zehra: Z1 → Z2 → Z3, her biri ayrı PR. Zeynep: Y2 → Y1.
2. Her PR hemen incelenir ve birleştirilir.
3. Hepsi birleşince hat tekrarı (ayrı, kullanılmamış kutu ve paket emirleriyle), sonra kod dondurma.

## Atölye / Ertunga

- Yapıldı: gerçek kuyruktan ERPNext dışı bütün emirler çıkarıldı. Prova ve gösterim için paket emirleri `tools/paket_emri_yukle.py` ile yeniden yüklenir (MES açıkken).
- **Kararlar (Ertunga, 23 Aralık):** kesintisiz video yerine canlı gösterim; Z2 için `kiosk.*` izni; madde 7 teslimden önce düzeltildi.

## Durum (23 Aralık akşamı)
| İş | PR | Durum |
|---|---|---|
| Z1 kesim tabletinde emir seçimi | #54 | Birleşti (`06ef4d9`); ekran görüntüsü PR'da |
| Z2 kiosk durdurma tuşu | #55 | Birleşti (`09c1832`); hat provasında düğme birkaç kez denenecek (bilinen sınır: "teyit edilemedi" görülebilir) |
| Z3 ikizde bant rengi | #56 | Birleşti (`f096e04`); görsel kabul hat provasında |
| Y1 teslim belgesi, Y2 kiosk provası | #47 | Taslak, bekleniyor |

Birleşik dal: 470 test OK. Z1, Z2, Z3 gerçek hatta denenmedi.
