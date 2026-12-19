# Atölye MES v2 · Demo ve tasarım raporu ön taslağı

B6.4 ön taslağı, mevcut kabul kayıtlarını ve B6.3 sonrasında doldurulacak ölçüm tablolarını içerir. [Teslim planı](ray-plani-atolye-mes-v2.md)

## Güvenlik ve izin

- Ertunga’nın B5.5 tutanağına göre O4 fiziksel acil durdurma mevcut değil. Kayıtlı giyotin kabulü bıçaksız ve servo bağlı yapıldı. [B5.5 düzeni ve kabul kaydı](giyotin-kabul.md#düzen)
- MES, vardiya durumunu, aktif iş emrini, kesim istasyonunun durumunu ve cihaz verisinin tazeliğini birlikte değerlendirir. İzin açma ve kapama, olay tablosunda 44 ve 45 olarak görünür. [İzin hesabı](../../mes_web/stations/giyotin.py) · [MES olay tablosu](../../mes_web/stations/table.py)
- ESP32, MQTT bağlantısı ve izin tazeliğini izler. Nano, seri `HB` kesildiğinde kendi izin kapanışını uygular. B5.5 kaydında haberleşme kopması ve seri hat denemelerinin kullanılan yöntemleri ve sonuçları yer alır. [ESP32 köprü notları](../../giyotin_esp/README.md) · [Nano izin kodu](../../Giyotin_kontrol/izin/src/main.cpp) · [B5.5 kesinti denemeleri](giyotin-kabul.md#sonuçlar)

## Giyotin ayar kullanımı

Ertunga, mevcut MES panelindeki **Serbest Komut** alanından ayarları okur ve doğrulanmış değerleri yönetir. `giyotin AYAR?` mevcut ayarı gösterir. Üst ve alt konum ile hız ayarı (`UST`, `ALT`, `HIZ`) izin kapalıyken kabul edilir ve aralık denetiminden geçer. `KAYDET` kalıcı kaydı ister. Kalıcılık, yeniden açılıştan sonraki ayar okumasıyla doğrulanır. [Ayar ucu](../../mes_web/stations/routes_giyotin.py) · [Ayar ve kalıcılık kabulü](giyotin-kabul.md#sonuçlar)

## Doğrulanmış kabuller

| Kayıt | Belgelenen sonuç | Kanıt |
| --- | --- | --- |
| B5.5 | Ertunga’nın imzalı kabul kaydı bıçaksız testleri, ayar yanıtlarını ve kesinti gözlemlerini içerir. Ölçüt sapmaları ve kapsam kararları tutanakta yer alır. | [İmzalı kabul](giyotin-kabul.md) |
| B2.5 | Demo’da renk uyuşmazlığı ve kayıp kutu senaryolarında eksik kapama doğrulandı. Excel kopyasında ilk emrin 32 olayı sırasıyla kontrol edildi. | [Excel kanıtı](excel-kaniti.md) · [Ekran kaydı ve inceleme](https://github.com/ertunga2004/MES/pull/38) |
| B3.5 | Windows ve macOS üzerinde Demo başlatıcısıyla ERPNext’ten emir alındı. Mac prova kaydı kuyruk korunumu, iptal uyarısı ve ağ geri dönüşü kapsamını açıklıyor. | [Windows ve başlatıcı PR’ı](https://github.com/ertunga2004/MES/pull/36) · [Mac prova kaydı](ortam-zehra.md#b35--mac-demo-erp-provası) |
| B3.7 | Yerel ERPNext’te `MES-TEST` emri bir iyi kutuyla kapandı. Tekrar gönderimde aynı tek Manufacture kaldı. | [Canlı prova ve ERPNext kimlikleri](https://github.com/ertunga2004/MES/pull/44) |
| B3.8 · Windows | Windows Demo’da 2 iyi kutu, tek Manufacture, iki tablette iptal uyarısı ve üç Excel olay 47 doğrulandı. Mac kaydı bekleniyor. | [Windows prova kanıtı](https://github.com/ertunga2004/MES/pull/46) |
| B4.5 | Geçmiş konveyör kaydı SİM kipine oynatıldı. Yalıtılmış kayıt yolları ve tekrarlanabilirlik PR’da doğrulandı. | [SİM oynatma PR’ı](https://github.com/ertunga2004/MES/pull/39) |

## Konveyör regresyonu ve demo ölçümleri

B1.7 ve B6.2 için Ek A’nın geçti/kaldı ölçütleri kullanılır. B6.3 sonrasında Windows ve Mac kanıtlarıyla birlikte ilgili hat koşusunun ekran görüntüsü, Excel satırları ve ERPNext kayıtları aşağıya eklenir. [Konveyör kontrolü ve demo planı](ray-plani-atolye-mes-v2.md)

| Ölçüm | B6.3 sonucu | Kanıt |
| --- | --- | --- |
| Ek A kontrolü ve koşu tarihi | | |
| Fiziksel kesim sayısı, tablet sayacı ve Excel olay 40 | | |
| Fazla kesim ve ara stok farkı | | |
| Bantlanan kutu, konveyör onayı ve hurda | | |
| ERPNext Stock Entry, iyi adet ve iş emri durumu | | |
| Excel olay 47 ve operasyon adları | | |
| Ekran kaydı ve Ertunga onayı | | |
