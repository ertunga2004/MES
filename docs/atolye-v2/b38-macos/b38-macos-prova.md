# B3.8 · macOS masa provası

20 Aralık 2026 · Ortak dal `origin/atolye-mes-v2` (`ae785d8`) · `MES Web.command demo erp` · Yerel Atölye ERPNext 8081 ve Demo MQTT brokerı 18883.

Prova, ortak dalın geçici kopyasının kendi `logs/demo/` dizininde yürütüldü. Sahte giyotin bekçisi açıkken MES otomatik izin verdi. Ekranların üstündeki `GERÇEK` etiketi, Demo sürecinin ERPNext bağlantısı için kullanılan çalışma kipini gösterir.

## Üretim emri

| Kontrol | Sonuç |
| --- | --- |
| ERPNext iş emri | `MFG-WO-2026-00007`, üç kırmızı kutu |
| Kesim | Yedi kesim, bir fazla bant. [Kesim ekranı](B3.8-mac-kesim-7.png) |
| Bantlama | Üç kutu teslim edildi. [Bantlama ekranı](B3.8-mac-bantlama-3.png) |
| Renk ayırma | K001 ve K002 kırmızı çıktı ve onaylandı. K003 mavi çıktı ve hurdaya ayrıldı. [Hurda uyarısı ve eksik kapama](B3.8-mac-eksik-kapama.png) |
| ERPNext geri yazımı | `MAT-STE-2026-00002`, onaylı tek `Manufacture`, miktar 2. Emir `Closed`. [API sonuçları](sonuc.json) |

[Demo Excel kopyasının](B3.8-mac-demo.xlsx) `1_Olay_Logu` sayfasında bu emir için üç olay 47 doğrulandı.

| Operasyon | Adet | Fazla |
| --- | ---: | ---: |
| Kesim | 7 | 1 |
| Bantlama | 3 | 0 |
| Renk Ayirma | 2 | 0 |

## İptal emri

`MFG-WO-2026-00008` için MES’te kesim başlatıldı. Yerel ERPNext’te iptal edildikten sonra iki tablette de kırmızı “Bu iş emri ERPNext'te iptal edildi” şeridi görüldü. İptal edilen emre bağlı Stock Entry sayısı 0. [Kesim tableti](B3.8-mac-iptal-kesim.png) · [Bantlama tableti](B3.8-mac-iptal-bantlama.png) · [İptal ekran kaydı](B3.8-mac-iptal.mp4)

İptal çağrısı prova betiğinde hata verdiği için Demo yeniden başlatıldı ve ikinci emir aynı Demo durumuyla sürdürüldü. Ekran kaydı iptalden önce kesim tabletinde başlar ve iptal sonrası uyarıyı iki tablette gösterir. Üretim adımlarının görselleri üstteki tabloda yer alır.

Windows provası #46’da kayıtlı. B3.7 canlı tekrar gönderim kabulü #44’te kayıtlı ve PR incelemede. Bu Mac koşusunda iki yeni `MES-ATL` emri kullanıldı. [Windows prova kaydı](https://github.com/ertunga2004/MES/pull/46) · [B3.7 prova kaydı](https://github.com/ertunga2004/MES/pull/44) · [Ortak görev](https://github.com/ertunga2004/MES/issues/43)
