# Atölye MES v2 · Demo ve tasarım raporu

B6.4 raporu, 23 Aralık saha bulgularını, Y2 Windows Demo provasını ve sözlü kabul hazırlığını bir araya getirir. Saha tekrarının ölçümleri, Ek A tutanağı ve sözlü kabul sonucu kayda geçtiğinde eklenir. B5.5 bıçaksız kart kabulü, B3.8 masa provası ve B4.5 geçmiş kayıt oynatması kendi koşullarıyla verilmiştir. [Teslim planı](ray-plani-atolye-mes-v2.md#durak-6-kabul) · [23 Aralık test sonrası iş bölümü](https://github.com/ertunga2004/MES/issues/52)

## Güvenlik ve izin

- Ertunga’nın imzalı B5.5 tutanağında O4 fiziksel acil durdurmanın bulunmadığı kayıtlıdır. Kabul bıçaksız ve servo bağlı yapıldı. İki el koşulu Nano’da uygulanır. MES izni bir çalışma koşuludur ve fiziksel korumanın yerini tutmaz. [B5.5 düzeni ve imza](giyotin-kabul.md#düzen) · [Ray planı, kural 13](ray-plani-atolye-mes-v2.md)
- MES ancak vardiya açık, aktif emir iptal edilmemiş, kesim başlamış ve cihaz çevrimiçi ve canlı `STATE` verisi en fazla 10 saniye eskiyse izin açmayı değerlendirir. Yayın yetkisi ve MQTT bağlantısı da gerekir. Vardiya kapanışı, kesim bitişi, ERP iptali veya bağlantı kaybı izin kapanışını tetikler. MES’in açma ve kapama olayları Excel’de 44 ve 45’tir. [İzin hesabı ve yayın döngüsü](../../mes_web/stations/giyotin.py) · [Olay tablosu](../../mes_web/stations/table.py) · [İzin testleri](../../tests/test_stations_giyotin.py)
- MQTT bağlantısı değiştiğinde ESP32 eski oturumun bekleyen izin komutlarını geçersiz kılar. İzin tazelemesi durursa ESP32’nin 10 saniyelik bekçisi çalışır. ESP32’nin seri görevi 500 ms’de bir `HB` gönderir. Nano, seri satır akışı 4 saniye kesilirse izni düşürür. B5.5’te `HB` kesildiğinde başlamış çevrim tamamlandı ve sonraki basış hareket üretmedi. Bu süreler farklı kopma yollarına aittir. [ESP32 seri görevi](../../giyotin_esp/src/main.cpp) · [Nano süre kuralı](../../Giyotin_kontrol/izin/src/mantik.h) · [B5.5 kesinti sonuçları](giyotin-kabul.md#sonuçlar)

## Bir kesimin MES’e ulaşması

Nano’nun tamamlanmış çevrim için gönderdiği `UP|n`, ESP32 üzerinden MQTT olayına dönüşür. MES’te `GiyotinDinleyici._olay_al` → `_kesim_kaydet` → `bridge.kesim_kaydi` → `Kayit.kaydet` zinciri çalışır. `Kayit.kaydet` istasyon durumunu günceller ve Excel `1_Olay_Logu` sayfasına olay 40’ı yazar. Tablet sayacı aynı istasyon durumundan okunur. [Nano](../../Giyotin_kontrol/izin/src/main.cpp) · [ESP32](../../giyotin_esp/src/main.cpp) · [MES dinleyicisi](../../mes_web/stations/giyotin.py) · [Kesim kaydı](../../mes_web/stations/bridge.py) · [Excel kapısı](../../mes_web/stations/kayit.py)

`boot` ve `n` kesimi tanımlar. Dinleyici işlenmiş numaraları atlar ve kayıt kapısına aynı kesim için aynı `request_id` gider. Kayıp `UP`, aynı açılıştaki yeni canlı `STATE` sayacı ilerlemiş ve `busy=0` ise telafi edilebilir. Yeni `boot` için sayaç tabanı alınır. Kayıp `BTN` ve `DOWN` olayları geri gelmez. [Sayım ve tekrar testleri](../../tests/test_stations_giyotin.py) · [B5.5 MQTT kesintisi gözlemi](giyotin-kabul.md#sonuçlar)

## Giyotin ayar kullanımı

| İşlem | Kontrol ve gözlem | Kanıt |
| --- | --- | --- |
| Ayarı oku | Fiziksel kipte Ertunga, paneldeki **Serbest Komut** alanından `giyotin AYAR?` ile değerleri okur. Yanıt `GET /api/v2/giyotin` içinde `son_yanit` alanından izlenir. | [Ayar ucu](../../mes_web/stations/routes_giyotin.py) · [B5.5 (f)](giyotin-kabul.md#sonuçlar) |
| Doğrulanmış ayarı değiştir | `UST`, `ALT` ve `HIZ` için MES taze cihaz durumu, kapalı izin ve boşta cihaz arar. Nano sınır denetiminden geçen değerleri RAM’de günceller. Servo, ayar komutuyla hareket etmez. | [MES ayar kapısı](../../mes_web/stations/giyotin.py) · [Nano işleyicisi](../../Giyotin_kontrol/izin/src/main.cpp) · [Komut testleri](../../tests/test_giyotin_komut.py) |
| Kalıcılığı doğrula | `KAYDET` ayarı EEPROM’a yazar. B5.5’te yeniden açılış sonrası `AYAR?` ile `kaynak=eeprom` görüldü ve önceki değerler geri yüklendi. İzin açıkken ve aralık dışındaki istekler ayrı ayrı reddedildi. | [B5.5 (f), (g), (h) ve geri dönüş](giyotin-kabul.md#sonuçlar) |

## Ölçülen sonuçlar

| Koşu | Sonuç | Kanıt |
| --- | --- | --- |
| B5.5 · Bıçaksız servo çevrimleri | 20 çevrim, panelde `n=20`, Excel’de 20 × (42 → 43 → 40). Çevrim süresi 2,0 / 2,7 / 2,9 sn (en az / ortalama / en çok). Beş iş bitiminde izin 0,02–0,10 sn sonra kapandı. Vardiya kapanışında ölçüm 0,03 sn. | [B5.5 (b), (d′), (d)](giyotin-kabul.md#sonuçlar) |
| B5.5 · Kesinti | MQTT oturumu kesilince izin kapandı ve kayıp `UP` canlı `STATE` ile sayıldı. Seri yayın kuyruğu doluyken 10 sn’de 20 `HB` ve 500 ms aralık ölçüldü. ESP32 dönüşünde açılma 4,0 ve 5,4 sn gözlendi. İlk plan ≤3 sn diyordu; ölçüt 22 Aralık’ta ≤6 sn olarak onaylandı (Ertunga), gözlenen süreler sınır içinde. | [B5.5 (c1), (c3), (i1) ve sapma notu](giyotin-kabul.md#sonuçlar) |
| B2.5 · Eksik kapama | Renk uyuşmazlığı ve kayıp kutu senaryoları denendi. İlk emrin Excel kopyasındaki 32 olay kontrol edildi. | [Excel kanıtı](excel-kaniti.md) · [Kayıt ve inceleme](https://github.com/ertunga2004/MES/pull/38) |
| B3.5/B3.7 · ERPNext | Mac’te kuyruk korunumu ve bağlantı geri dönüşü gözlendi. Windows `MES-TEST` koşusunda bir iyi kutu ile kapanış ve tekrar gönderim sonunda tek Manufacture doğrulandı. | [Mac B3.5 kaydı](ortam-zehra.md#b35--mac-demo-erp-provası) · [Başlatıcı PR’ı](https://github.com/ertunga2004/MES/pull/36) · [B3.7 kaydı](https://github.com/ertunga2004/MES/pull/44) |
| B3.8 · Windows Demo | 7 kesim, 3 kutu teslimi, 2 onay, 1 hurda, `Closed` ve miktarı 2 olan tek Manufacture. Tekrarda kayıt sayısı değişmedi. Üç Excel olay 47 ve ikinci emirde iki iptal uyarısı görüldü. | [Windows kanıtı](https://github.com/ertunga2004/MES/pull/46) |
| B3.8 · macOS Demo | `MES Web.command demo erp`, yerel ERPNext 8081 ve broker 18883. Otomatik izin, 7 kesim (1 fazla), 3 kutu teslimi, 2 onay ve 1 mavi hurda. `MFG-WO-2026-00007` `Closed`, `MAT-STE-2026-00002` tek Manufacture, miktar 2. Excel’de üç olay 47, ayrı iptal emrinde iki kırmızı şerit ve 0 Stock Entry. | [Tutanak, Excel ve ekran kaydı](https://github.com/ertunga2004/MES/blob/01290fb128bc929e80f6beeb64892d52d6ad9b59/docs/atolye-v2/b38-macos/b38-macos-prova.md) · [Görev kaydı](https://github.com/ertunga2004/MES/issues/43#issuecomment-7893496770) |
| B4.5 · SİM | 30 Haziran arşiv kopyasından 48 Mega satırı içerik ve sıra korunarak SİM Excel’ine geçti. `completedQty` 0’dan 4’e çıktı. Son sürüm sentetik provasında 12/12 satır eşleşti, GERÇEK ve Demo dosyalarının listeleri ve özetleri aynı kaldı. | [B4.5 kabul kaydı](https://github.com/ertunga2004/MES/pull/39) |
| B4.7 · AnyLogic SİM | T01 ve T07 ayrı koşularda doğrulandı. T01–T16 toplamında 11 geçti, 3 kaldı ve 2 senaryo uygulanamadı. T09–T11 kaldı: model depo kapasite sınırını uygulamadı. | [Koşu tutanağı](b47/b47-sim-kosusu.md) · [T01–T16 sonuçları](b47/b47-sim-testleri.md) |

## 23 Aralık saha bulguları

Hat koşusu `b41b734` üzerinden kaydedildi. `MFG-WO-2026-00005` emrinde kesimden ERPNext’e giden ana akış çalıştı. Fazla kesim, hurda kutu, eksik kapama ve aynı emirde tek `Manufacture` gözlendi. Düzeltme planı kesin kesim ve iyi kutu adetlerini ya da Stock Entry kimliğini vermiyor. [23 Aralık saha sonucu ve düzeltme planı](duzeltme-plani-23-aralik.md) Koşu başına adetler, Ek A sonucu ve Stock Entry kimlikleri [saha kaydındadır](saha-kaydi-23-aralik.md).

Kiosk sayacının ilerleyişi ve paketleme sırası saha sonrası tekrar denemesi olarak açıldı. Z1 emir seçimi, Z2 kiosk durdurma ve Z3 ikiz bant rengi birleşti. Tüm PR’lar birleşince ayrı, kullanılmamış kutu ve paket emirleriyle hat tekrarı yapılacak, sonra çalışan sürüm dondurulacak. Ertunga, hat tekrarında durdurma düğmesinin birkaç kez denenmesini ve konveyör durduğu hâlde “teyit edilemedi” görülürse bunun kaydedilmesini istedi. [Ertunga’nın son saha notu](https://github.com/ertunga2004/MES/issues/52#issuecomment-8000744886) · [Z2 PR’ı](https://github.com/ertunga2004/MES/pull/55)

## Y2 · Kiosk sayacı ve paketleme provası

23 Aralık’ta Windows’ta `0aae0a2` sürümü, ayrı depo kopyasında `MES Web.cmd demo` ve `127.0.0.1:18883` yerel broker ile çalıştırıldı. Demo vardiyası ve açılış bakımı kioskta tamamlandı. Üç adetlik `Y2-DEMO-RED-003` emri başlatıldı, `fake_mega` ile kırmızı kutu olayları tek tek gönderildi. [Y2 ekran kanıtları](https://github.com/ertunga2004/MES/pull/47#issuecomment-8000800116)

| Gönderim | Kiosk aktif emir sayacı | Kalan |
| --- | --- | --- |
| Başlangıç | 0/3 | 3 |
| `item_id=9801` | 1/3 | 2 |
| `item_id=9802` | 2/3 | 1 |
| `item_id=9803` | 3/3, onay bekliyor | 0 |

Kutu emri onaylanıp kapatıldı. Kioskta ayrı `WO-PKT-RED-001` emri başlatıldı. **Paketleme Başlat → Paketleme Bitir → GOOD → Onayla ve Kapat** sırası izlendi. Bitir’den sonra tamamlanan adet 0 kaldı ve kalite seçimi açıldı. `GOOD` ile adet 1/1 ve kalite sayacı 1 oldu. Kiosk “Eksik kutu doğrulaması” uyarısını gösterdi. Uyarı paketlemeyi engellemedi ve onaydan sonra emir `completed` durumuna geçti. [Kiosk ve paketleme ekranları](https://github.com/ertunga2004/MES/pull/47#issuecomment-8000800116)

Zeynep’in beyanına göre Z2 birleştikten sonra `1305219` üzerinde aynı Windows Demo akışı tekrar geçti (kiosk 3/3, paket 1/1). Bu tekrarın ekran kanıtı ekli değil.

Y2, yerel FERP demo emri ve sahte Mega olaylarıyla kiosk davranışını doğruladı. Fiziksel hat ve ERPNext bu koşuya dahil değildi. Saha tekrarında gerçek ERPNext emrindeki sayaç ayrıca izlenecek. [Y2 kabul ölçütü](duzeltme-plani-23-aralik.md)

## Kör noktalar ve bilinen sınırlar

| Konu | Rapor girdisi | Kanıt |
| --- | --- | --- |
| K4, K5, K17 · Ortam | Windows 15,73 GiB RAM ve 244,9 GiB boş disk, macOS 8 GB ve 30 GiB. İki makinede Python 3.11.18 ve yerel Mosquitto 18883 doğrulandı. B1.6’daki haftalık kapasite tahmini sırasıyla 6–8 ve yaklaşık 30 saat. Ortak hat gününü güncel eşgüdüm belirliyor. | [Windows ortam tutanağı](ortam-zeynep.md) · [Mac ortam tutanağı](ortam-zehra.md) · [Hat günü](https://github.com/ertunga2004/MES/issues/43) |
| K3, K16, K18 · Cihaz | B5.1’de eski protokol 4, iki buton ve Nano seri bağlantısı kaydedildi. B5.5 yeni sürümde seri iletişim ve çevrim gözlemlerini verir. Hız alt sınırında ayrı `STATE` aralık serisi ile mekanik güvenli açı aralığına ilişkin bir ölçüm bu tutanaklarda bulunmuyor. | [B5.1 okuma kaydı](giyotin-mevcut.md) · [B5.5 imzalı tutanak](giyotin-kabul.md) |
| K1, K6, K7–K10 · ERP ve kalite | Operasyonsuz BOM ile Manufacture kabul edildi. B3.8’de ERP emri 2 iyi ve 1 hurda olarak işlendi. Tek aktif emir ve eksik kapama kuralları geçerli. P-hurda tampon göstergesini düzeltir. Operatör, hurda kutuyu fiziksel olarak ayırır çünkü paketleme, tamponu başlatma koşulu olarak kullanmaz. | [ERPNext K6 kaydı](erpnext-dogrulama.md) · [B3.8 Mac ve Windows](https://github.com/ertunga2004/MES/pull/46) · [Tasarım ve sınırlar](ray-plani-atolye-mes-v2.md#9-bilinen-sınırlar) |
| K2 · İzlenebilirlik | Bantlama ilk adımda `box_id` oluşturur. Bekleyen teslimler konveyör ENQ sırasıyla eşleşir. İlk kutu fiziksel olarak hatta girmezse sonraki sonuç yanlış kimliğe bağlanabilir. Paketlemede `item_id` tutulmadığı için zincir konveyörde biter. | [Kutu kimliği zinciri](id-zinciri.md) · [Bantlama](../../mes_web/stations/bantlama.py) · [Eşleme](../../mes_web/stations/izleyici.py) |
| K12–K14 · Kayıt ve SİM | `99_Raw_Logs` geçmiş Mega `logs` satırlarını sağlar. Oynatma ayrı SİM köküne gider. Excel’deki gösterim metni ağ yönlendirmesinin kaynağı değildir. AnyLogic B4.7 sonuçları lisanslı bilgisayarda kaydedildi. | [Oynatıcı](../../tools/sim_oynat.py) · [Bilinen sınırlar](ray-plani-atolye-mes-v2.md#9-bilinen-sınırlar) · [AnyLogic koşusu](b47/b47-sim-kosusu.md) · [Senaryo sonuçları](b47/b47-sim-testleri.md) |
| Kayıt ve hata sonrası durum | Durum yazıldıktan sonra süreç Excel satırından önce kesilirse Excel satırı kaybolabilir. Outbox yazılamadığında MES emri kapalı kalır ve hata ERPNext durum ucunda görülür. Tablet olayları operatör kimliği taşımaz. | [Kayıt kapısı](../../mes_web/stations/kayit.py) · [Outbox hata testi](../../tests/test_erpnext_reporter.py) · [Bilinen sınırlar](ray-plani-atolye-mes-v2.md#9-bilinen-sınırlar) |
| Paket emrinin oluşturulması | Paket emri MES açıkken `tools/paket_emri_yukle.py` ile elle yüklenir. Otomatik açma, iptal ve yeniden başlatma davranışı tasarlandıktan sonra ele alınacak. | [B3.5 kararı ve saha hazırlığı](duzeltme-plani-23-aralik.md) |
| Paketleme ekranı | Paketleme şu an kiosk panelinde. Ayrı ekran teslim sonrasında ele alınacak. | [Düzeltme planı](duzeltme-plani-23-aralik.md) |
| OEE ve renk performansı | OEE’nin üretim sayımı paketleme kalite kararıyla ilerler. Saha kaydında paketleme yapıldığında hesaplandı. Renk kırılımına paketleme kalite kararının yazılması `9da1de1` ile düzeltildi. | [Saha kararı](duzeltme-plani-23-aralik.md) · [Renk kırılımı düzeltmesi](https://github.com/ertunga2004/MES/commit/9da1de1ba33c816462cb5e51158191f44e37ab27) |

## Konveyör regresyonu · B1.7 ve B6.2

[Ek A](ray-plani-atolye-mes-v2.md#ek-a-sahada-elle-10-dakikalık-kontrol-b17-ve-b62) doğrulama ölçütlerini ve kanıt paketini tanımlar. Ertunga gözetimindeki koşu için tarih, ortak dal commit’i, giyotin/tablet durumu, her kontrolün geçti/kaldı sonucu, panel görüntüsü, ilk beş `MEGA|STATUS` satırı, Excel satır sayıları ve Ertunga imzası kaydedilir. Kriterler arasında doğru renk, kutu başına sayaç +1, iki saniyelik komut tepkisi ve kopma sonrası toparlanma bulunur. [B1.7 sapma kararı](ray-plani-atolye-mes-v2.md#durak-1-ortam-ve-sahanın-fotoğrafı) · [B6.2 şartları](ray-plani-atolye-mes-v2.md#durak-6-kabul)

| Koşu | Kapsam | Sonuç ve kanıt |
| --- | --- | --- |
| B1.7 · H1 / B6.2 · H2 | B1.7 tek Ek A koşusu. B6.2 H2 yalnız H1’den sonra yeni kartlar birleştiğinde tekrarlanır. | 23 Aralık: 7 madde geçti, 2.3 sapmayla kabul ([saha kaydı](saha-kaydi-23-aralik.md)). Ekran kanıtı ve imza bekleniyor. [Eşgüdüm](https://github.com/ertunga2004/MES/issues/43) |
| B6.2 · H4 | Normal akışta giyotin ve tabletler açıkken ve kapalıyken karşılaştırılır. §8/7 akışında Ertunga’nın kararıyla giyotin kapalı koşulur. | Ek A 10/10 ve Ertunga imzası bekleniyor. [B6.2 ve B6.3 planı](ray-plani-atolye-mes-v2.md#durak-6-kabul) |

## Operatör için hatırlatmalar

- MES açılınca kioskta **Vardiya Başlat** ile başlayın ve açılış bakım listesini tamamlayın. [23 Aralık iş emri, adım 2.2](test-is-emri-23-aralik.md)
- Giyotin “bağlı değil” gösterirse düzeltme planı, sahadayken Ertunga gözetiminde ESP32’nin **EN** düğmesine bir kez basıp bağlantının dönmesini kontrol etmeyi belirtir. [23 Aralık kullanım notları](duzeltme-plani-23-aralik.md)
- ERP kipinde panelde **İş emirlerini yeniden yükle** düğmesine basmayın. Paket emrini ayrı yükleyip kioskta başlatın. Ardından **Paketleme Başlat → Paketleme Bitir → kalite kararı → Onayla ve Kapat** sırasını izleyin. [ERPNext kılavuzu](../../erpnext/README.md) · [23 Aralık iş emri](test-is-emri-23-aralik.md)

## Demo akışı · B6.3

Windows’ta `MES Web.cmd`, macOS’te `MES Web.command` kullanılır. B3.8’de iki makinede `demo erp` çalıştırıldı. Mac B3.5 kaydında Atölye ERPNext bağlantısı kesilince kuyruk korundu. `izle` gerçek kayıt yolunu kullanır ve kiosk “Arıza Bildir” hattı durdurabilir. Demo bilgisayarındaki `fiziksel erp` provası B6.1’in ayrı kabulüdür. [Windows başlatıcısı](../../Baslaticilar/MES%20Web.cmd) · [Mac başlatıcısı](../../Baslaticilar/MES%20Web.command) · [Mac bağlantı kaydı](ortam-zehra.md#b35--mac-demo-erp-provası) · [İzle sınırı](../BILINEN-SORUNLAR.md#s22-izle-kipinde-ariza-bildir-hatta-stop-gonderir-bilerek-korunur)

1. Ertunga’nın bilgisayarındaki B6.1 prova sonucunu, B6.2 H4 kabulünü ve B4.5 oynatma kaydını hazırla. Hat koşusunda ortak dal commit’i ve kural 16 yedeği kayda girer. Super MES ERPNext’ini yalnız Ertunga durdurur ve yeniden başlatır. Atölye ERPNext 8081’de ping verir, MES 8080’de açılır. [B6.1 ve B6.3 planı](ray-plani-atolye-mes-v2.md#durak-6-kabul)
2. Normal akışta `fiziksel erp` ile ERPNext kutu emrinden kesim, bantlama, kalite kararı, kapanış ve ayrı paket emri gösterilir. Paket emri `tools/paket_emri_yukle.py` ile eklenir. ERP kipinde panelin yeniden yükleme düğmesi bekleyen kuyruğun üzerine yazabilir. ERPNext’e iyi adet için tek Manufacture gider. Eksik üretimde iş emri `Closed` olur. [B6.3 sırası](ray-plani-atolye-mes-v2.md#durak-6-kabul) · [ERPNext kılavuzu](../../erpnext/README.md)
3. Geçmiş günün Excel kopyası SİM’de oynatılır. SİM, 8090, `sau/iot/sim/…` kökleri ve `logs/sim/` kullanır. `/ikiz` rozeti `GET /api/v2/kip` yanıtına dayanır. SİM’de ERPNext yoklaması ve kapanış bildirimi kapalıdır. Demo ERP provası ise 8080, yerel broker ve `logs/demo/` kullanır. Mac B3.8’de görülen GERÇEK rozeti, ERPNext’e bağlı Demo sürecinin kip değeriydi. [macOS başlatıcısı](../../Baslaticilar/MES%20Web.command) · [Windows kip ayarları](../../Baslaticilar/ps1/Start-MesKip.ps1) · [Kip ucu](../../mes_web/stations/routes_ikiz.py) · [Yoklama](../../mes_web/runtime.py) · [ERP kapısı](../../mes_web/erpnext/kapi.py) · [Mac provası](https://github.com/ertunga2004/MES/pull/46)
4. B6.3, Ertunga’ya canlı gösterimle değerlendirilir. Demo sonunda sahada gözlenen sonuçlar, Excel ve ERPNext kayıtları eşleştirilir. SİM koşusunun ERPNext’e kayıt eklemediği karşılaştırılır. Atölye süreçleri kapanır ve Ertunga Super MES ERPNext’ini geri açıp çalıştığını doğrular. Demo günü kod değişikliği yapılmaz. §8/7 yolunda yalnız Ertunga kararıyla önce masa gösterimi, ardından ayrı fiziksel konveyör koşusu kullanılır. [Normal ve alternatif sıra](ray-plani-atolye-mes-v2.md#durak-6-kabul)

| B6.3 kayıt alanı | Sonuç | Beklenen kanıt |
| --- | --- | --- |
| Tarih, commit, seçilen akış ve Ek A | İlk saha koşusu 23 Aralık, `b41b734`. Hat tekrarı ve imzalı Ek A tutanağı bekleniyor. | [Düzeltme planı](duzeltme-plani-23-aralik.md) |
| Kesim, tablet sayacı ve olay 40 | Fazla kesim gözlendi. `00005` emrinde 7 kesim (1 fazla). Excel satır sayısı kayıtta yok. | [Saha kaydı](saha-kaydi-23-aralik.md) |
| Bantlama, kalite, paketleme ve ERPNext | `MFG-WO-2026-00005` için hurda, eksik kapama ve tek Manufacture gözlendi. Ayrı paket emri, Windows Demo’da 1/1 kapandı. | [Saha özeti](duzeltme-plani-23-aralik.md) · [Y2 ekran kanıtları](https://github.com/ertunga2004/MES/pull/47#issuecomment-8000800116) |
| Operasyon 47 ve SİM ayrımı | B3.8 masa provasında üç olay 47 kaydedildi. 23 Aralık saha tekrarının Excel satırları ve ERPNext kayıt karşılaştırması bekleniyor. | [B3.8 kanıtları](https://github.com/ertunga2004/MES/pull/46) · [Hat iş emri, SİM](test-is-emri-23-aralik.md) |
| Kapanış | Canlı gösterim kabul ölçütü. Super MES ERPNext’in geri açılışı ve Ertunga’nın saha onayı bekleniyor. | [23 Aralık kararı](duzeltme-plani-23-aralik.md) |

## Sözlü kabul hazırlığı

[Planın 10. bölümü](ray-plani-atolye-mes-v2.md#10-sözlü-hakimiyet-her-durak-sonunda-ertunganın-soruları) uyarınca Ertunga soru sorar ve her öğrenci kodu açmadan yanıtlar. Sonuç bekleniyor. Aşağıdaki kısa yanıtlar prova içindir.

| Durak | Kodu açmadan anlatılacaklar | Dayanak |
| --- | --- | --- |
| 1 · Ortam | **1.** İlk `import ortam_izolasyonu` yazma yollarını geçici dizine, MQTT ve ERPNext’i yerel kapalı porta alır. **2.** Kilit denetimi 1 ise ihlali düzeltip yeniden çalıştırırım. **3.** Hedef dal `atolye-mes-v2`, testler yeşil ve Ertunga kod sahibi onayı gerekli. | [İzolasyon](../../tests/ortam_izolasyonu.py) · [Kilit denetimi](../../tools/kilit_denetimi.py) · [CODEOWNERS](../../.github/CODEOWNERS) |
| 2 · İstasyon | **1.** `UP` Nano’dan ESP32’ye, MQTT’den dinleyiciye, `bridge.kesim_kaydi` ve `Kayit.kaydet` üzerinden Excel’e gider. **2.** Aynı `boot,n` aynı olay kimliğini verir. **3.** `box_id` ilk bantlama adımında doğar ve ENQ sırasına bağlanır. Arada kutu atlanırsa kimlik kayabilir. | [Kesim dinleyicisi](../../mes_web/stations/giyotin.py) · [Kayıt kapısı](../../mes_web/stations/kayit.py) · [Kimlik zinciri](id-zinciri.md) |
| 3 · ERPNext | **1.** Atölye ayrı Compose projesi ve 8081 portu kullanır. Super MES’in 8080’i MES ile çakıştığı için onu Ertunga durdurur. **2.** Outbox ve benzersiz `mes_notification_id` ile önce var olan Manufacture aranır. **3.** ERPNext erişilemezse süreç çalışır ve yerel kuyruk korunur. Başarılı yoklama yeniden eklemeli çalışır. | [Kurulum](../../erpnext/README.md) · [Bildirim yazıcısı](../../mes_web/erpnext/reporter.py) · [Yoklama](../../mes_web/erpnext/source.py) |
| 4 · İkiz ve SİM | **1.** Süreç kipi, port, MQTT kökleri, yazma dizinleri ve ERP kapısı ayrıdır. **2.** Rozet sunucunun bildirdiği kipten gelir. **3.** Oynatıcı yalnız iki SİM konusunu kabul eder. Test, GERÇEK konularını ve SİM kipinde yanlış kökü reddeder. | [SİM başlatıcı testi](../../tests/test_sim_ayrim.py) · [Kip ucu](../../mes_web/stations/routes_ikiz.py) · [Yayın ayrımı testi](../../tests/test_sim_oynat.py) |
| 5 · Giyotin | **1.** Açık vardiya, iptalsiz aktif emrin başlamış kesimi, taze cihaz ve yayın yetkisi izin için gerekir. **2.** Bağlantı düşüşü kapamayı tetikler. Tazeleme kesilirse 10 sn ESP32 bekçisi, seri akış kesilirse 4 sn Nano denetimi devrededir. **3.** Ayar RAM’i değiştirir, hareket çevrimle başlar, EEPROM ayarı `KAYDET` ile yazılır. | [MES izin ve ayar](../../mes_web/stations/giyotin.py) · [ESP32/Nano kabulü](giyotin-kabul.md) · [Nano ayar kodu](../../Giyotin_kontrol/izin/src/main.cpp) |
| 6 · Kabul | **1.** Arızayı kayda geçirip Ertunga’ya bildiririz. Demo kodu sabit kalır, alternatif akış Ertunga kararıyla seçilir. **2.** Yeni istasyon tanımı `stations/table.py` içindeki `STATIONS` tablosuna eklenir. **3.** Tam modelde ERPNext operasyonları ve olay 47’den Job Card üreten bir yazıcı eklenir. MES istasyon olayları ve kayıt kapısı kullanılır. | [Demo ve §8/7 planı](ray-plani-atolye-mes-v2.md#durak-6-kabul) · [İstasyon tablosu](../../mes_web/stations/table.py) · [Onaylı ürün tasarımı](son-urun-atolye-v2.md#5-değişime-hazır-iki-kapı-e-tam-modele-ve-sqlitea-geçişe-uygun-mimari) |
