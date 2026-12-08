# ERP–MES Entegrasyon Kararı ve Pilot Planı

**Amaç:** ERP ile MES’i ortak Wi-Fi/LAN üzerinde çalıştırmak; üretim sırasında internet veya ücretli bulut servisine ihtiyaç duymamak.  
**MES inceleme kaynağı:** [`at-zeze/pre-sql-two-station`](https://github.com/ertunga2004/MES/tree/at-zeze/pre-sql-two-station), 29 Kasım 2026 tarihinde incelenen `9ba3aa1` commit'i.  
**Durum:** Mimari karar ve önerilen pilot planıdır. Aşağıdaki `RELEASE_ROUTE` v3 akışı iki ekipçe onaylanıp uygulanana kadar mevcut/çalışır özellik değildir.

## 1. Karar özeti

- ERP ve MES aynı bilgisayarda çalışabilir; ayrı bilgisayarlarda da çalışabilir. Her iki durumda da aynı yerel ağa bağlanmaları yeterlidir. Operatör tabletleri tarayıcıyla ilgili uygulama sunucusuna bağlanır.
- ERP ile MES arasındaki iş emri ve üretim bildirimi alışverişi yerel ağ üzerinden JSON tabanlı HTTP API ile yapılır. Sırların ve trafiğin korunması için saha kurulumunda HTTPS kullanılmalıdır.
- **FastAPI**, HTTP API sunmak için kullanılan Python framework'üdür. HTTP API ile FastAPI birbirinin alternatifi değildir; FastAPI ile HTTP endpoint'leri oluşturulur.
- MQTT yerel cihazlar, ESP32/firmware telemetrisi ve cihaz komutları içindir. ERP ile MES arasındaki iş emri ve stok/üretim kayıtlarının ana entegrasyon yolu MQTT topic'i değildir.
- ERP ve MES kendi veritabanı/runtime dosyalarının sahibidir. SQLite, workbook veya çalışma dosyaları ortak ağ klasöründe paylaşılmaz.
- Mosquitto gibi ücretsiz yerel MQTT broker'ı kullanılır. Ücretli SaaS broker/veritabanı gerekmez. İnternet kesilse de LAN, uygulamalar ve MQTT çalışmayı sürdürmelidir.

## 2. Bilgisayar ve ağ yerleşimi

| Yerleşim | Sunucu bilgisayar(lar) | Diğer cihazlar |
| --- | --- | --- |
| Tek bilgisayarlı pilot | ERP ve MES farklı portlarda aynı bilgisayarda; her uygulamanın kendi verisi | Tablet/telefon tarayıcıyla aynı Wi-Fi üzerinden bağlanır |
| İki bilgisayarlı kullanım | Bilgisayar A: ERP ve ERP SQLite; Bilgisayar B: MES, MES runtime ve MQTT/cihaz bağlantısı | Tablet/telefonlar ilgili sunucunun yerel IP/adresini açar |

Mevcut ERP varsayılan portu `8000`, MES standart web portu `8080`'dir. MES'in tablet profilleri için ayrıca `18780` ana tablet, `18781` Bantlama, `18782` Paketleme, `18783` Giyotin, `18785` Konveyör, `18786` teknisyen, `18787` kalite ve `18788` malzeme portları belgelenmiştir. Gerçek kurulumda kullanılacak profil ve ERP/MES IP'leri sabitlenmeli veya DHCP rezervasyonu yapılmalıdır. Sunucular LAN'dan erişim için loopback dışına bind edilmelidir; güvenlik duvarında yalnız gerekli yerel ağ erişimine izin verilmelidir. İnternete port yönlendirme açılmamalıdır.

İki bilgisayar senaryosunda HTTPS sertifikası ve ERP→MES bağlantı adresi kurulup doğrulanmalıdır. Wi-Fi erişim noktasında istemciler arası iletişimi engelleyen client/AP isolation kapalı olmalı veya ERP, MES ve tabletler için yerel erişim kuralı tanımlanmalıdır. ERP ve MES aynı bilgisayardaysa bağlantı yerel loopback üzerinden kurulabilir; tablet erişimi için web sunucuları yine LAN'a açılır.

## 3. ERP → MES: tüm rotayı önceden yükleme

### Mevcut durum

ERP sözleşmesinin mevcut v1/v2 tasarımı operasyon-bazlı komutları ve rota operasyonlarının ayrı `RELEASE` ile gönderilmesini tanımlar. İncelenen MES'te `POST /api/modules/{module_id}/work-orders/import` import endpoint'i vardır; istek `orders` ve `replace_existing` alır, ancak yanıtındaki `status: accepted` tek başına rotanın kalıcı kaydedildiğini kanıtlamaz. ERP'deki mevcut kodun v3 `RELEASE_ROUTE` desteklediği varsayılmamalıdır.

### Pilot önerisi — ekip onayı ve uygulama bekliyor

MES tablet akışının iş başlamadan önce istasyon sipariş kimliklerini hazır beklemesi nedeniyle, pilot emrinde operasyonları sırayla serbest bırakmak yerine ana emir ve bütün rota istasyonlarını **tek bir `RELEASE_ROUTE` v3 komutuyla** MES'e önceden yükleyelim. Aynı pilot emrinde v2 sıra ile `RELEASE` ve v3 `RELEASE_ROUTE` birlikte kullanılmamalıdır.

Önerilen eşlemeler:

- ERP `work_order_no` → MES `order_id` (ana emir)
- ERP operasyon `mes_job_id` → MES `station_order_id` (istasyon emri)
- ERP `work_center_code` → MES `station_code`
- ERP ürün kodu/renk, hedef miktar ve birim → MES ana emir/istasyon emirleri

Komut ana emir numarası, final ürün kodu, hedef kutu miktarı, birim, doğrulanmış renk ve sıralı rota adımlarını taşır. Her adımda sıra numarası, değişmeyen `mes_job_id`, istasyon kodu, hedef, birim ve `step_type` bulunur. Pilot başlatıldıktan sonra emir/rota kimlikleri ve hedefleri sabit tutulur.

MES adaptörü rotayı kendi `station_orders` modeline çevirir. Aynı `request_id` ve aynı gövde tekrar gelirse ilk sonucu döndürür; aynı kimlikle farklı gövde `409 IDEMPOTENCY_CONFLICT` verir. Pilot yanıtı kalıcı yazma doğrulandıktan sonra senkron `APPLIED` veya kesin hata halinde `REJECTED` olmalıdır. `ACCEPTED`, yalnız kuyruğa alındığını ifade eder ve başarı sayılmaz. Senkron sonuç verilemiyorsa aynı request ID ile durum sorgusu veya callback kararlaştırılmalıdır.

`APPLIED`, rotanın MES'te saklandığı ve operatör ekranına hazır olduğu anlamındadır; fiziksel makineye çevrim izni vermez. Makine izni ve cihaz akışı MES'te kalır. Pilot kapsamına `PAUSE`, `RESUME`, hedef güncelleme ve `CLOSE` komutları alınmaz.

## 4. İstasyon hedefleri ve stok anlamı

Bir iyi kutu için pilot hedef önerisi:

| İstasyon | Önerilen istasyon hedefi | Not |
| --- | ---: | --- |
| Giyotin | 2 kesim | Bir kutuya girecek iki kesilmiş şerit |
| Bantlama | 1 kutu | Bir boş kutu ve iki kesilmiş şerit tüketimi/WIP eşlemesi doğrulanmalı |
| Konveyör | 1 kutu | Yalnız taşıma/izleme ise `PASS_THROUGH` |
| Paketleme | 1 kutu | ERP mamul girişi ve ana emrin tamamlanması için son istasyon |

Bu hedefler mevcut saha stok kodları ve MES sayaç birimleriyle doğrulanacak öneridir. Bantlama girdi/çıktı stok kartları ve BOM'u netleşmeden otomatik WIP stok hareketi açılmamalıdır. Sayım adedi, kesim adedi ve kutu adedi karıştırılmamalıdır.

## 5. MES → ERP: üretim olayları ve çevrimdışı dayanıklılık

ERP'nin mevcut olay sözleşmesi imzalı `POST /api/mes/events` ve batch endpoint'i üzerinden operasyon başına kümülatif `completed_qty_total` alır. MES `event_uid` değeri ERP tarafında `source_event_id` tekilleştirme anahtarı olmalıdır. Olaylarda en az `mes_job_id`, `work_order_no`, `operation_seq`, `work_center_code`, event türü, kümülatif toplam, birim ve UTC olay zamanı bulunmalıdır.

MES yerel kalıcı outbound kuyrukta olayları saklamalıdır. ERP erişilemiyorsa aynı event kimliği ve gövde ile yeniden göndermeli; gönderim denemesinde HMAC timestamp/imzasını güncel üretmelidir. ERP aynı `source_event_id` değerini ikinci kez stok hareketine çevirmemelidir. MES'in mevcut paketleme dışa aktarım JSON'u eşleme/geri kazanım referansı olabilir; nihai teslim/alındı protokolü ayrıca uygulanmalıdır.

ERP resmi stok ve WIP hareketlerinin sahibidir. MES fiziksel gerçekleşmeyi ve istasyon olaylarını kaydeder; ERP stok bakiyesini doğrudan değiştirmez. Ana ERP emri, Paketleme `TARGET_REACHED` bildirimi geldikten ve sayaç/stok mutabakatı tamamlandıktan sonra `COMPLETED` olur. ERP'de `CLOSED` ayrı kullanıcı eylemi ve mutabakat gerektirir.

## 6. İnternet ve ücretler

Üretim çalışma zamanı ortak Wi-Fi/LAN içinde kalır. Yerel ERP/MES web arayüzleri, ERP–MES HTTP(S) trafiği ve yerel Mosquitto internet olmadan çalışacak şekilde yapılandırılır. Ücretsiz Python bileşenleri, SQLite ve yerel ağ kullanılır. Kurulum/paket indirme, uzaktan güncelleme veya dış yedekleme internet isteyebilir; bunlar normal üretim akışının bağımlılığı yapılmamalıdır.

## 7. Uygulama sırası

1. Pilot ürün/renk, stok kodları, birimler, WIP ve BOM'u sahadaki akışla doğrulamak.
2. ERP ve MES ekiplerinin `RELEASE_ROUTE` v3 endpoint/şemasını, idempotency ve `APPLIED/REJECTED` yanıtını ortak onaylaması.
3. ERP tarafında v3 outbox/adapter ve MES tarafında tam rota import adaptörünü uygulamak; mevcut sürüm doğrulamasını güncellemek.
4. MES kalıcı outbound event kuyruğu ile ERP HMAC event teslimini ve tekrar denemeyi uygulamak.
5. Önce tek bilgisayarda bir kutuluk pilotu yürütmek; sonra iki bilgisayarlı aynı-LAN kurulumunu doğrulamak.
6. Operatör/tablet bağlantısı, yedekleme ve geri yükleme adımlarını yazılı hale getirmek.

## 8. Pilot kabul koşulları

- Tek `RELEASE_ROUTE` ile Giyotin, Bantlama, Konveyör ve Paketleme kimlikleri iş başlamadan MES'te hazır görünür.
- Aynı route isteği tekrarlandığında ikinci emir/istasyon kaydı veya yan etki oluşmaz; aynı request ID ile farklı gövde reddedilir.
- Bir kutu tüm rotadan geçer; istasyon hedefleri ve birimleri mutabıktır.
- Aynı MES olayı tekrar gönderildiğinde ERP ikinci kez stok hareketi oluşturmaz.
- İnternet kesilince LAN üretimi sürer. ERP/MES uygulama erişimi geçici kesilirse MES olay kuyruğunda veri korunur ve erişim gelince teslim edilir.
- Wi-Fi tamamen koparken MES'e ulaşmamış fiziksel üretim otomatik olarak ERP'de var sayılmaz; bağlantı geri gelince operatör/sorumlu sayaç mutabakatı yapar.
- ERP ve MES ayrı bilgisayarlarda aynı Wi-Fi üzerinden çalışır; tabletler uygun ekranları açar ve sunucu portları yalnız gerekli LAN cihazlarına açıktır.
- Paketleme hedef olayı ve mutabakat ERP ana emrini tamamlar; stok/WIP hareketleri izlenebilir ve tekrarsızdır.

## 9. Kaynaklar

- [MES branch](https://github.com/ertunga2004/MES/tree/at-zeze/pre-sql-two-station)
- [MES FERP JSON sözleşmesi](https://github.com/ertunga2004/MES/blob/at-zeze/pre-sql-two-station/docs/FERP_JSON_CONTRACT.md)
- ERP sözleşmesi: [`erp-mes-contract.md`](erp-mes-contract.md)
- ERP uygulama planı: [`erp-mes-uygulama-plani.md`](erp-mes-uygulama-plani.md)

## 10. Yükseltme ve BOM regresyon düzeltmeleri — 4 Aralık 2026

- `0016_station_operation_catalog`, birden fazla istasyondaki aynı eski operasyon adına istasyon kodu ekleyerek katalog adlarını ayırıyor. Rota bağları özgün istasyon ve operasyon adı üzerinden kuruluyor. `0014_multi_level_bom` ve `0015_release_route` yedek kopyaları `0016` sürümüne yükseldi. Sırasıyla 12 ve 16 rota–istasyon bağı, emir ve stok satırı sayıları korundu. SQLite bütünlük ve yabancı anahtar denetimleri geçti.
- İç içe BOM’da operasyonu boş yaprak, doğrudan ebeveyn yarı mamulün operasyonunu yeniden devralıyor. Açıkça atanmış tüketim operasyonu korunuyor.
- Hedefli doğrulama 7/7. Tüm paket 49 geçti, 22 başarısız. Kalan hatalar arasında eski operasyon alanlarına dayanan test verisi ve SQL sorguları ile menü beklentisi bulunuyor.

Takip doğrulaması: Kalan 22 testte operasyon kataloğu kurulumları, rota SQL sorguları ve BOM ekranı beklentileri güncellendi. Tam ERP paketi 71/71 geçti. İki yedek kopyası tekrar yükseltildi. Rota–istasyon bağları ve iş emri, stok ve BOM tablolarındaki kayıtlar karşılaştırıldı. SQLite bütünlük ve yabancı anahtar kontrolleri geçti.
